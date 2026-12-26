"""Integration tests (T06, T18) for paginated NDR ingestion and webhook dedupe."""

import asyncio

import httpx
from fastapi.testclient import TestClient

from app.api.webhooks import get_tms_client
from app.core.config import get_settings
from app.main import app
from app.models import NDR
from app.models.base import get_session_factory
from app.tms.client import TMSClient
from app.tms.ingestion import ensure_tenant, sync_open_ndrs
from app.tms.rate_limiter import RateLimiterRegistry
from tests.fakes.fake_tms import FakeTMSState, create_fake_tms_app, seed_ndrs


class FastClock:
    """Virtual clock for fast 40-page sync tests."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


def _client_for_state(state: FakeTMSState, clk: FastClock, max_attempts: int = 5) -> TMSClient:
    fake_app, _ = create_fake_tms_app(state=state, clock=clk)
    transport = httpx.ASGITransport(app=fake_app)
    http_client = httpx.AsyncClient(base_url="http://fake-tms", transport=transport)
    reg = RateLimiterRegistry(max_per_window=28, window_sec=60.0, clock=clk, sleep=clk.sleep)
    return TMSClient(
        base_url="http://fake-tms",
        api_key="test-tms-key",
        rate_limiter_registry=reg,
        http_client=http_client,
        clock=clk,
        sleep=clk.sleep,
        jitter_fn=lambda _a, _b: 0.0,
        max_attempts=max_attempts,
        deadline_sec=120.0,
    )


async def test_t06_40_pages_with_transient_failure_ingests_all_2000(temp_db: str) -> None:
    """T06: 40 pages (2,000 events) with transient 500s -> all 2,000 ingested, no duplicates."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 2000)
    state.faults.fail_500_count = 2  # fails twice, then succeeds
    client = _client_for_state(state, clk)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t06")
        result = await sync_open_ndrs(db, client, tenant, "test-data-encryption-key", clock=clk)

        assert result.complete is True
        assert result.partial is False
        assert result.pages_fetched == 40
        assert result.pages_failed == 0
        assert result.ndrs_created == 2000
        assert result.ndrs_upserted == 2000
        assert result.retries == 2
        assert db.query(NDR).count() == 2000


async def test_sync_honest_about_partial_failure(temp_db: str) -> None:
    """TMS-7: Permanent page failure marks sync incomplete (partial=True)."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 120)  # 3 pages
    client = _client_for_state(state, clk, max_attempts=2)

    # Inject failure after first page succeeds by wrapping get_ndr_page
    orig_get = client.get_ndr_page

    async def _fail_on_page_2(*, status: str = "open", page: int = 1, per_page: int = 50):
        if page == 2:
            state.faults.fail_500_count = 10
        return await orig_get(status=status, page=page, per_page=per_page)

    client.get_ndr_page = _fail_on_page_2  # type: ignore[method-assign]

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="partial")
        result = await sync_open_ndrs(db, client, tenant, "test-data-encryption-key", clock=clk)

        assert result.complete is False
        assert result.partial is True
        assert result.pages_fetched == 1
        assert result.pages_failed == 1
        assert db.query(NDR).count() == 50


async def test_t18_poll_plus_webhook_same_ndr_creates_one_record(temp_db: str) -> None:
    """T18: Poll + webhook for the same NDR creates exactly one NDR record."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 5)
    target_awb = state.ndrs[0]["awb"]
    client = _client_for_state(state, clk)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t18")
        await sync_open_ndrs(db, client, tenant, "test-data-encryption-key", clock=clk)
        assert db.query(NDR).count() == 5

    # Now send webhook for the same AWB
    app.dependency_overrides[get_tms_client] = lambda: client
    try:
        get_settings.cache_clear()
        tc = TestClient(app)
        resp = tc.post("/api/webhooks/tms/any-secret", json={"awb": target_awb})
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["created"] is False
    finally:
        app.dependency_overrides.clear()

    with SessionLocal() as db:
        assert db.query(NDR).count() == 5
