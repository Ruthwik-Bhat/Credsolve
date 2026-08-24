"""Progressive pacing engine — deterministic safety baseline."""

from __future__ import annotations

from dataclasses import dataclass

from app.repository.campaign_repo import CapacitySnapshot


@dataclass
class PacingRecommendation:
    """Output from a pacing engine — a recommendation, NOT a dial action."""

    requested_dials: int
    mode: str
    explanation: str
    inputs: dict


class ProgressivePacingEngine:
    """
    Progressive mode: at most one outbound attempt per available agent slot.

    This is the deterministic safety baseline the Safety Controller can
    fall back to when predictive dialing is unsafe.
    """

    def recommend(self, capacity: CapacitySnapshot) -> PacingRecommendation:
        # Progressive: never exceed available agent count
        requested = capacity.safe_progressive_capacity

        explanation = (
            f"Progressive mode: {capacity.available_agents} available agents → "
            f"recommend {requested} dials (1:1 agent binding)."
        )

        return PacingRecommendation(
            requested_dials=requested,
            mode="PROGRESSIVE",
            explanation=explanation,
            inputs={
                "available_agents": capacity.available_agents,
                "reserved_agents": capacity.reserved_agents,
                "active_calls": capacity.active_calls,
            },
        )
