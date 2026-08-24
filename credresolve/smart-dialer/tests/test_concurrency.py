"""Concurrency tests — atomic agent/borrower reservation."""

import threading
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.repository.campaign_repo import CampaignRepository


def _make_repo(db_path: str) -> CampaignRepository:
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    return CampaignRepository(session), session


def test_two_workers_cannot_reserve_same_agent(tmp_path):
    """
    WHAT: Two workers racing to reserve the single available agent.
    WHY: Core assignment requirement — no double booking under concurrency.
    """
    db_path = tmp_path / "agents.db"
    repo, session = _make_repo(str(db_path))
    campaign = repo.seed_campaign("concurrency-test", num_agents=1, num_borrowers=10)
    campaign_id = campaign.id
    session.close()

    results: list[int | None] = []
    lock = threading.Lock()

    def worker(wid: str):
        repo, session = _make_repo(str(db_path))
        agent_id = repo.reserve_agent_atomic(campaign_id, wid)
        with lock:
            results.append(agent_id)
        session.close()

    threads = [threading.Thread(target=worker, args=(f"worker-{i}",)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    successful = [r for r in results if r is not None]
    assert len(successful) == 1


def test_two_workers_cannot_allocate_same_borrower(tmp_path):
    """
    WHAT: Five workers racing to reserve one borrower.
    WHY: Prevents duplicate outbound calls to same person.
    """
    db_path = tmp_path / "borrowers.db"
    repo, session = _make_repo(str(db_path))
    campaign = repo.seed_campaign("borrower-race", num_agents=10, num_borrowers=1)
    campaign_id = campaign.id
    session.close()

    results: list[int | None] = []
    lock = threading.Lock()

    def worker(wid: str):
        repo, session = _make_repo(str(db_path))
        bid = repo.reserve_borrower_atomic(campaign_id, wid)
        with lock:
            results.append(bid)
        session.close()

    threads = [threading.Thread(target=worker, args=(f"w-{i}",)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    successful = [r for r in results if r is not None]
    assert len(successful) == 1
