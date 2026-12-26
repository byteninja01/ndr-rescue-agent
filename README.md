# Dellivery NDR Rescue

Multilingual WhatsApp-style AI agent and Ops Console for rescuing failed Cash-on-Delivery (COD) shipments (NDRs) and writing confirmed outcomes back to Dellivery's TMS.

## Quickstart (Local)

1. Create a virtual environment and install pinned dependencies:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in `TMS_API_KEY`, `PII_HASH_SECRET`, `DATA_ENCRYPTION_KEY`, `CONSOLE_USER`, and `CONSOLE_PASSWORD`.
3. Run database migrations:
   ```bash
   alembic upgrade head
   ```
4. Start the server:
   ```bash
   uvicorn app.main:app --reload
   ```
5. Check health:
   - `GET /healthz`
   - `GET /readyz`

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

## Documentation

- [Discovery Note](docs/discovery.md)
- [Observed TMS Behaviour](docs/tms-observed.md)
