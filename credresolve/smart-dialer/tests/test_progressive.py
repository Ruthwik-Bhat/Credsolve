"""Progressive dialer and capacity tests."""

from app.allocation.call_allocator import CallAllocator
from app.providers.provider_a import ProviderA
from app.repository.campaign_repo import CampaignRepository
from app.states.agent_states import AgentState
from app.workers.dialer_worker import DialerWorker
from app.states.enums import PacingMode


def test_progressive_never_exceeds_safe_capacity(db_session, metrics):
    """
    WHAT: Progressive mode with 5 available agents.
    WHY: Must not create more than 5 agent-bound calls.
    """
    repo = CampaignRepository(db_session)
    campaign = repo.seed_campaign("progressive-cap", num_agents=5, num_borrowers=50, pacing_mode="PROGRESSIVE")
    campaign.pacing_mode = "PROGRESSIVE"
    db_session.commit()

    provider = ProviderA()
    worker = DialerWorker(db_session, provider, "w1", metrics)
    result = worker.run_cycle(campaign.id, force_mode=PacingMode.PROGRESSIVE)

    assert result["approved_dials"] <= 5
    assert len(result["call_ids"]) <= 5


def test_agent_availability_drop_recalculates(db_session, metrics):
    """
    WHAT: Agents go offline suddenly.
    WHY: Safety must use live counts, not stale availability.
    """
    repo = CampaignRepository(db_session)
    campaign = repo.seed_campaign("agent-drop", num_agents=10, num_borrowers=50)
    from app.models.entities import Agent
    agents = db_session.query(Agent).filter(Agent.campaign_id == campaign.id).all()
    for agent in agents[4:]:
        agent.state = AgentState.OFFLINE.value
    db_session.commit()

    cap = repo.get_capacity_snapshot(campaign.id)
    assert cap.available_agents == 4

    worker = DialerWorker(db_session, ProviderA(), "w1", metrics)
    result = worker.run_cycle(campaign.id, force_mode=PacingMode.PROGRESSIVE)
    assert result["approved_dials"] <= 4
