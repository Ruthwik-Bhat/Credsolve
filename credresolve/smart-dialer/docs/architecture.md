# SmartDialer Architecture

## System Overview

```mermaid
flowchart TB
    subgraph Campaign Layer
        C[Campaign Manager]
    end

    subgraph Workers
        W1[Dialer Worker 1]
        W2[Dialer Worker N]
    end

    subgraph Pacing Layer
        PE[Predictive Pacing Engine]
        PR[Progressive Pacing Engine]
    end

    subgraph Safety Layer
        SC[Safety Controller]
    end

    subgraph Allocation
        CA[Call Allocator]
    end

    subgraph Providers
        PI[TelecomProvider Interface]
        PA[Provider A]
        PB[Provider B]
    end

    subgraph Events
        EH[Event Handler]
        REC[Recovery Service]
    end

    DB[(SQLite Database)]

    C --> W1
    C --> W2
    W1 --> PE
    W1 --> PR
    PE -->|recommend N dials| SC
    PR -->|recommend N dials| SC
    SC -->|approved dials only| CA
    CA --> PI
    PI --> PA
    PI --> PB
    PA --> EH
    PB --> EH
    EH --> DB
    CA --> DB
    SC --> DB
    REC --> DB
    W1 --> DB
```

## Agent State Machine

```mermaid
stateDiagram-v2
    [*] --> OFFLINE
    OFFLINE --> AVAILABLE
    AVAILABLE --> RESERVED
    RESERVED --> DIALING
    DIALING --> CONNECTED
    CONNECTED --> WRAP_UP
    WRAP_UP --> AVAILABLE
    AVAILABLE --> PAUSED
    PAUSED --> AVAILABLE
    RESERVED --> AVAILABLE : timeout/fail
    DIALING --> AVAILABLE : fail
```

## Call State Machine

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> RESERVED
    RESERVED --> INITIATED
    INITIATED --> RINGING
    RINGING --> ANSWERED
    ANSWERED --> CONNECTED
    CONNECTED --> COMPLETED
    INITIATED --> FAILED
    RINGING --> FAILED
    CONNECTED --> FAILED
    QUEUED --> CANCELLED
```

## Safety Boundary

The Predictive Pacing Engine **never** calls the provider. Only the Call Allocator can initiate calls, and only after Safety Controller approval.

## Concurrency Strategy

Atomic reservation via SQL:

```sql
UPDATE agents SET state='RESERVED' WHERE id=? AND state='AVAILABLE'
```

Only one worker gets `rowcount=1`.

## Event Flow

1. Provider sends webhook/event
2. EventHandler checks idempotency (event_id + provider)
3. Validates transition against call state machine
4. Ignores out-of-order regressions
5. Updates agent/borrower on terminal events

## Recovery Flow

1. Worker reserves agent/borrower with lease TTL
2. Worker crashes before dial completes
3. RecoveryService finds expired reservations
4. Releases agent → AVAILABLE, borrower → PENDING
