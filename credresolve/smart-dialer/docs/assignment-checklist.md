# Assignment Checklist — Official PDF vs Implementation

Source: `AIML_Engineer_Tech Assignment - Hiring 2026.pdf`

## Required Submission Items

| PDF requirement | Status | Location |
|---|---|---|
| Working source code | Done | `app/` |
| README with setup | Done | `README.md` |
| Architecture diagram | Done | `docs/architecture.md` |
| Agent state machine | Done | `app/states/agent_states.py`, diagram in docs |
| Call state machine | Done | `app/states/call_states.py`, diagram in docs |
| Progressive Dialer | Done | `app/pacing/progressive.py` |
| Predictive Pacing Engine | Done | `app/pacing/predictive.py` |
| Safety Controller | Done | `app/safety/controller.py` |
| Mock telecom providers (≥2) | Done | `app/providers/provider_a.py`, `provider_b.py` |
| Tests | Done | `tests/` — 15 passing |
| Basic simulation | Done | `simulation/run_simulation.py` |
| Basic load test | Done | `simulation/load_test.py` |
| Architecture decision document | Done | `docs/adr.md` |
| **Final question answer** | Done | `docs/final-answer.md` |

## Core Architecture (PDF page 2)

```
Campaign → Pacing Engine → Safety Controller → Call Allocator → Telecom Provider
```

Implemented. Predictive never places calls directly.

## Agent States (PDF page 3)

OFFLINE, AVAILABLE, RESERVED, DIALING, CONNECTED, WRAP_UP, PAUSED — all implemented.

## Call States (PDF page 3)

QUEUED through CANCELLED — all implemented with transition validation.

## Concurrency (PDF page 3–4)

Atomic `UPDATE ... WHERE state = AVAILABLE` — tested in `tests/test_concurrency.py`.

## Failure Cases (PDF page 5)

| Scenario | Status | Evidence |
|---|---|---|
| Worker crash | Done | `app/recovery/stale_reservation.py`, test |
| Provider outage | Done | Safety fallback, provider health |
| Agent availability drop | Done | Scenario D sim + test |
| Duplicate events | Done | Idempotent `processed_events` |
| Out-of-order events | Done | Priority + terminal state guards |

## Simulation Scenarios (PDF page 6)

| Scenario | Answer Rate | Talk Time | Status |
|---|---|---|---|
| A | 20% | 120s | Done |
| B | 50% | 90s | Done |
| C | 70% | 180s | Done |
| D | Changing | Changing | Done — dynamic schedule + agent drop |

Metrics tracked: agent utilization, calls initiated/connected, safety decisions, pacing.

## Scale Discussion (PDF page 6)

100 → 1,000 → 10,000 agents discussed in load test + ADR.

## Evaluation Rubric Alignment

| Area | Weight | Covered |
|---|---|---|
| System design | 20% | Layered architecture, diagrams, ADR |
| Distributed systems & concurrency | 15% | Atomic reservation, idempotency |
| Progressive dialing | 10% | 1:1 capacity enforcement |
| Predictive pacing | 15% | Rule-based formula + explainability |
| Safety & correctness | 15% | Non-bypassable Safety Controller |
| Failure handling | 10% | Provider B, recovery, events |
| Testing & performance | 10% | 15 tests, load benchmark |
| Code quality & documentation | 5% | README, type hints, structure |

## Note on Assignment Wording

PDF says "solve **one of** Progressive or Predictive mode." We implemented **both** with Predictive primary and Progressive as Safety fallback — this exceeds the minimum and directly answers the final question.
