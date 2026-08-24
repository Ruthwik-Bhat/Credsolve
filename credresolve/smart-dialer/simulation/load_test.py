"""Basic load test / scaling discussion benchmark."""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal, init_db
from app.repository.campaign_repo import CampaignRepository
from app.workers.dialer_worker import DialerWorker
from app.providers.provider_a import ProviderA


def benchmark(agent_counts: list[int], cycles: int = 3):
    init_db()
    results = []

    for num_agents in agent_counts:
        db = SessionLocal()
        repo = CampaignRepository(db)
        campaign = repo.seed_campaign(f"load-{num_agents}-{uuid.uuid4().hex[:8]}", num_agents, num_agents * 10)
        provider = ProviderA()
        worker = DialerWorker(db, provider, "load-worker")

        start = time.perf_counter()
        total_calls = 0
        for _ in range(cycles):
            result = worker.run_cycle(campaign.id)
            total_calls += len(result.get("call_ids", []))
        elapsed = time.perf_counter() - start

        results.append({
            "agents": num_agents,
            "cycles": cycles,
            "total_calls_created": total_calls,
            "elapsed_seconds": round(elapsed, 3),
            "cycles_per_second": round(cycles / elapsed, 3) if elapsed > 0 else 0,
        })
        db.close()

    return results


def print_scaling_analysis(results: list[dict]):
    print("\n=== Load Test Results ===")
    for r in results:
        print(r)

    print("\n=== Scaling Analysis ===")
    print("""
100 agents:
  - Bottleneck: SQLite write contention on agent reservation UPDATEs.
  - Each dial cycle performs multiple sequential commits.
  - Acceptable for prototype; single-file DB limits parallel workers.

1000 agents:
  - Bottleneck: O(n) capacity snapshot queries + reservation contention.
  - Worker cycles slow as agent/borrower scans grow without indexes.
  - Event processing remains manageable if provider throughput is mocked.

10000 agents:
  - First break: database transaction throughput on atomic reservations.
  - Secondary: pacing snapshot aggregation (full table scans).
  - Would need: PostgreSQL, indexed state columns, connection pooling,
    partitioned campaigns, async event ingestion, read replicas for metrics.

Improvements (not just 'add servers'):
  - Move to PostgreSQL with row-level locking
  - Index (campaign_id, state) on agents and borrowers
  - Batch reservation with SKIP LOCKED pattern
  - Separate event store from OLTP
  - Cache capacity with TTL + safety re-read before dial
  - Provider rate limiting and circuit breaker
""")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", nargs="+", type=int, default=[100, 200, 500])
    parser.add_argument("--cycles", type=int, default=3)
    args = parser.parse_args()
    results = benchmark(args.scale, args.cycles)
    print_scaling_analysis(results)


if __name__ == "__main__":
    main()
