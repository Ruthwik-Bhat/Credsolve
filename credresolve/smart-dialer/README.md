# SmartDialer — CredResolve AIML Engineer Assignment Prototype

A collections outbound dialer prototype with **Predictive pacing** (primary) and **Progressive fallback** (safety baseline).

## Problem Statement

Collections campaigns need to connect agents with borrowers efficiently. Predictive dialing starts more calls than available agents (betting on answer rates), while progressive dialing binds one call per agent. This prototype demonstrates both modes with a mandatory **Safety Controller** that prevents unsafe dialing.

## Final Question (Required by Assignment)

See **[docs/final-answer.md](docs/final-answer.md)** — how to maximize predictive utilization while retaining progressive safety.

## Assignment Checklist

See **[docs/assignment-checklist.md](docs/assignment-checklist.md)** for PDF requirement mapping.

## Architecture

```
Campaign → Pacing Engine (Predictive/Progressive) → Safety Controller → Call Allocator → Telecom Provider
```

See [docs/architecture.md](docs/architecture.md) for Mermaid diagrams and [docs/adr.md](docs/adr.md) for design decisions.

## Technology Choices

- **Python 3.11+** — explainable, interview-friendly
- **FastAPI** — HTTP API for campaigns, dial cycles, events
- **SQLAlchemy + SQLite** — atomic reservations without extra infra
- **Pytest** — correctness and concurrency tests

## Setup

```bash
cd smart-dialer
python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux/Mac
source .venv/bin/activate

pip install -r requirements.txt
```

## How to Run

### Start API server

```bash
uvicorn app.main:app --reload --app-dir .
```

### Seed a campaign

```bash
curl -X POST http://127.0.0.1:8000/campaigns/seed -H "Content-Type: application/json" -d "{\"name\":\"demo\",\"num_agents\":10,\"num_borrowers\":100}"
```

### Run a dial cycle

```bash
curl -X POST http://127.0.0.1:8000/dialer/run-cycle -H "Content-Type: application/json" -d "{\"campaign_id\":1}"
```

### View metrics

```bash
curl http://127.0.0.1:8000/metrics
```

## How to Run Tests

```bash
pytest
```

## How to Run Simulation

```bash
python simulation/run_simulation.py --scenario all --agents 20 --borrowers 200 --cycles 5
python simulation/run_simulation.py --scenario D --provider provider_b
```

Scenarios:
- **A:** 20% answer rate, 120s talk time
- **B:** 50% answer rate, 90s talk time
- **C:** 70% answer rate, 180s talk time
- **D:** Changing conditions + provider chaos

## How to Run Load Test

```bash
python simulation/load_test.py --scale 100 200 500 --cycles 3
```

## Example Output

```
=== Scenario A: Low answer rate, long talk ===
Cycle 1: requested=15 approved=12 decision=REDUCE
...
--- Metrics ---
  calls_initiated: 45
  calls_connected: 9
  answer_rate: 0.2
  safety_reductions: 3
```

## Failure Scenarios

| Scenario | Behavior |
|---|---|
| Worker crash after reserve | Lease expires → Recovery releases agent/borrower |
| Provider outage | Health drops → Safety FALLBACK_TO_PROGRESSIVE |
| Duplicate ANSWERED | Idempotent event store skips repeats |
| Out-of-order COMPLETED | Ignored if call already terminal |
| Agent availability drop | Next cycle reads live DB counts; Safety REDUCEs |

## Concurrency Strategy

Atomic SQL reservation:

```sql
UPDATE agents SET state='RESERVED' WHERE id=? AND state='AVAILABLE'
```

Only one worker gets `rowcount=1`. Read-then-write separately is unsafe because both workers can read AVAILABLE before either updates.

## Predictive Pacing

```
estimated_dials = ceil((desired_connected - connected_calls) / max(answer_rate, min_safe_rate))
```

The engine **recommends** dials; Safety Controller **approves** them. See pacing decision logs in DB table `pacing_decisions`.

## Safety Controller

Evaluates every pacing request independently:
- **APPROVE** — within safe limits
- **REDUCE** — cap to safe capacity
- **REJECT** — zero capacity
- **FALLBACK_TO_PROGRESSIVE** — provider unhealthy or answer rate degraded

## Scaling Discussion

| Scale | First Bottleneck |
|---|---|
| 100 agents | SQLite write contention on reservations |
| 1000 agents | Full-table capacity scans + reservation contention |
| 10000 agents | Transaction throughput; need PostgreSQL + indexes + event queue |

See load test output for benchmark numbers.

## Known Limitations

- SQLite limits parallel worker throughput
- Provider simulation is not real telecom latency
- Predictive formula is rule-based, not ML
- No UI dashboard (core system prioritized)

## Future Improvements

- PostgreSQL with `SKIP LOCKED` batch reservation
- Real-time metrics dashboard
- Per-campaign safety tuning
- Provider circuit breaker with exponential backoff

## Project Structure

```
smart-dialer/
├── app/           # Application code
├── tests/         # Pytest suite
├── simulation/    # Scenario runner + load test
├── docs/          # Architecture + ADR
├── README.md
├── requirements.txt
└── pytest.ini
```

## Executive Summary

> "SmartDialer separates prediction from safety. The Predictive Engine recommends dial volume based on answer rate and live capacity. The Safety Controller independently approves, reduces, rejects, or falls back to progressive mode. Only the Call Allocator touches the provider, using atomic DB reservations so two workers cannot book the same agent. Events are idempotent with explicit state machines, and stale reservations recover via leases after worker crashes."

