# Architecture — Dellivery NDR Rescue

## System Overview

```mermaid
flowchart LR
    TMS["TMS Sandbox API<br/>(30 req/min, 500s, Idempotency-Key)"] -->|Poll / Webhook| ING["Ingestion & Sync<br/>(app/tms/ingestion.py)"]
    ING --> DB["SQLite / PostgreSQL<br/>(ndrs, conversations, actions, events, jobs)"]
    DB --> SCHED["DB Scheduler<br/>(reminders, handoff, reconciler)"]
    CHAT["Customer Web Chat (/chat/:token)<br/>Eval Hooks (/api/eval/*)<br/>Ops Console (/ops)"] --> ORCH["Conversation Orchestrator<br/>(app/conversation/orchestrator.py)"]
    SCHED --> ORCH
    ORCH --> SAFE["Safety & Masking<br/>(SAFE-1..5)"]
    ORCH --> NLU["Rules NLU + Local Parsers<br/>(+ optional LLM on masked text)"]
    ORCH --> TPL["4-Language Templates<br/>(en, hi, hinglish, ta)"]
    ORCH --> WB["Write-Back Service<br/>(WB-1..11, validators)"]
    WB --> CLIENT["TMSClient<br/>(28/min limiter, priority lanes)"]
    CLIENT --> TMS
```

## Lost-Response Recovery Sequence (WB-1 to WB-7)

When the TMS commits a write (`POST /v1/shipments/{awb}/reattempt`) and drops the HTTP response (timeout or `5xx`), `WriteBackService` verifies state via `GET /v1/shipments/{awb}` before retrying with the exact same `Idempotency-Key`:

```mermaid
sequenceDiagram
    participant Orch as Orchestrator / Caller
    participant WB as WriteBackService
    participant DB as SQLite / Postgres (actions, jobs, events)
    participant TMS as TMS Client / Sandbox

    Orch->>WB: execute_write(awb, ndr_id, reattempt, payload)
    WB->>WB: Validate date/slot & compute Idempotency-Key (WB-1)
    WB->>DB: INSERT Action(status="pending", key, encrypted payload) (WB-2)
    DB-->>WB: Committed
    WB->>DB: UPDATE status="sending", attempts=1 + append write_attempted
    WB->>TMS: POST /v1/shipments/{awb}/reattempt (Idempotency-Key)
    Note over TMS: TMS commits REATTEMPT_SCHEDULED, response lost!
    TMS--xWB: Timeout / 5xx (TMSUnavailableError)

    WB->>TMS: GET /v1/shipments/{awb} (PRIORITY_WRITE) (WB-6)
    alt Change visible (status == REATTEMPT_SCHEDULED)
        TMS-->>WB: 200 {status: REATTEMPT_SCHEDULED, next_attempt}
        WB->>DB: UPDATE status="succeeded", confirmed_at + append write_succeeded
        WB-->>Orch: Action(status="succeeded")
    else Change NOT visible
        TMS-->>WB: 200 {status: NDR}
        WB->>TMS: Retry POST with SAME Idempotency-Key & bytes (WB-3)
        alt Still unresolved after max_attempts
            WB->>DB: UPDATE status="unknown" + INSERT Job(reconcile_action) (WB-7)
            WB-->>Orch: Action(status="unknown")
        end
    end
```
