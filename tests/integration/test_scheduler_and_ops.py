"""Integration tests for scheduler (T14), ops console (T15), job recovery, auth, XSS, and brand configs."""

import asyncio
from datetime import UTC, datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from app.api.eval import get_orchestrator
from app.conversation.orchestrator import ConversationOrchestrator
from app.core.brands import get_brand_config, load_all_brand_configs
from app.main import app
from app.models import Conversation, Job, Message
from app.models.base import get_session_factory
from app.nlu.llm import LLMClassifier
from app.scheduler.worker import process_due_jobs, run_outbound_batch, schedule_reminder_job
from app.tms.client import TMSClient
from app.tms.ingestion import ensure_tenant, upsert_ndr
from app.tms.rate_limiter import RateLimiterRegistry
from app.writeback.service import WriteBackService
from tests.fakes.fake_tms import FakeTMSState, create_fake_tms_app, seed_ndrs

IST = timezone(timedelta(hours=5, minutes=30))


class FastClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


def _make_stack(state: FakeTMSState) -> tuple[TMSClient, ConversationOrchestrator]:
    clk = FastClock()
    fake_app, _ = create_fake_tms_app(state=state, clock=clk)
    transport = httpx.ASGITransport(app=fake_app)
    http_client = httpx.AsyncClient(base_url="http://fake-tms", transport=transport)
    reg = RateLimiterRegistry(max_per_window=28, window_sec=60.0, clock=clk, sleep=clk.sleep)
    client = TMSClient(
        base_url="http://fake-tms",
        api_key="test-tms-key",
        rate_limiter_registry=reg,
        http_client=http_client,
        clock=clk,
        sleep=clk.sleep,
        jitter_fn=lambda _a, _b: 0.0,
    )
    wb = WriteBackService(
        encryption_secret="test-data-encryption-key",
        phone_hash_secret="test-pii-hash-secret",
        sleep=clk.sleep,
    )
    orch = ConversationOrchestrator(
        encryption_secret="test-data-encryption-key",
        phone_hash_secret="test-pii-hash-secret",
        writeback_service=wb,
        llm_classifier=LLMClassifier(),
    )
    return client, orch


def test_brand_configs_all_10_plus_default() -> None:
    """§14: All 10 brands + default.yaml load and validate cleanly."""
    load_all_brand_configs.cache_clear()
    configs = load_all_brand_configs()
    assert "default" in configs
    assert len(configs) >= 11
    assert get_brand_config("The Souled Store").display_name == "The Souled Store"
    assert get_brand_config("Unknown Brand").display_name == "Dellivery Partner"


async def test_t14_silence_one_reminder_then_handoff_and_restart_recovery(temp_db: str) -> None:
    """T14 + restart recovery: silence -> 1 reminder -> handoff, jobs survive DB reconnect."""
    state = FakeTMSState()
    seed_ndrs(state, 2)
    client, orch = _make_stack(state)
    SessionLocal = get_session_factory(temp_db)

    day_ist = datetime(2026, 12, 28, 12, 0, tzinfo=IST)  # 12:00 IST (non-quiet)
    day_utc = day_ist.astimezone(UTC)

    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t14")
        for item in state.ndrs:
            upsert_ndr(db, tenant.id, item, "test-data-encryption-key")
        db.commit()

        # Outbound gated when False
        assert (
            run_outbound_batch(
                db, tenant, orch, outbound_enabled=False, batch_cap=1, now_utc=day_utc, now_ist=day_ist
            )
            == 0
        )
        # Batch cap = 1
        assert (
            run_outbound_batch(
                db, tenant, orch, outbound_enabled=True, batch_cap=1, now_utc=day_utc, now_ist=day_ist
            )
            == 1
        )
        conv = db.query(Conversation).one()
        conv_id = conv.id

    # Simulate process restart with a fresh SessionLocal
    SessionLocal2 = get_session_factory(temp_db)
    with SessionLocal2() as db2:
        # Advance 31 minutes -> 1 reminder sent
        c1 = await process_due_jobs(
            db2, client, orch, now_utc=day_utc + timedelta(minutes=31), now_ist=day_ist + timedelta(minutes=31)
        )
        assert c1["reminders"] == 1
        conv = db2.query(Conversation).filter(Conversation.id == conv_id).one()
        assert conv.reminder_sent_at is not None

        # Duplicate reminder job must NOT send a second reminder
        schedule_reminder_job(db2, conv_id, delay_min=1, now_utc=day_utc)
        db2.commit()
        c_dup = await process_due_jobs(
            db2, client, orch, now_utc=day_utc + timedelta(minutes=32), now_ist=day_ist + timedelta(minutes=32)
        )
        assert c_dup["reminders"] == 0

        # Advance +61 minutes -> handoff
        c2 = await process_due_jobs(
            db2, client, orch, now_utc=day_utc + timedelta(minutes=92), now_ist=day_ist + timedelta(minutes=92)
        )
        assert c2["handoffs"] == 1
        db2.refresh(conv)
        assert conv.state == "CLOSED_NO_RESPONSE"
        assert conv.outcome == "no_reply"
        assert db2.query(Job).filter(Job.status == "pending").count() == 0


async def test_t15_ops_takeover_agent_silent_auth_and_xss(temp_db: str, monkeypatch) -> None:
    """T15 + console auth + XSS escaping + opted-out ops block."""
    state = FakeTMSState()
    seed_ndrs(state, 1)
    client, orch = _make_stack(state)
    SessionLocal = get_session_factory(temp_db)

    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t15")
        ndr, _ = upsert_ndr(db, tenant.id, state.ndrs[0], "test-data-encryption-key")
        db.commit()
        db.refresh(ndr)
        conv, _ = orch.start_conversation(db, tenant, ndr)
        conv_id = conv.id
        chat_token = conv.chat_token

    app.dependency_overrides[get_orchestrator] = lambda: orch
    import app.api.eval as eval_mod

    monkeypatch.setattr(eval_mod, "get_tms_client_for_key", lambda _s, _k: client)
    try:
        tc = TestClient(app)

        # Unauthenticated ops request -> 401
        assert tc.get("/api/ops/conversations").status_code == 401

        # Bad login -> 401
        assert (
            tc.post("/api/ops/login", json={"username": "test-admin", "password": "wrong"}).status_code
            == 401
        )
        # Valid login -> 200 + cookie
        r_login = tc.post(
            "/api/ops/login", json={"username": "test-admin", "password": "test-password"}
        )
        assert r_login.status_code == 200

        # Takeover -> state becomes HUMAN
        r_to = tc.post(f"/api/ops/conversations/{conv_id}/takeover")
        assert r_to.status_code == 200
        assert r_to.json()["state"] == "HUMAN"

        # Customer sends XSS payload -> agent stays silent (replies=[])
        xss = '<script>alert("xss")</script>'
        r_chat = tc.post(f"/api/chat/{chat_token}/messages", json={"text": xss})
        assert r_chat.status_code == 200
        assert r_chat.json()["replies"] == []

        # Ops detail returns JSON data cleanly (no HTML injection)
        r_det = tc.get(f"/api/ops/conversations/{conv_id}")
        assert r_det.status_code == 200
        assert r_det.headers["content-type"].startswith("application/json")
        assert any(m["text"] == xss for m in r_det.json()["messages"])

        # Metrics endpoint works
        r_met = tc.get("/api/ops/metrics")
        assert r_met.status_code == 200
        assert r_met.json()["rescued_is_proxy"] is True

        # Opt-out blocks ops message
        with SessionLocal() as db:
            c = db.query(Conversation).filter(Conversation.id == conv_id).one()
            c.state = "OPTED_OUT"
            db.commit()
        r_blocked = tc.post(
            f"/api/ops/conversations/{conv_id}/messages", json={"text": "hello"}
        )
        assert r_blocked.status_code == 403
        assert db.query(Message).filter(Message.conversation_id == conv_id).count() >= 2
    finally:
        app.dependency_overrides.clear()
