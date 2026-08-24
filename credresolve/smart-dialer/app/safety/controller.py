"""Safety Controller — independent, deterministic guardrail."""

from __future__ import annotations

from dataclasses import dataclass

from app.config import settings
from app.pacing.progressive import PacingRecommendation, ProgressivePacingEngine
from app.repository.campaign_repo import CapacitySnapshot
from app.states.enums import SafetyDecision


@dataclass
class SafetyResult:
    decision: SafetyDecision
    approved_dials: int
    reason: str
    explanation: str
    fallback_recommendation: PacingRecommendation | None = None


class SafetyController:
    """
    Independently evaluates pacing recommendations.

    The predictive algorithm cannot bypass this layer — Call Allocator
    only receives approved_dials from SafetyResult.
    """

    def __init__(self):
        self.progressive = ProgressivePacingEngine()

    def evaluate(
        self,
        recommendation: PacingRecommendation,
        capacity: CapacitySnapshot,
        provider_health: float,
        recent_answer_rate: float,
        campaign_target_rate: float,
    ) -> SafetyResult:
        safe_capacity = capacity.safe_progressive_capacity
        requested = recommendation.requested_dials

        # Hard reject when no capacity or borrowers
        if safe_capacity <= 0 or capacity.pending_borrowers <= 0:
            return SafetyResult(
                decision=SafetyDecision.REJECT,
                approved_dials=0,
                reason="no_capacity",
                explanation=(
                    f"Rejected: safe_capacity={safe_capacity}, "
                    f"pending_borrowers={capacity.pending_borrowers}."
                ),
            )

        # Provider outage → fallback to progressive
        if provider_health < settings.provider_health_threshold:
            fallback = self.progressive.recommend(capacity)
            approved = min(fallback.requested_dials, safe_capacity, capacity.pending_borrowers)
            return SafetyResult(
                decision=SafetyDecision.FALLBACK_TO_PROGRESSIVE,
                approved_dials=approved,
                reason="provider_unhealthy",
                explanation=(
                    f"Provider health {provider_health:.2f} below threshold "
                    f"{settings.provider_health_threshold}; falling back to progressive "
                    f"with {approved} dials."
                ),
                fallback_recommendation=fallback,
            )

        # Answer rate degradation → reduce or fallback
        if recent_answer_rate < campaign_target_rate * settings.answer_rate_degradation_threshold:
            fallback = self.progressive.recommend(capacity)
            approved = min(fallback.requested_dials, safe_capacity, capacity.pending_borrowers)
            return SafetyResult(
                decision=SafetyDecision.FALLBACK_TO_PROGRESSIVE,
                approved_dials=approved,
                reason="answer_rate_degraded",
                explanation=(
                    f"Answer rate {recent_answer_rate:.2f} degraded vs target "
                    f"{campaign_target_rate:.2f}; progressive fallback to {approved} dials."
                ),
                fallback_recommendation=fallback,
            )

        # Progressive mode: enforce 1:1 capacity strictly
        if recommendation.mode == "PROGRESSIVE":
            approved = min(requested, safe_capacity, capacity.pending_borrowers)
            if approved < requested:
                return SafetyResult(
                    decision=SafetyDecision.REDUCE,
                    approved_dials=approved,
                    reason="progressive_capacity_limit",
                    explanation=f"Reduced progressive request {requested} → {approved}.",
                )
            return SafetyResult(
                decision=SafetyDecision.APPROVE,
                approved_dials=approved,
                reason="progressive_ok",
                explanation=f"Approved progressive {approved} dials.",
            )

        # Predictive mode: can request more but never exceed safe ceiling
        # Predictive overdial allowed only up to ratio * available, but never beyond pending borrowers
        max_predictive = min(
            int(safe_capacity * settings.max_predictive_overdial_ratio),
            capacity.pending_borrowers,
        )
        approved = min(requested, max_predictive)

        if approved == 0:
            return SafetyResult(
                decision=SafetyDecision.REJECT,
                approved_dials=0,
                reason="predictive_zero",
                explanation="Predictive request reduced to zero.",
            )

        if approved < requested:
            return SafetyResult(
                decision=SafetyDecision.REDUCE,
                approved_dials=approved,
                reason="predictive_over_limit",
                explanation=(
                    f"Reduced predictive request {requested} → {approved} "
                    f"(max_predictive={max_predictive}, safe_capacity={safe_capacity})."
                ),
            )

        return SafetyResult(
            decision=SafetyDecision.APPROVE,
            approved_dials=approved,
            reason="predictive_ok",
            explanation=f"Approved predictive {approved} dials.",
        )
