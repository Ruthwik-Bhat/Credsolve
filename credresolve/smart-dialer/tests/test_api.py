"""FastAPI integration tests."""

import uuid

from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


def setup_module():
    Base.metadata.create_all(bind=engine)


client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_seed_and_run_cycle():
    seed = client.post(
        "/campaigns/seed",
        json={
            "name": f"api-test-{uuid.uuid4().hex[:8]}",
            "num_agents": 5,
            "num_borrowers": 20,
        },
    )
    assert seed.status_code == 200
    campaign_id = seed.json()["campaign_id"]

    capacity = client.get(f"/campaigns/{campaign_id}/capacity")
    assert capacity.status_code == 200
    assert capacity.json()["available_agents"] == 5

    cycle = client.post(
        "/dialer/run-cycle",
        json={"campaign_id": campaign_id, "force_mode": "PROGRESSIVE"},
    )
    assert cycle.status_code == 200
    body = cycle.json()
    assert body["mode"] == "PROGRESSIVE"
    assert body["approved_dials"] <= 5


def test_metrics_endpoint():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "calls_initiated" in response.json()
