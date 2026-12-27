# Architecture — Dellivery NDR Rescue

## 1. System Architecture

```mermaid
flowchart LR
    TMS["Legacy TMS (30 req/min, 500s)"] -->|Poll / Webhook| ING["Ingestion & Sync (app/tms/ingestion.py)"]
    ING --> DB["PostgreSQL / SQLite"]
    DB --> SCHED["DB Scheduler (app/scheduler/worker.py)"]
    UI["React + Vite SPA (/chat, /demo, /ops)"] --> API["FastAPI Backend (app/main.py)"]
    EVAL["Eval Hooks (/api/eval/*)"] --> API
    API --> ORCH["Conversation Orchestrator (app/conversation/orchestrator.py)"]
    SCHED --> ORCH
    ORCH --> SAFE["Safety & Masking (app/safety/masking.py)"]
    ORCH --> NLU["Rules NLU + Local Parsers + Optional LLM"]
    ORCH --> TPL["4-Language Templates (en, hi, hinglish, ta)"]
    ORCH --> WB["Write-Back Service (app/writeback/service.py)"]
    WB --> CLIENT["TMSClient (28/min, priority lanes)"]
    CLIENT --> TMS
```

### Design Principles
- **Code decides, the model only reads:** A deterministic state machine drives every transition. Rules handle opt-out, abuse, discount refusals, dates, slots, and local address/pincode extraction. An optional LLM (`gemini` or OpenAI-compatible) is called *only* on masked, non-address `unclear` text.
- **Templates only:** All customer replies come from `app/conversation/templates.py` across `en`, `hi`, `hinglish`, and `ta`, making false refund/discount promises structurally impossible.
- **Single-process rate & lock discipline:** `KeyRateLimiter` budgets 28 req/min per API key with 3 priority lanes (`WRITE > CONVERSATION > POLL`), and `ShipmentLockRegistry` / `ConversationLockRegistry` serialize concurrent updates.

---

## 2. Lost-Response Recovery Sequence (WB-1 to WB-7)

When the TMS commits a write (`POST /v1/shipments/{awb}/reattempt`) and drops the HTTP response (timeout or `5xx`), `WriteBackService` verifies state via `GET /v1/shipments/{awb}` before retrying with the exact same `Idempotency-Key`:

```mermaid
sequenceDiagram
    participant Orch as Orchestrator / Caller
    participant WB as WriteBackService
    participant DB as SQLite / Postgres (actions, jobs, events)
    participant TMS as TMS Client / Sandbox

    Orch->>WB: execute_write(awb, ndr_id, reattempt, payload)
    WB->>WB: Validate date/slot & compute Idempotency-Key (WB-1)
    WB->>DB: INSERT Action(status=pending, key, encrypted payload) (WB-2)
    DB-->>WB: Committed
    WB->>DB: UPDATE status=sending, attempts=1 + append write_attempted
    WB->>TMS: POST /v1/shipments/{awb}/reattempt (Idempotency-Key)
    TMS--xWB: Timeout / 5xx (response dropped after commit)

    WB->>TMS: GET /v1/shipments/{awb} (PRIORITY_WRITE) (WB-6)
    alt Change visible
        TMS-->>WB: 200 REATTEMPT_SCHEDULED
        WB->>DB: UPDATE status=succeeded + append write_succeeded
        WB-->>Orch: Action(status=succeeded)
    else Change NOT visible
        TMS-->>WB: 200 NDR
        WB->>TMS: Retry POST with SAME Idempotency-Key & bytes (WB-3)
        alt Still unresolved after max_attempts
            WB->>DB: UPDATE status=unknown + INSERT Job(reconcile_action) (WB-7)
            WB-->>Orch: Action(status=unknown)
        end
    end
```

---

## 3. Conversation State Machine (§8.1)

```mermaid
stateDiagram-v2
    [*] --> AWAITING_REPLY: opening sent
    AWAITING_REPLY --> COLLECTING: partial/invalid slots
    AWAITING_REPLY --> AWAITING_CONFIRM: complete slots
    COLLECTING --> AWAITING_CONFIRM: complete slots
    AWAITING_CONFIRM --> WRITING: customer confirms
    AWAITING_CONFIRM --> COLLECTING: no / yes-but-change
    WRITING --> RESOLVED: TMS write succeeded
    WRITING --> PROCESSING: TMS write unknown
    AWAITING_REPLY --> OPTED_OUT: STOP
    COLLECTING --> OPTED_OUT: STOP
    AWAITING_CONFIRM --> OPTED_OUT: STOP
    AWAITING_REPLY --> CLOSED_ABUSE: abuse
    AWAITING_REPLY --> HUMAN: ops takeover
```

---

## 4. Component Map

| Layer | Module | Responsibility |
|---|---|---|
| **TMS Client** | `app/tms/client.py`, `rate_limiter.py` | 28/min sliding-window limiter, priority lanes, 429 `Retry-After`, 5xx backoff, pincode/shipment cache, poll circuit breaker |
| **Ingestion** | `app/tms/ingestion.py`, `app/api/webhooks.py` | Paginated `GET /v1/ndr` sync, `(tenant_id, ndr_id)` upsert, untrusted webhook AWB re-read |
| **Write-Back** | `app/writeback/service.py`, `validators.py`, `timeline.py` | `WB-1`–`WB-11`, IST date/slot & pincode boundary checks, append-only masked `events` timeline |
| **NLU & Language** | `app/nlu/rules.py`, `dates.py`, `address.py`, `llm.py` | Deterministic rules, Indic digit & date/slot parsing, local-only address extraction, masked LLM fallback |
| **Orchestrator** | `app/conversation/orchestrator.py`, `templates.py`, `language.py` | Per-conversation locking, §8.2 turn order, 4-language templates |
| **Scheduler & Voice** | `app/scheduler/worker.py`, `voice.py` | DB-backed `jobs` (1 reminder, quiet hours, handoff, reconciler), optional Twilio voice nudge (`VOICE_ENABLED`) |
| **API & UI** | `app/api/{chat,ops,eval,voice}.py`, `web/src/` | Customer chat (`/chat/:token`), demo picker (`/demo`), Ops Console (`/ops`), eval hooks (`/api/eval/*`) |
