"""Call Allocator — the only component that initiates provider calls."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from sqlalchemy.orm import Session

from app.metrics import MetricsCollector
from app.models.entities import Agent, Borrower, Call
from app.providers.base import TelecomProvider
from app.repository.campaign_repo import CampaignRepository
from app.states.agent_states import AgentState
from app.states.call_states import CallState


class CallAllocator:
    """
    Allocates agent + borrower atomically and initiates calls via provider.

    Only accepts approved dial count from Safety Controller.
    """

    def __init__(
        self,
        db: Session,
        provider: TelecomProvider,
        metrics: MetricsCollector | None = None,
    ):
        self.db = db
        self.provider = provider
        self.repo = CampaignRepository(db)
        self.metrics = metrics or MetricsCollector()

    def allocate_and_dial(
        self,
        campaign_id: int,
        worker_id: str,
        approved_dials: int,
        job_id: str | None = None,
    ) -> list[int]:
        """Allocate up to approved_dials calls. Returns list of call IDs created."""
        if approved_dials <= 0:
            return []

        created: list[int] = []
        for i in range(approved_dials):
            idempotency_key = f"{job_id or uuid.uuid4().hex}-{worker_id}-{i}"
            existing = self.repo.get_call_by_idempotency(idempotency_key)
            if existing:
                created.append(existing.id)
                continue

            agent_id = self.repo.reserve_agent_atomic(campaign_id, worker_id)
            if agent_id is None:
                break

            borrower_id = self.repo.reserve_borrower_atomic(campaign_id, worker_id)
            if borrower_id is None:
                self.repo.release_agent(agent_id)
                break

            call = self.repo.create_call_record(
                campaign_id=campaign_id,
                agent_id=agent_id,
                borrower_id=borrower_id,
                worker_id=worker_id,
                idempotency_key=idempotency_key,
            )

            borrower = self.db.get(Borrower, borrower_id)
            phone = borrower.phone if borrower else ""

            result = self.provider.initiate_call(call.id, phone)
            self.repo.record_provider_outcome(self.provider.name, result.success)

            if not result.success:
                self.metrics.provider_failures += 1
                call.state = CallState.FAILED.value
                call.failure_reason = result.error
                self.repo.release_agent(agent_id)
                self.repo.release_borrower(borrower_id, completed=False)
                self.db.commit()
                continue

            call.provider_call_id = result.provider_call_id
            call.state = CallState.INITIATED.value
            call.initiated_at = datetime.now(timezone.utc)

            agent = self.db.get(Agent, agent_id)
            if agent:
                agent.state = AgentState.DIALING.value

            borrower.state = "DIALING"
            self.db.commit()
            self.metrics.calls_initiated += 1
            created.append(call.id)

        return created
