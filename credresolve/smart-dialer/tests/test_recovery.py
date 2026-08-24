"""Recovery and failure scenario tests."""

from datetime import datetime, timedelta, timezone

from app.events.handler import EventHandler
from app.models.entities import Agent, Borrower, Call
from app.providers.base import ProviderEvent
from app.providers.provider_a import ProviderA
from app.recovery.stale_reservation import RecoveryService
from app.repository.campaign_repo import CampaignRepository
from app.safety.controller import SafetyController
from app.pacing.progressive import ProgressivePacingEngine
from app.states.agent_states import AgentState
from app.states.call_states import CallState
from app.states.enums import SafetyDecision
import time


def test_worker_crash_stale_reservation_recovery(db_session, metrics):
    """
    WHAT: Agent reserved but worker crashed before dial.
    WHY: Lease expiry must release resources for other workers.
    """
    repo = CampaignRepository(db_session)
    campaign = repo.seed_campaign("recovery", 3, 10)
    agent_id = repo.reserve_agent_atomic(campaign.id, "crashed-worker")
    assert agent_id is not None

    agent = db_session.get(Agent, agent_id)
    agent.reservation_expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    db_session.commit()

    service = RecoveryService(db_session, metrics)
    recovered = service.recover_stale_reservations()
    assert recovered >= 1

    db_session.refresh(agent)
    assert agent.state == AgentState.AVAILABLE.value


def test_provider_outage_reduces_dialing(db_session):
    """WHAT: Provider health below threshold. WHY: Fallback/stop new dials."""
    repo = CampaignRepository(db_session)
    repo.record_provider_outcome("provider_b", False)
    for _ in range(10):
        repo.record_provider_outcome("provider_b", False)

    health = repo.get_provider_health("provider_b")
    assert health < 0.5

    campaign = repo.seed_campaign("outage", 10, 50)
    capacity = repo.get_capacity_snapshot(campaign.id)
    progressive = ProgressivePacingEngine()
    rec = progressive.recommend(capacity)
    safety = SafetyController()
    result = safety.evaluate(rec, capacity, health, 0.3, 0.3)
    assert result.decision == SafetyDecision.FALLBACK_TO_PROGRESSIVE


def test_failed_calls_release_resources(db_session, metrics):
    """WHAT: Call fails at provider. WHY: Agent/borrower must be released."""
    repo = CampaignRepository(db_session)
    campaign = repo.seed_campaign("fail-release", 2, 5)
    agent_id = repo.reserve_agent_atomic(campaign.id, "w1")
    borrower_id = repo.reserve_borrower_atomic(campaign.id, "w1")
    call = repo.create_call_record(campaign.id, agent_id, borrower_id, "w1", "fail-key")
    call.state = CallState.RINGING.value
    db_session.commit()

    handler = EventHandler(db_session, metrics)
    handler.process_event(call.id, "provider_a", ProviderEvent("f1", "pc-f", "FAILED", time.time()))

    agent = db_session.get(Agent, agent_id)
    borrower = db_session.get(Borrower, borrower_id)
    assert agent.state == AgentState.WRAP_UP.value
    assert borrower.state == "PENDING"


def test_completed_calls_release_agents(db_session, metrics):
    """WHAT: Call completes successfully. WHY: Agent returns to pool after wrap-up."""
    repo = CampaignRepository(db_session)
    campaign = repo.seed_campaign("complete-release", 2, 5)
    agent_id = repo.reserve_agent_atomic(campaign.id, "w1")
    borrower_id = repo.reserve_borrower_atomic(campaign.id, "w1")
    call = repo.create_call_record(campaign.id, agent_id, borrower_id, "w1", "complete-key")
    call.state = CallState.CONNECTED.value
    db_session.commit()

    handler = EventHandler(db_session, metrics)
    handler.process_event(call.id, "provider_a", ProviderEvent("c1", "pc-c", "COMPLETED", time.time()))
    handler.complete_wrap_up(agent_id)

    agent = db_session.get(Agent, agent_id)
    assert agent.state == AgentState.AVAILABLE.value
