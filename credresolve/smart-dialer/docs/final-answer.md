# Final Question — CredResolve Tech Assignment

> **Question:** How would you build a SmartDialer that gets as much of the utilization benefit of predictive dialing as possible, while retaining the deterministic safety characteristics of progressive dialing?

## Short Answer

Use **predictive pacing as a recommender, not an executor**. Let it estimate how many calls to *attempt* based on answer rate, ringing calls, and talk-time trends — but never let it reserve agents or dial directly. Place a **Safety Controller** between pacing and the telecom provider that enforces progressive-style hard limits on every cycle: never more live outbound attempts than there are agent slots that can realistically absorb a connected borrower.

When conditions are stable and provider health is good, Safety **approves** a predictive request (possibly after a small reduction). When answer rate drops, agents disappear, or the provider degrades, Safety **falls back to progressive behaviour** — one agent-bound call per available agent — automatically. The pacing engine can be aggressive; the Safety layer is always conservative and reads **live** capacity from the database, not cached guesses.

## How Our Prototype Implements This

```
Campaign → Predictive Engine (recommends N) → Safety Controller (approves M ≤ safe cap) → Call Allocator → Provider
                      ↑                                    │
                      └──── FALLBACK_TO_PROGRESSIVE ───────┘
```

1. **Predictive Engine** computes `estimated_dials = ceil(gap / answer_rate)` using ringing calls, connected calls, and historical answer rate. It logs *why* it recommended that number.

2. **Safety Controller** independently computes `safe_capacity` from live agent counts and caps predictive overdialing (e.g. max 3× available agents). It can APPROVE, REDUCE, REJECT, or FALLBACK_TO_PROGRESSIVE when provider health or answer rate degrades.

3. **Call Allocator** is the only component that reserves agents atomically and calls the provider — so the safety boundary cannot be bypassed.

4. **Progressive mode is the floor, not the ceiling.** Predictive chases utilization; progressive defines the worst-case safe behaviour when uncertainty spikes.

## Why This Preserves Progressive Safety

| Progressive guarantee | How we retain it |
|---|---|
| Never more than one call per available agent (in fallback) | Safety FALLBACK uses progressive formula |
| Deterministic capacity | Safety reads DB every cycle; no stale cache |
| No abandoned connected calls from over-dial | Hard cap + degradation triggers reduce before harm |
| Explainable decisions | `pacing_decisions` table logs request vs approved |

## What We Deliberately Do NOT Do

- Let the predictive model disable Safety (no code path exists).
- Blindly retry failed provider calls during outage (would amplify load).
- Cache agent availability for pacing decisions.

## If We Had Another Week

- Add **connected-call ceiling**: reject new dials when `ringing + connected` approaches agent count (compliance guard for "more answers than agents").
- Tune per-campaign safety ratios from simulation data.
- Move reservations to PostgreSQL with `SKIP LOCKED` for scale without changing the safety pattern.

## One-Sentence Summary

> **Be predictive in recommendation, progressive in enforcement** — the algorithm proposes speed; the Safety Controller guarantees the system never outruns the agents it actually has.
