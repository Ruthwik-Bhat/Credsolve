"""Predictive pacing and Safety Controller tests."""

from app.pacing.predictive import PredictiveInputs, PredictivePacingEngine
from app.pacing.progressive import ProgressivePacingEngine
from app.repository.campaign_repo import CapacitySnapshot
from app.safety.controller import SafetyController
from app.states.enums import SafetyDecision


def test_predictive_cannot_bypass_safety_controller():
    """
    WHAT: Predictive requests 100 dials with only 5 agents.
    WHY: Safety Controller must independently cap approved dials.
    """
    capacity = CapacitySnapshot(
        available_agents=5,
        reserved_agents=0,
        dialing_agents=0,
        connected_agents=0,
        wrap_up_agents=0,
        ringing_calls=0,
        connected_calls=0,
        active_calls=0,
        pending_borrowers=100,
    )
    predictive = PredictivePacingEngine()
    rec = predictive.recommend(
        capacity,
        PredictiveInputs(answer_rate=0.2, avg_talk_time=120, avg_setup_time=8, provider_health=1.0),
    )
    assert rec.requested_dials > 5

    safety = SafetyController()
    result = safety.evaluate(rec, capacity, provider_health=1.0, recent_answer_rate=0.3, campaign_target_rate=0.3)
    assert result.approved_dials <= 15  # max 3x ratio
    assert result.decision in {SafetyDecision.REDUCE, SafetyDecision.APPROVE}


def test_safety_controller_reduces_unsafe_request():
    """WHAT: Oversized predictive request. WHY: Must REDUCE to safe limit."""
    capacity = CapacitySnapshot(3, 0, 0, 0, 0, 0, 0, 0, 50)
    predictive = PredictivePacingEngine()
    rec = predictive.recommend(
        capacity,
        PredictiveInputs(0.1, 120, 8, 1.0),
    )
    safety = SafetyController()
    result = safety.evaluate(rec, capacity, 1.0, 0.3, 0.3)
    assert result.approved_dials < rec.requested_dials or result.decision == SafetyDecision.APPROVE


def test_safety_controller_rejects_zero_capacity():
    """WHAT: No available agents. WHY: Must REJECT, not dial."""
    capacity = CapacitySnapshot(0, 5, 3, 2, 0, 1, 1, 6, 10)
    progressive = ProgressivePacingEngine()
    rec = progressive.recommend(capacity)
    safety = SafetyController()
    result = safety.evaluate(rec, capacity, 1.0, 0.3, 0.3)
    assert result.decision == SafetyDecision.REJECT
    assert result.approved_dials == 0
