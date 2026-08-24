"""Campaign and resource repository with atomic reservation operations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models.entities import Agent, Borrower, Call, Campaign, PacingDecision, ProviderHealth
from app.states.agent_states import AgentState
from app.states.call_states import CallState, TERMINAL_CALL_STATES


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class CapacitySnapshot:
    """Live capacity counts read from the database."""

    available_agents: int
    reserved_agents: int
    dialing_agents: int
    connected_agents: int
    wrap_up_agents: int
    ringing_calls: int
    connected_calls: int
    active_calls: int
    pending_borrowers: int

    @property
    def safe_progressive_capacity(self) -> int:
        """Maximum agent-bound calls progressive mode can start."""
        return max(
            0,
            self.available_agents,
        )

    @property
    def safe_predictive_ceiling(self) -> int:
        """Hard ceiling for predictive dialing based on live agent slots."""
        in_use = self.reserved_agents + self.dialing_agents + self.connected_agents + self.wrap_up_agents
        return max(0, self.available_agents + in_use - in_use + self.available_agents)


@dataclass
class ReservationResult:
    success: bool
    agent_id: int | None = None
    borrower_id: int | None = None
    call_id: int | None = None
    reason: str = ""


class CampaignRepository:
    """Database access layer encapsulating atomic operations."""

    def __init__(self, db: Session):
        self.db = db

    def get_campaign(self, campaign_id: int) -> Campaign | None:
        return self.db.get(Campaign, campaign_id)

    def get_capacity_snapshot(self, campaign_id: int) -> CapacitySnapshot:
        """Read live counts — never use cached values for safety decisions."""
        agents = self.db.scalars(select(Agent).where(Agent.campaign_id == campaign_id)).all()
        calls = self.db.scalars(select(Call).where(Call.campaign_id == campaign_id)).all()

        agent_counts = {s.value: 0 for s in AgentState}
        for agent in agents:
            agent_counts[agent.state] = agent_counts.get(agent.state, 0) + 1

        ringing = sum(1 for c in calls if c.state == CallState.RINGING.value)
        connected = sum(1 for c in calls if c.state == CallState.CONNECTED.value)
        active = sum(1 for c in calls if c.state not in {s.value for s in TERMINAL_CALL_STATES})

        pending_borrowers = self.db.scalar(
            select(func.count(Borrower.id)).where(
                Borrower.campaign_id == campaign_id,
                Borrower.state == "PENDING",
            )
        ) or 0

        return CapacitySnapshot(
            available_agents=agent_counts.get(AgentState.AVAILABLE.value, 0),
            reserved_agents=agent_counts.get(AgentState.RESERVED.value, 0),
            dialing_agents=agent_counts.get(AgentState.DIALING.value, 0),
            connected_agents=agent_counts.get(AgentState.CONNECTED.value, 0),
            wrap_up_agents=agent_counts.get(AgentState.WRAP_UP.value, 0),
            ringing_calls=ringing,
            connected_calls=connected,
            active_calls=active,
            pending_borrowers=pending_borrowers,
        )

    def reserve_agent_atomic(self, campaign_id: int, worker_id: str) -> int | None:
        """
        Atomically reserve one AVAILABLE agent.

        Uses UPDATE ... WHERE state = AVAILABLE so two workers cannot
        reserve the same agent even under race conditions.
        """
        now = utcnow()
        expires = now + timedelta(seconds=settings.reservation_ttl_seconds)

        agent = self.db.scalar(
            select(Agent)
            .where(Agent.campaign_id == campaign_id, Agent.state == AgentState.AVAILABLE.value)
            .order_by(Agent.id)
            .limit(1)
        )
        if agent is None:
            return None

        result = self.db.execute(
            update(Agent)
            .where(Agent.id == agent.id, Agent.state == AgentState.AVAILABLE.value)
            .values(
                state=AgentState.RESERVED.value,
                reserved_at=now,
                reserved_by=worker_id,
                reservation_expires_at=expires,
                version=Agent.version + 1,
                updated_at=now,
            )
        )
        self.db.commit()

        if result.rowcount == 1:
            return agent.id
        return None

    def reserve_borrower_atomic(self, campaign_id: int, worker_id: str) -> int | None:
        """Atomically reserve one PENDING borrower."""
        now = utcnow()
        expires = now + timedelta(seconds=settings.reservation_ttl_seconds)

        borrower = self.db.scalar(
            select(Borrower)
            .where(Borrower.campaign_id == campaign_id, Borrower.state == "PENDING")
            .order_by(Borrower.id)
            .limit(1)
        )
        if borrower is None:
            return None

        result = self.db.execute(
            update(Borrower)
            .where(Borrower.id == borrower.id, Borrower.state == "PENDING")
            .values(
                state="RESERVED",
                reserved_at=now,
                reserved_by=worker_id,
                reservation_expires_at=expires,
                version=Borrower.version + 1,
                updated_at=now,
            )
        )
        self.db.commit()

        if result.rowcount == 1:
            return borrower.id
        return None

    def create_call_record(
        self,
        campaign_id: int,
        agent_id: int,
        borrower_id: int,
        worker_id: str,
        idempotency_key: str,
    ) -> Call:
        call = Call(
            campaign_id=campaign_id,
            agent_id=agent_id,
            borrower_id=borrower_id,
            state=CallState.RESERVED.value,
            worker_id=worker_id,
            idempotency_key=idempotency_key,
        )
        self.db.add(call)
        self.db.commit()
        self.db.refresh(call)
        return call

    def get_call_by_idempotency(self, idempotency_key: str) -> Call | None:
        return self.db.scalar(select(Call).where(Call.idempotency_key == idempotency_key))

    def get_call(self, call_id: int) -> Call | None:
        return self.db.get(Call, call_id)

    def update_agent_state(self, agent_id: int, new_state: AgentState) -> bool:
        now = utcnow()
        agent = self.db.get(Agent, agent_id)
        if agent is None:
            return False
        result = self.db.execute(
            update(Agent)
            .where(Agent.id == agent_id)
            .values(state=new_state.value, updated_at=now)
        )
        self.db.commit()
        return result.rowcount == 1

    def release_agent(self, agent_id: int) -> None:
        now = utcnow()
        self.db.execute(
            update(Agent)
            .where(Agent.id == agent_id)
            .values(
                state=AgentState.AVAILABLE.value,
                reserved_at=None,
                reserved_by=None,
                reservation_expires_at=None,
                updated_at=now,
            )
        )
        self.db.commit()

    def release_borrower(self, borrower_id: int, completed: bool = False) -> None:
        now = utcnow()
        new_state = "COMPLETED" if completed else "PENDING"
        self.db.execute(
            update(Borrower)
            .where(Borrower.id == borrower_id)
            .values(
                state=new_state,
                reserved_at=None,
                reserved_by=None,
                reservation_expires_at=None,
                updated_at=now,
            )
        )
        self.db.commit()

    def log_pacing_decision(
        self,
        campaign_id: int,
        worker_id: str,
        pacing_mode: str,
        requested: int,
        approved: int,
        decision: str,
        reason: str,
        explanation: str,
    ) -> None:
        record = PacingDecision(
            campaign_id=campaign_id,
            worker_id=worker_id,
            pacing_mode=pacing_mode,
            requested_dials=requested,
            approved_dials=approved,
            safety_decision=decision,
            reason=reason,
            explanation=explanation,
        )
        self.db.add(record)
        self.db.commit()

    def get_provider_health(self, provider_name: str) -> float:
        record = self.db.scalar(select(ProviderHealth).where(ProviderHealth.provider_name == provider_name))
        if record is None:
            record = ProviderHealth(provider_name=provider_name, health_score=1.0)
            self.db.add(record)
            self.db.commit()
        return record.health_score

    def record_provider_outcome(self, provider_name: str, success: bool) -> float:
        record = self.db.scalar(select(ProviderHealth).where(ProviderHealth.provider_name == provider_name))
        if record is None:
            record = ProviderHealth(provider_name=provider_name)
            self.db.add(record)
        record.total_requests = (record.total_requests or 0) + 1
        if not success:
            record.failed_requests = (record.failed_requests or 0) + 1
        if record.total_requests > 0:
            record.health_score = 1.0 - ((record.failed_requests or 0) / record.total_requests)
        record.updated_at = utcnow()
        self.db.commit()
        return record.health_score

    def get_recent_answer_rate(self, campaign_id: int, window: int = 50) -> float:
        recent = self.db.scalars(
            select(Call)
            .where(Call.campaign_id == campaign_id, Call.state.in_([
                CallState.COMPLETED.value,
                CallState.FAILED.value,
                CallState.CONNECTED.value,
            ]))
            .order_by(Call.id.desc())
            .limit(window)
        ).all()
        if not recent:
            return settings.default_answer_rate
        answered = sum(
            1 for c in recent
            if c.state in {CallState.COMPLETED.value, CallState.CONNECTED.value}
            or c.connected_at is not None
        )
        return max(settings.minimum_safe_answer_rate, answered / len(recent))

    def seed_campaign(self, name: str, num_agents: int, num_borrowers: int, pacing_mode: str = "PREDICTIVE") -> Campaign:
        campaign = Campaign(name=name, pacing_mode=pacing_mode)
        self.db.add(campaign)
        self.db.flush()
        for i in range(num_agents):
            self.db.add(Agent(campaign_id=campaign.id, name=f"agent-{i+1}", state=AgentState.AVAILABLE.value))
        for i in range(num_borrowers):
            self.db.add(Borrower(campaign_id=campaign.id, phone=f"+910000{i:05d}", state="PENDING"))
        self.db.commit()
        self.db.refresh(campaign)
        return campaign
