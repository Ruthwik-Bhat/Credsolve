"""Predictive pacing engine — statistical dial-rate recommendation."""

from __future__ import annotations

from dataclasses import dataclass
import math

from app.config import settings
from app.pacing.progressive import PacingRecommendation
from app.repository.campaign_repo import CapacitySnapshot


@dataclass
class PredictiveInputs:
    answer_rate: float
    avg_talk_time: float
    avg_setup_time: float
    provider_health: float


class PredictivePacingEngine:
    """
    Rule-based predictive pacing.

    Answers: "How many calls do I THINK we should start?"
    Does NOT place calls — only returns a recommendation for Safety Controller.
    """

    def __init__(self, minimum_safe_rate: float | None = None, max_overdial_ratio: float | None = None):
        self.minimum_safe_rate = minimum_safe_rate or settings.minimum_safe_answer_rate
        self.max_overdial_ratio = max_overdial_ratio or settings.max_predictive_overdial_ratio

    def recommend(
        self,
        capacity: CapacitySnapshot,
        inputs: PredictiveInputs,
    ) -> PacingRecommendation:
        effective_rate = max(inputs.answer_rate, self.minimum_safe_rate)

        # Agents we want connected soon, including ringing calls likely to connect
        desired_connected = (
            capacity.available_agents
            + capacity.ringing_calls * effective_rate
        )

        gap = max(0.0, desired_connected - capacity.connected_calls)

        estimated_dials = math.ceil(gap / effective_rate) if effective_rate > 0 else 0

        # Cap by predictive overdial ratio relative to available agents
        max_cap = max(1, int(capacity.available_agents * self.max_overdial_ratio))
        requested = min(estimated_dials, max_cap)

        # Provider health reduces aggressiveness
        if inputs.provider_health < 1.0:
            requested = int(requested * inputs.provider_health)

        explanation = (
            f"Predictive mode: desired_connected={desired_connected:.1f}, "
            f"connected={capacity.connected_calls}, gap={gap:.1f}, "
            f"answer_rate={effective_rate:.2f}, "
            f"estimated_dials=ceil({gap:.1f}/{effective_rate:.2f})={estimated_dials}, "
            f"capped to {requested} (max_cap={max_cap}, provider_health={inputs.provider_health:.2f})."
        )

        return PacingRecommendation(
            requested_dials=max(0, requested),
            mode="PREDICTIVE",
            explanation=explanation,
            inputs={
                "available_agents": capacity.available_agents,
                "ringing_calls": capacity.ringing_calls,
                "connected_calls": capacity.connected_calls,
                "answer_rate": effective_rate,
                "provider_health": inputs.provider_health,
                "estimated_raw": estimated_dials,
                "max_cap": max_cap,
            },
        )
