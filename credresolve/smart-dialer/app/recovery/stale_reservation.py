"""Stale reservation recovery after worker crashes."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.metrics import MetricsCollector
from app.models.entities import Agent, Borrower, Call
from app.states.agent_states import AgentState
from app.states.call_states import CallState
from app.utils.time_utils import ensure_utc_aware, utcnow


class RecoveryService:
    """Detects and releases stale reservations after worker crashes."""

    def __init__(self, db: Session, metrics: MetricsCollector | None = None):
        self.db = db
        self.metrics = metrics or MetricsCollector()

    def recover_stale_reservations(self) -> int:
        now = utcnow()
        recovered = 0

        stale_agents = self.db.scalars(
            select(Agent).where(
                Agent.state == AgentState.RESERVED.value,
                Agent.reservation_expires_at.isnot(None),
                Agent.reservation_expires_at < now,
            )
        ).all()

        for agent in stale_agents:
            self.db.execute(
                update(Agent)
                .where(Agent.id == agent.id)
                .values(
                    state=AgentState.AVAILABLE.value,
                    reserved_at=None,
                    reserved_by=None,
                    reservation_expires_at=None,
                )
            )
            recovered += 1

        stale_borrowers = self.db.scalars(
            select(Borrower).where(
                Borrower.state == "RESERVED",
                Borrower.reservation_expires_at.isnot(None),
                Borrower.reservation_expires_at < now,
            )
        ).all()

        for borrower in stale_borrowers:
            self.db.execute(
                update(Borrower)
                .where(Borrower.id == borrower.id)
                .values(
                    state="PENDING",
                    reserved_at=None,
                    reserved_by=None,
                    reservation_expires_at=None,
                )
            )
            recovered += 1

        # Fail in-flight calls that exceeded maximum setup duration
        in_flight = self.db.scalars(
            select(Call).where(
                Call.state.in_([CallState.RESERVED.value, CallState.INITIATED.value, CallState.RINGING.value]),
                Call.initiated_at.isnot(None),
            )
        ).all()

        for call in in_flight:
            if call.initiated_at and (now - ensure_utc_aware(call.initiated_at)).total_seconds() > 300:
                call.state = CallState.FAILED.value
                call.failure_reason = "stale_call_timeout"
                if call.agent_id:
                    agent = self.db.get(Agent, call.agent_id)
                    if agent and agent.state in {AgentState.RESERVED.value, AgentState.DIALING.value}:
                        agent.state = AgentState.AVAILABLE.value
                borrower = self.db.get(Borrower, call.borrower_id)
                if borrower and borrower.state in {"RESERVED", "DIALING"}:
                    borrower.state = "PENDING"
                recovered += 1

        self.db.commit()
        self.metrics.stale_reservations_recovered += recovered
        return recovered
