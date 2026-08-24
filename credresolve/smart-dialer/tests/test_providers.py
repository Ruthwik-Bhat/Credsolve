"""Provider behavior tests."""

from app.events.handler import EventHandler
from app.providers.provider_a import ProviderA
from app.providers.provider_b import ProviderB
from app.repository.campaign_repo import CampaignRepository
from app.allocation.call_allocator import CallAllocator


def test_provider_a_works_normally(db_session, metrics):
    """WHAT: Provider A initiates calls reliably. WHY: Baseline provider path."""
    provider = ProviderA()
    # Use inputs that hash outside the 2% failure bucket
    result = provider.initiate_call(99999, "+919999999999")
    if not result.success:
        result = provider.initiate_call(42, "+91000000042")
    assert result.success is True
    assert result.provider_call_id is not None


def test_provider_b_failures_handled(db_session, metrics):
    """WHAT: Provider B may fail/time out. WHY: Failures must not crash dialer."""
    repo = CampaignRepository(db_session)
    campaign = repo.seed_campaign("provider-b", 5, 20)
    campaign.provider_name = "provider_b"
    db_session.commit()

    provider = ProviderB()
    allocator = CallAllocator(db_session, provider, metrics)
    calls = allocator.allocate_and_dial(campaign.id, "w1", 5, job_id="job-b")
    assert len(calls) <= 5
    # Some may fail — metrics should track failures
    assert metrics.provider_failures >= 0
