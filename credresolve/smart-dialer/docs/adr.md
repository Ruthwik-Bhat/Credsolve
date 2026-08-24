# Architecture Decision Record (ADR)

## 1. Python + FastAPI

**Decision:** Python 3.11+ with FastAPI for HTTP API and worker orchestration.

**Why:** Assignment values explainability; Python is easy to defend in interviews.

**Problem it solves:** Rapid prototype with clear structure and testability.

**Trade-offs:** GIL limits CPU parallelism; acceptable for I/O-bound dialer prototype.

**Harder:** Ultra-low-latency event processing at massive scale.

**At larger scale:** Keep core logic; add dedicated worker processes and async queue.

---

## 2. SQLite

**Decision:** SQLite with WAL mode for persistence.

**Why:** Zero infrastructure; supports atomic UPDATE for reservation races.

**Problem it solves:** Concurrency-safe reservations without Redis/Kafka.

**Trade-offs:** Write contention under many parallel workers; single-file limits.

**Harder:** Horizontal scaling beyond one machine.

**At larger scale:** PostgreSQL with `(campaign_id, state)` indexes and connection pooling.

---

## 3. Explicit State Machines

**Decision:** Enum-based agent/call states with validated transitions.

**Why:** Assignment requires explicit lifecycles; prevents invalid states.

**Problem it solves:** Out-of-order/duplicate events corrupting state.

**Trade-offs:** More boilerplate than free-form strings.

**Harder:** Adding new states requires updating transition tables.

**At larger scale:** Same pattern; possibly code-generated from schema.

---

## 4. Database Atomic Reservation

**Decision:** `UPDATE ... WHERE state = AVAILABLE` with rowcount check.

**Why:** Assignment requires real concurrency safety; read-then-write races.

**Problem it solves:** Two workers reserving same agent/borrower.

**Trade-offs:** DB round-trip per reservation; simpler than distributed locks.

**Harder:** High-throughput batch allocation.

**At larger scale:** PostgreSQL `FOR UPDATE SKIP LOCKED` batch selection.

---

## 5. Rule-Based Predictive Pacing

**Decision:** Statistical formula using answer rate, ringing/connected counts.

**Why:** Assignment says no complicated ML unless justified; must be explainable.

**Problem it solves:** "Why 17 calls instead of 10?" — logged in pacing decisions.

**Trade-offs:** Cannot adapt to complex non-stationary patterns.

**Harder:** Optimizing for varying borrower segments.

**At larger scale:** ML model as *advisor* still gated by Safety Controller.

---

## 6. Safety Controller as Mandatory Gate

**Decision:** Separate component; Call Allocator only accepts approved dials.

**Why:** Core assignment requirement; predictive must not bypass safety.

**Problem it solves:** Over-dialing during answer-rate drops or provider outages.

**Trade-offs:** Extra latency per cycle (DB reads).

**Harder:** Tuning thresholds for different campaigns.

**At larger scale:** Real-time metrics stream feeding health scores.

---

## 7. Provider Abstraction

**Decision:** `TelecomProvider` interface with Provider A (reliable) and B (chaotic).

**Why:** Assignment requires two mocks with different behavior.

**Problem it solves:** Test failure modes without real telecom.

**Trade-offs:** Simulation differs from production latency profiles.

**Harder:** Mapping real provider webhook schemas.

**At larger scale:** Adapter per vendor; shared idempotency layer.

---

## 8. Event Idempotency

**Decision:** `processed_events` table with unique `(event_id, provider_name)`.

**Why:** Provider B sends duplicate/out-of-order events.

**Problem it solves:** Double ANSWERED must not double-connect.

**Trade-offs:** Storage growth; need retention policy in production.

**Harder:** Providers without stable event IDs.

**At larger scale:** Event store with partition keys by call_id.

---

## 9. Lease-Based Recovery

**Decision:** Reservation TTL + RecoveryService sweep.

**Why:** Demonstrate worker crash recovery without complex heartbeat cluster.

**Problem it solves:** Stale RESERVED agents blocking capacity.

**Trade-offs:** TTL tuning; false recovery if worker is slow not dead.

**Harder:** Distinguishing slow vs crashed workers.

**At larger scale:** Worker heartbeats + distributed lease (Redis/DB advisory locks).

---

## 10. No Kafka/Redis/Kubernetes

**Decision:** Monolith with SQLite; no message broker or orchestrator.

**Why:** Assignment explicitly values simplicity over unnecessary infra.

**Problem it solves:** Focus evaluation on correctness and design reasoning.

**Trade-offs:** Not production-ready for high scale.

**Harder:** Multi-region, multi-tenant isolation.

**At larger scale:** Add queue for events, Redis for leases, K8s for worker scaling — only when metrics prove need.
