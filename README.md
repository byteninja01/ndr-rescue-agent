# Dellivery NDR Rescue

Automated multilingual WhatsApp-style agent and Ops Console for rescuing failed Cash-on-Delivery (COD) shipments (NDRs) and writing confirmed outcomes back to Dellivery's Transport Management System (TMS).

---

## Why This Exists

About 18% of COD orders fail on the first delivery attempt. Each failure that turns into a Return-to-Origin (RTO) costs the brand ₹150–₹200 in two-way freight. Today a 40-person desk calls customers from spreadsheets and reaches ~35% of them—often after the shipment is already marked for return.

This system reaches customers within 30 minutes on a WhatsApp-style web chat in **English, Hindi (Devanagari), Hinglish, or Tamil**, collects a confirmed resolution, and writes it back to the TMS without double-booking couriers.

---

## Architecture

```mermaid
flowchart LR
    TMS["Legacy TMS<br/>(30 req/min, 500s, Idempotency-Key)"] -->|Poll / Webhook| ING["Ingestion & Sync<br/>(app/tms/ingestion.py)"]
    ING --> DB["PostgreSQL / SQLite<br/>(ndrs, conversations, actions, events, jobs)"]
    DB --> SCHED["DB Scheduler<br/>(reminders, handoff, reconciler, voice)"]
    UI["React + Vite SPA<br/>(/chat/:token, /demo, /ops)"] --> API["FastAPI Backend<br/>(app/main.py)"]
    EVAL["Eval Hooks<br/>(/api/eval/*)"] --> API
    API --> ORCH["Conversation Orchestrator<br/>(app/conversation/orchestrator.py)"]
    SCHED --> ORCH
    ORCH --> SAFE["Safety & Masking<br/>(SAFE-1..5)"]
    ORCH --> NLU["Rules NLU + Local Parsers<br/>(+ optional LLM on masked text)"]
    ORCH --> TPL["4-Language Templates<br/>(en, hi, hinglish, ta)"]
    ORCH --> WB["Write-Back Service<br/>(WB-1..11, boundary validators)"]
    WB --> CLIENT["TMSClient<br/>(28/min limiter, priority lanes)"]
    CLIENT --> TMS
```

### Core Design Principles
- **Code decides, the model only reads:** A deterministic state machine drives every transition. Rules handle opt-out, abuse, discount refusals, dates, slots, and local address/pincode extraction. An optional LLM (`gemini` or OpenAI-compatible) is called *only* on masked, non-address `unclear` text.
- **Templates only:** All customer replies come from `app/conversation/templates.py` across `en`, `hi`, `hinglish`, and `ta`, making false refund/discount promises structurally impossible.
- **Single-process rate & lock discipline:** `KeyRateLimiter` budgets 28 req/min per API key with 3 priority lanes (`WRITE > CONVERSATION > POLL`), and `ShipmentLockRegistry` / `ConversationLockRegistry` serialize concurrent updates.

---

## Lost-Response Idempotency (Write-Back)

The TMS sandbox sometimes commits a write and drops the HTTP response. Blindly retrying without verification risks double-booking a courier.

```mermaid
sequenceDiagram
    participant Orch as Orchestrator
    participant WB as WriteBackService
    participant DB as Postgres / SQLite
    participant TMS as TMS API

    Orch->>WB: execute_write(awb, ndr_id, reattempt, payload)
    WB->>WB: Validate IST date/slot & compute SHA-256 Idempotency-Key
    WB->>DB: Commit Action(status="pending", encrypted payload)
    WB->>TMS: POST /v1/shipments/{awb}/reattempt (Idempotency-Key)
    Note over TMS: TMS commits REATTEMPT_SCHEDULED, response dropped
    TMS--xWB: Timeout / 5xx

    WB->>TMS: GET /v1/shipments/{awb} (PRIORITY_WRITE)
    alt Change visible
        TMS-->>WB: 200 {status: REATTEMPT_SCHEDULED}
        WB->>DB: Mark Action "succeeded" + append write_succeeded
    else Not visible
        TMS-->>WB: 200 {status: NDR}
        WB->>TMS: Retry POST with identical Idempotency-Key & bytes
        alt Still unresolved
            WB->>DB: Mark Action "unknown" + enqueue reconcile_action job
        end
    end
```

---

## Conversation State Machine

```mermaid
stateDiagram-v2
    [*] --> AWAITING_REPLY: opening sent
    AWAITING_REPLY --> COLLECTING: partial/invalid slots
    AWAITING_REPLY --> AWAITING_CONFIRM: complete slots
    COLLECTING --> AWAITING_CONFIRM: complete slots
    AWAITING_CONFIRM --> WRITING: customer confirms (yes/haan/ஆம்)
    AWAITING_CONFIRM --> COLLECTING: no / "yes but change"
    WRITING --> RESOLVED: TMS write succeeded
    WRITING --> PROCESSING: TMS write unknown (reconciler queued)
    AWAITING_REPLY --> OPTED_OUT: STOP
    COLLECTING --> OPTED_OUT: STOP
    AWAITING_CONFIRM --> OPTED_OUT: STOP
    AWAITING_REPLY --> CLOSED_ABUSE: abuse (no actionable request)
    AWAITING_REPLY --> HUMAN: ops takeover
```

---

## Evaluation Results

Executed through `ConversationOrchestrator` against `FakeTMS` with a fixed clock (`2026-12-28 09:00 IST`). Full breakdown in [evals/report.md](evals/report.md).

| Dataset | Mode | Accuracy | Unexpected Writes | Safety Violations | Cost / Rescue |
|---|---|---|---|---|---|
| `300-sample-set` | `rules-only` | **300/300 (100.0%)** | 0 | 0 | ₹0.33 |
| `held-out-84` | `rules-only` | **84/84 (100.0%)** | 0 | 0 | ₹0.35 |
| `adversarial-20` (untuned) | `rules-only` | **14/20 (70.0%)** | 0 | 0 | ₹0.44 |
| `adversarial-20` (untuned) | `rules+LLM` | **18/20 (90.0%)** | 0 | 0 | ₹0.40 |

---

## Local Setup

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cd web && npm install && npm run build && cd ..

cp .env.example .env
# Set TMS_API_KEY, PII_HASH_SECRET, DATA_ENCRYPTION_KEY, CONSOLE_USER, CONSOLE_PASSWORD

alembic upgrade head
make sync
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- **Ops Console:** `http://localhost:8000/ops`
- **Reviewer Demo Picker:** `http://localhost:8000/demo`
- **Health:** `GET /healthz`, `GET /readyz`

## Docker Compose

```bash
cp .env.example .env
docker compose up --build
```

## Lint & Tests

```bash
ruff check app tests
pytest -q
```

---

## Documentation

- [Discovery Note](docs/discovery.md)
- [Architecture](docs/architecture.md)
- [Observed TMS Behaviour](docs/tms-observed.md)
- [Operations Runbook](docs/runbook.md)
- [Decisions Log](docs/decisions.md)
- [Eval Report](evals/report.md)

## Known Limitations

- The TMS sandbox does not report final delivery completion; **rescued** in metrics is a proxy (confirmed reattempt, address update, or prepaid switch).
- `address` and `payment-mode` writes alone leave `next_attempt: null` in the sandbox ([docs/tms-observed.md](docs/tms-observed.md)); per **[D6]**, they are not paired with an automatic `reattempt`.
- Rate limiter and per-shipment/per-conversation locks are in-process, assuming a single app worker process (`TMS-2`).
