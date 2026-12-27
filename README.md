# Dellivery NDR Rescue

Multilingual WhatsApp-style AI agent and Ops Console for rescuing failed Cash-on-Delivery (COD) shipments (NDRs) and writing confirmed outcomes back to Dellivery's TMS.

## Quickstart (Local)

1. Create a Python 3.11+ virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Build the frontend:
   ```bash
   cd web && npm install && npm run build && cd ..
   ```
3. Copy `.env.example` to `.env` and configure:
   - `TMS_BASE_URL` (default `https://d2fx6o52qv8n2b.cloudfront.net`)
   - `TMS_API_KEY` (create via `POST /v1/sandbox/tenants`)
   - `PII_HASH_SECRET`, `DATA_ENCRYPTION_KEY`, `CONSOLE_USER`, `CONSOLE_PASSWORD`
   - `ENABLE_EVAL_HOOKS=true` (when running automated evals)
   - `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` (optional; empty = rules-only mode)
4. Run migrations & ingest sandbox NDRs:
   ```bash
   alembic upgrade head
   make sync
   ```
5. Start the server:
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
   - Ops Console: `http://localhost:8000/ops`
   - Reviewer Demo Picker: `http://localhost:8000/demo`
   - Health: `GET /healthz`, `GET /readyz`

## Docker Compose (Fresh Clone)

```bash
cp .env.example .env
# Fill in TMS_API_KEY, PII_HASH_SECRET, DATA_ENCRYPTION_KEY, CONSOLE_USER, CONSOLE_PASSWORD
docker compose up --build
```

## Eval Hooks (SRD §11)

When `ENABLE_EVAL_HOOKS=true`:
- `POST /api/eval/conversations` with `{"awb", "tms_api_key"}`
- `POST /api/eval/conversations/{id}/messages` with `{"text"}`

Run the offline eval harness (`300-sample-set`, `held-out-84`, `adversarial-20`):
```bash
PYTHONPATH=. python evals/generate_report.py
```

## Lint & Tests

```bash
ruff check app tests
pytest -q
```

## Documentation

- [Discovery Note](docs/discovery.md)
- [Architecture](docs/architecture.md)
- [Observed TMS Behaviour](docs/tms-observed.md)
- [Operations Runbook](docs/runbook.md)
- [Decisions Log](docs/decisions.md)
- [Eval Report](evals/report.md)

## Known Limitations

- The TMS sandbox does not report final delivery completion; **"rescued"** in metrics is a proxy (confirmed reattempt, address update, or prepaid switch).
- As observed in [docs/tms-observed.md](docs/tms-observed.md), `address` and `payment-mode` writes alone do not schedule `next_attempt` in the sandbox; per **[D6]**, they are not paired with an automatic `reattempt`.
- Rate limiter and per-shipment/per-conversation locks are in-process, assuming a single app worker process (`TMS-2`).
