"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db, init_db
from app.events.handler import EventHandler
from app.metrics import MetricsCollector
from app.providers.base import ProviderEvent
from app.providers.factory import get_provider
from app.recovery.stale_reservation import RecoveryService
from app.repository.campaign_repo import CampaignRepository
from app.workers.dialer_worker import DialerWorker

# Shared metrics for API observability (prototype scope)
global_metrics = MetricsCollector()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="SmartDialer", version="0.1.0", lifespan=lifespan)


class SeedRequest(BaseModel):
    name: str = "demo-campaign"
    num_agents: int = 10
    num_borrowers: int = 100
    pacing_mode: str = "PREDICTIVE"
    provider_name: str = "provider_a"


class DialCycleRequest(BaseModel):
    campaign_id: int
    worker_id: str | None = None
    force_mode: str | None = None


class ProviderEventRequest(BaseModel):
    event_id: str
    provider_call_id: str
    event_type: str
    timestamp: float = 0.0


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/campaigns/seed")
def seed_campaign(req: SeedRequest, db: Session = Depends(get_db)):
    repo = CampaignRepository(db)
    campaign = repo.seed_campaign(req.name, req.num_agents, req.num_borrowers, req.pacing_mode)
    campaign.provider_name = req.provider_name
    db.commit()
    return {"campaign_id": campaign.id, "name": campaign.name}


@app.get("/campaigns/{campaign_id}/capacity")
def get_capacity(campaign_id: int, db: Session = Depends(get_db)):
    repo = CampaignRepository(db)
    cap = repo.get_capacity_snapshot(campaign_id)
    return {
        "available_agents": cap.available_agents,
        "reserved_agents": cap.reserved_agents,
        "ringing_calls": cap.ringing_calls,
        "connected_calls": cap.connected_calls,
        "safe_progressive_capacity": cap.safe_progressive_capacity,
        "pending_borrowers": cap.pending_borrowers,
    }


@app.post("/dialer/run-cycle")
def run_dial_cycle(req: DialCycleRequest, db: Session = Depends(get_db)):
    campaign = CampaignRepository(db).get_campaign(req.campaign_id)
    if not campaign:
        raise HTTPException(404, "Campaign not found")
    provider = get_provider(campaign.provider_name)
    worker = DialerWorker(db, provider, req.worker_id, global_metrics)
    force = None
    if req.force_mode:
        from app.states.enums import PacingMode
        force = PacingMode(req.force_mode)
    return worker.run_cycle(req.campaign_id, force_mode=force)


@app.post("/calls/{call_id}/events")
def process_call_event(call_id: int, req: ProviderEventRequest, db: Session = Depends(get_db)):
    from app.models.entities import Call
    call = db.get(Call, call_id)
    if not call:
        raise HTTPException(404, "Call not found")
    campaign = CampaignRepository(db).get_campaign(call.campaign_id)
    handler = EventHandler(db, global_metrics)
    event = ProviderEvent(req.event_id, req.provider_call_id, req.event_type, req.timestamp)
    return handler.process_event(call_id, campaign.provider_name if campaign else "provider_a", event)


@app.post("/recovery/run")
def run_recovery(db: Session = Depends(get_db)):
    service = RecoveryService(db, global_metrics)
    count = service.recover_stale_reservations()
    return {"recovered": count}


@app.get("/metrics")
def get_metrics():
    return global_metrics.summary()
