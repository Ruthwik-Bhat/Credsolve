"""Dialer worker orchestrating one pacing cycle."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.allocation.call_allocator import CallAllocator
from app.metrics import MetricsCollector
from app.pacing.predictive import PredictiveInputs, PredictivePacingEngine
from app.pacing.progressive import ProgressivePacingEngine
from app.providers.base import TelecomProvider
from app.recovery.stale_reservation import RecoveryService
from app.repository.campaign_repo import CampaignRepository
from app.safety.controller import SafetyController
from app.states.enums import PacingMode


class DialerWorker:
    """
    One worker iteration:
    1. Read live capacity
    2. Get pacing recommendation (predictive or progressive)
    3. Safety Controller evaluates
    4. Call Allocator executes approved dials only
    """

    def __init__(
        self,
        db: Session,
        provider: TelecomProvider,
        worker_id: str | None = None,
        metrics: MetricsCollector | None = None,
    ):
        self.db = db
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self.repo = CampaignRepository(db)
        self.progressive = ProgressivePacingEngine()
        self.predictive = PredictivePacingEngine()
        self.safety = SafetyController()
        self.allocator = CallAllocator(db, provider, metrics)
        self.metrics = metrics or MetricsCollector()
        self.recovery = RecoveryService(db, metrics)

    def run_cycle(self, campaign_id: int, force_mode: PacingMode | None = None) -> dict:
        # Recover stale reservations before reading capacity (worker crash scenario)
        self.recovery.recover_stale_reservations()

        campaign = self.repo.get_campaign(campaign_id)
        if campaign is None or not campaign.is_active:
            return {"status": "campaign_inactive"}

        capacity = self.repo.get_capacity_snapshot(campaign_id)
        provider_health = self.repo.get_provider_health(campaign.provider_name)
        answer_rate = self.repo.get_recent_answer_rate(campaign_id)

        mode = force_mode or PacingMode(campaign.pacing_mode)

        if mode == PacingMode.PROGRESSIVE:
            recommendation = self.progressive.recommend(capacity)
        else:
            inputs = PredictiveInputs(
                answer_rate=answer_rate,
                avg_talk_time=120.0,
                avg_setup_time=8.0,
                provider_health=provider_health,
            )
            recommendation = self.predictive.recommend(capacity, inputs)

        safety_result = self.safety.evaluate(
            recommendation=recommendation,
            capacity=capacity,
            provider_health=provider_health,
            recent_answer_rate=answer_rate,
            campaign_target_rate=campaign.target_answer_rate,
        )

        self.metrics.record_safety(safety_result.decision.value)
        self.metrics.pacing_decisions.append(safety_result.explanation)

        self.repo.log_pacing_decision(
            campaign_id=campaign_id,
            worker_id=self.worker_id,
            pacing_mode=recommendation.mode,
            requested=recommendation.requested_dials,
            approved=safety_result.approved_dials,
            decision=safety_result.decision.value,
            reason=safety_result.reason,
            explanation=f"{recommendation.explanation} | {safety_result.explanation}",
        )

        job_id = uuid.uuid4().hex
        call_ids = self.allocator.allocate_and_dial(
            campaign_id=campaign_id,
            worker_id=self.worker_id,
            approved_dials=safety_result.approved_dials,
            job_id=job_id,
        )

        return {
            "worker_id": self.worker_id,
            "mode": recommendation.mode,
            "requested_dials": recommendation.requested_dials,
            "approved_dials": safety_result.approved_dials,
            "safety_decision": safety_result.decision.value,
            "explanation": safety_result.explanation,
            "pacing_explanation": recommendation.explanation,
            "call_ids": call_ids,
        }
