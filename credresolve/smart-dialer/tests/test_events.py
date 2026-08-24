"""Event idempotency and ordering tests."""

import time

from app.events.handler import EventHandler
from app.models.entities import Call
from app.providers.base import ProviderEvent
from app.repository.campaign_repo import CampaignRepository
from app.states.call_states import CallState


def _setup_call(db_session):
    repo = CampaignRepository(db_session)
    campaign = repo.seed_campaign("events", 2, 5)
    agent_id = repo.reserve_agent_atomic(campaign.id, "w1")
    borrower_id = repo.reserve_borrower_atomic(campaign.id, "w1")
    call = repo.create_call_record(campaign.id, agent_id, borrower_id, "w1", "idem-1")
    call.provider_call_id = "pc-1"
    call.state = CallState.INITIATED.value
    db_session.commit()
    return call


def test_duplicate_events_are_idempotent(db_session, metrics):
    """
    WHAT: Same ANSWERED event delivered 3 times.
    WHY: Only one logical transition; no duplicate side effects.
    """
    call = _setup_call(db_session)
    handler = EventHandler(db_session, metrics)
    call.state = CallState.RINGING.value
    db_session.commit()

    for _ in range(3):
        result = handler.process_event(
            call.id, "provider_a",
            ProviderEvent("same-answered", "pc-1", "ANSWERED", time.time()),
        )
    assert metrics.duplicate_events >= 2
    db_session.refresh(call)
    assert call.state == CallState.ANSWERED.value


def test_out_of_order_events_do_not_corrupt_state(db_session, metrics):
    """
    WHAT: COMPLETED arrives before late ANSWERED.
    WHY: Terminal/out-of-order events must not regress state.
    """
    call = _setup_call(db_session)
    handler = EventHandler(db_session, metrics)
    call.state = CallState.CONNECTED.value
    db_session.commit()

    handler.process_event(call.id, "provider_b", ProviderEvent("done-1", "pc-1", "COMPLETED", time.time()))
    result = handler.process_event(call.id, "provider_b", ProviderEvent("late-ans", "pc-1", "ANSWERED", time.time()))

    db_session.refresh(call)
    assert call.state == CallState.COMPLETED.value
    assert result["status"] in {"ignored_terminal", "duplicate", "ignored_out_of_order"}
