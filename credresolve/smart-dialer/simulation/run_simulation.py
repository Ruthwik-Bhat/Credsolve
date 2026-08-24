"""Basic simulation engine for SmartDialer scenarios."""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal, init_db
from app.events.handler import EventHandler
from app.metrics import MetricsCollector
from app.models.entities import Agent, Call
from app.providers.base import ProviderEvent
from app.providers.factory import get_provider
from app.recovery.stale_reservation import RecoveryService
from app.repository.campaign_repo import CampaignRepository
from app.states.agent_states import AgentState
from app.workers.dialer_worker import DialerWorker


SCENARIOS = {
    "A": {"answer_rate": 0.20, "talk_time": 120, "description": "Low answer rate, long talk"},
    "B": {"answer_rate": 0.50, "talk_time": 90, "description": "Medium answer rate"},
    "C": {"answer_rate": 0.70, "talk_time": 180, "description": "High answer rate, long talk"},
    "D": {"answer_rate": 0.40, "talk_time": 100, "description": "Changing conditions"},
}

# Scenario D schedule: conditions change each cycle; cycle 2 drops 40% of agents.
SCENARIO_D_SCHEDULE = [
    {"answer_rate": 0.50, "talk_time": 90, "provider": "provider_a", "agent_drop_pct": 0.0},
    {"answer_rate": 0.50, "talk_time": 90, "provider": "provider_a", "agent_drop_pct": 0.40},
    {"answer_rate": 0.20, "talk_time": 120, "provider": "provider_b", "agent_drop_pct": 0.0},
    {"answer_rate": 0.70, "talk_time": 180, "provider": "provider_b", "agent_drop_pct": 0.0},
    {"answer_rate": 0.10, "talk_time": 60, "provider": "provider_b", "agent_drop_pct": 0.0},
]


def drop_agents(db, campaign_id: int, drop_fraction: float) -> int:
    """Simulate agents disappearing (e.g. 100 -> 60). Drops non-CONNECTED agents first."""
    if drop_fraction <= 0:
        return 0
    agents = (
        db.query(Agent)
        .filter(Agent.campaign_id == campaign_id)
        .order_by(Agent.id.desc())
        .all()
    )
    to_drop = int(len(agents) * drop_fraction)
    dropped = 0
    for agent in agents:
        if dropped >= to_drop:
            break
        if agent.state != AgentState.CONNECTED.value:
            agent.state = AgentState.OFFLINE.value
            dropped += 1
    db.commit()
    return dropped


def process_call_events(db, handler, prov, call_id: int, provider_name: str, answer_rate: float, talk_time: float):
    call = db.get(Call, call_id)
    if not call or not call.provider_call_id:
        return
    events: list[ProviderEvent] = []

    def capture(ev: ProviderEvent):
        events.append(ev)

    prov.simulate_events(
        call.id,
        call.provider_call_id,
        capture,
        answer_probability=answer_rate,
        talk_time_seconds=talk_time,
    )
    for ev in events:
        handler.process_event(call.id, provider_name, ev)


def run_scenario(
    scenario_id: str,
    num_agents: int = 20,
    num_borrowers: int = 200,
    cycles: int = 5,
    provider: str = "provider_a",
):
    init_db()
    db = SessionLocal()
    metrics = MetricsCollector()
    repo = CampaignRepository(db)

    scenario = SCENARIOS[scenario_id]
    print(f"\n=== Scenario {scenario_id}: {scenario['description']} ===")

    campaign = repo.seed_campaign(
        f"sim-{scenario_id}-{uuid.uuid4().hex[:8]}",
        num_agents,
        num_borrowers,
        "PREDICTIVE",
    )
    db.commit()

    handler = EventHandler(db, metrics)
    recovery = RecoveryService(db, metrics)
    current_provider_name = provider

    for cycle in range(cycles):
        if scenario_id == "D":
            schedule = SCENARIO_D_SCHEDULE[cycle % len(SCENARIO_D_SCHEDULE)]
            answer_rate = schedule["answer_rate"]
            talk_time = schedule["talk_time"]
            current_provider_name = schedule["provider"]
            if schedule["agent_drop_pct"] > 0:
                dropped = drop_agents(db, campaign.id, schedule["agent_drop_pct"])
                cap = repo.get_capacity_snapshot(campaign.id)
                print(
                    f"  [D] Agent drop: {dropped} agents OFFLINE -> "
                    f"{cap.available_agents} still AVAILABLE"
                )
            print(
                f"  [D] Cycle {cycle+1} conditions: answer_rate={answer_rate}, "
                f"talk_time={talk_time}s, provider={current_provider_name}"
            )
        else:
            answer_rate = scenario["answer_rate"]
            talk_time = scenario["talk_time"]
            current_provider_name = provider

        campaign.provider_name = current_provider_name
        campaign.target_answer_rate = answer_rate
        db.commit()

        prov = get_provider(current_provider_name)
        worker = DialerWorker(db, prov, f"sim-worker-{cycle}", metrics)
        result = worker.run_cycle(campaign.id)

        print(
            f"Cycle {cycle+1}: requested={result['requested_dials']} "
            f"approved={result['approved_dials']} decision={result['safety_decision']}"
        )
        if result.get("pacing_explanation"):
            print(f"  Pacing: {result['pacing_explanation'][:120]}...")

        for call_id in result.get("call_ids", []):
            process_call_events(db, handler, prov, call_id, current_provider_name, answer_rate, talk_time)

        recovery.recover_stale_reservations()
        time.sleep(0.05)

    cap = repo.get_capacity_snapshot(campaign.id)
    summary = metrics.summary()
    summary["agent_utilization"] = round(metrics.agent_utilization(num_agents, cap.connected_agents), 4)
    summary["safety_decisions_logged"] = len(metrics.pacing_decisions)

    print("\n--- Metrics (assignment-required) ---")
    print(f"  agent_utilization: {summary['agent_utilization']}")
    print(f"  calls_initiated: {summary['calls_initiated']}")
    print(f"  calls_connected: {summary['calls_connected']}")
    print(f"  answer_rate: {summary['answer_rate']}")
    print(f"  safety_approvals: {summary['safety_approvals']}")
    print(f"  safety_reductions: {summary['safety_reductions']}")
    print(f"  safety_rejections: {summary['safety_rejections']}")
    print(f"  progressive_fallbacks: {summary['progressive_fallbacks']}")
    print(f"  provider_failures: {summary['provider_failures']}")
    print(f"  duplicate_events: {summary['duplicate_events']}")
    print(f"  out_of_order_events: {summary['out_of_order_events']}")

    db.close()
    return summary


def main():
    parser = argparse.ArgumentParser(description="SmartDialer Simulation")
    parser.add_argument("--scenario", choices=["A", "B", "C", "D", "all"], default="all")
    parser.add_argument("--agents", type=int, default=20)
    parser.add_argument("--borrowers", type=int, default=200)
    parser.add_argument("--cycles", type=int, default=5)
    parser.add_argument("--provider", default="provider_a", choices=["provider_a", "provider_b"])
    args = parser.parse_args()

    if args.scenario == "all":
        for sid in ["A", "B", "C", "D"]:
            cycles = len(SCENARIO_D_SCHEDULE) if sid == "D" else args.cycles
            agents = 100 if sid == "D" else args.agents
            run_scenario(sid, agents, args.borrowers, cycles, args.provider)
    else:
        cycles = len(SCENARIO_D_SCHEDULE) if args.scenario == "D" else args.cycles
        agents = 100 if args.scenario == "D" else args.agents
        run_scenario(args.scenario, agents, args.borrowers, cycles, args.provider)


if __name__ == "__main__":
    main()
