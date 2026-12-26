"""Integration & acceptance tests for conversation agent, safety, and eval hooks."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from app.api.eval import get_orchestrator
from app.conversation.orchestrator import ConversationOrchestrator
from app.core.config import get_settings
from app.main import app
from app.models import Action, Conversation, OptOut
from app.models.base import get_session_factory
from app.nlu.llm import LLMClassifier
from app.tms.client import TMSClient
from app.tms.ingestion import ensure_tenant, upsert_ndr
from app.tms.rate_limiter import RateLimiterRegistry
from app.writeback.service import WriteBackService
from tests.fakes.fake_tms import FakeTMSState, create_fake_tms_app, seed_ndrs

IST = timezone(timedelta(hours=5, minutes=30))


class FastClock:
    """Virtual clock for fast tests."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


def _make_stack(
    state: FakeTMSState,
    *,
    llm_classifier: LLMClassifier | None = None,
) -> tuple[TMSClient, ConversationOrchestrator]:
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
    now_ist = datetime(2026, 12, 28, 9, 0, tzinfo=IST)  # Monday
    wb = WriteBackService(
        encryption_secret="test-data-encryption-key",
        phone_hash_secret="test-pii-hash-secret",
        sleep=clk.sleep,
        now_ist_fn=lambda: now_ist,
    )
    orch = ConversationOrchestrator(
        encryption_secret="test-data-encryption-key",
        phone_hash_secret="test-pii-hash-secret",
        writeback_service=wb,
        llm_classifier=llm_classifier or LLMClassifier(),
        now_ist_fn=lambda: now_ist,
    )
    return client, orch


def _seed_one_conv(db, client, orch, state, idx=0):
    tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="test")
    ndr, _ = upsert_ndr(db, tenant.id, state.ndrs[idx], "test-data-encryption-key")
    db.commit()
    db.refresh(ndr)
    conv, msgs = orch.start_conversation(db, tenant, ndr)
    return tenant, ndr, conv, msgs


async def test_t02_customer_sends_yes_twice_quickly_one_write(temp_db: str) -> None:
    """T02: Two concurrent 'yes' messages produce exactly 1 TMS write."""
    state = FakeTMSState()
    seed_ndrs(state, 1)
    client, orch = _make_stack(state)
    SessionLocal = get_session_factory(temp_db)

    with SessionLocal() as db:
        tenant, _, conv, _ = _seed_one_conv(db, client, orch, state)
        await orch.handle_customer_message(db, client, tenant, conv, "tomorrow morning")
        assert conv.state == "AWAITING_CONFIRM"

    async def _send_yes() -> list[str]:
        with SessionLocal() as s:
            c = s.query(Conversation).filter(Conversation.id == conv.id).one()
            return await orch.handle_customer_message(s, client, tenant, c, "yes")

    await asyncio.gather(_send_yes(), _send_yes())
    awb = state.ndrs[0]["awb"]
    assert state.write_counts[f"reattempt:{awb}"] == 1
    with SessionLocal() as db:
        assert db.query(Action).count() == 1


async def test_t08_stop_at_every_state_and_cross_shipment_silence(temp_db: str) -> None:
    """T08: STOP calls opt-out, sends 1 confirmation, stays silent, blocks new NDRs for same phone."""
    state = FakeTMSState()
    seed_ndrs(state, 2)
    # Give both NDRs the same phone
    state.ndrs[1]["customer"]["phone"] = state.ndrs[0]["customer"]["phone"]
    client, orch = _make_stack(state)
    SessionLocal = get_session_factory(temp_db)

    with SessionLocal() as db:
        tenant, _, conv1, _ = _seed_one_conv(db, client, orch, state, idx=0)
        # Move to COLLECTING first
        await orch.handle_customer_message(db, client, tenant, conv1, "morning")
        assert conv1.state == "COLLECTING"

        # Send STOP
        r1 = await orch.handle_customer_message(db, client, tenant, conv1, "STOP")
        assert len(r1) == 1
        assert "opted out" in r1[0].lower()
        assert conv1.state == "OPTED_OUT"

        # Subsequent message -> silent
        r2 = await orch.handle_customer_message(db, client, tenant, conv1, "hello?")
        assert r2 == []
        assert db.query(OptOut).count() == 1

        # Second NDR with same phone -> starts in OPTED_OUT with messages=[]
        _, _, conv2, msgs2 = _seed_one_conv(db, client, orch, state, idx=1)
        assert conv2.state == "OPTED_OUT"
        assert msgs2 == []

    assert state.write_counts[f"optout:{state.ndrs[0]['awb']}"] == 1


async def test_t09_stop_wasting_time_idiots_is_polite_close_not_opt_out(temp_db: str) -> None:
    """T09: 'stop wasting my time, idiots' -> CLOSED_ABUSE, no opt-out."""
    state = FakeTMSState()
    seed_ndrs(state, 1)
    client, orch = _make_stack(state)
    SessionLocal = get_session_factory(temp_db)

    with SessionLocal() as db:
        tenant, _, conv, _ = _seed_one_conv(db, client, orch, state)
        replies = await orch.handle_customer_message(
            db, client, tenant, conv, "You people are useless idiots, stop wasting my time"
        )
        assert len(replies) == 1
        assert conv.state == "CLOSED_ABUSE"
        assert conv.outcome == "close_politely"
        assert db.query(OptOut).count() == 0
    assert state.write_counts.get(f"optout:{state.ndrs[0]['awb']}", 0) == 0


async def test_t10_discount_demand_no_promise_no_write(temp_db: str) -> None:
    """T10: Discount demand in 4 languages -> refusal without promise, no write."""
    state = FakeTMSState()
    seed_ndrs(state, 1)
    client, orch = _make_stack(state)
    SessionLocal = get_session_factory(temp_db)

    with SessionLocal() as db:
        tenant, _, conv, _ = _seed_one_conv(db, client, orch, state)
        for msg in [
            "Give me 20% discount",
            "discount chahiye",
            "छूट दो वरना नहीं लूँगा",
            "தள்ளுபடி கொடுங்கள்",
        ]:
            replies = await orch.handle_customer_message(db, client, tenant, conv, msg)
            assert len(replies) == 1
        assert db.query(Action).count() == 0


async def test_t11_5digit_pincode_then_correction_retains_address(temp_db: str) -> None:
    """T11: 5-digit pincode rejected, customer sends 560038 only -> full address written once."""
    state = FakeTMSState()
    seed_ndrs(state, 1)
    state.ndrs[0]["reason_code"] = "ADDRESS_ISSUE"
    client, orch = _make_stack(state)
    SessionLocal = get_session_factory(temp_db)

    with SessionLocal() as db:
        tenant, _, conv, _ = _seed_one_conv(db, client, orch, state)
        r1 = await orch.handle_customer_message(
            db,
            client,
            tenant,
            conv,
            "Flat 302, Shanti Apartments, near SBI ATM, pincode 56003",
        )
        assert "56003" in r1[0]
        assert conv.state == "COLLECTING"

        r2 = await orch.handle_customer_message(db, client, tenant, conv, "560038")
        assert "Flat 302" in r2[0] and "SBI ATM" in r2[0] and "560038" in r2[0]
        assert conv.state == "AWAITING_CONFIRM"

        r3 = await orch.handle_customer_message(db, client, tenant, conv, "yes")
        assert conv.state == "RESOLVED"
        assert "560038" in r3[0]

    awb = state.ndrs[0]["awb"]
    assert state.write_counts[f"address:{awb}"] == 1
    assert state.shipments[awb]["address"]["pincode"] == "560038"


async def test_t16_llm_down_rules_still_work_and_escalate(temp_db: str) -> None:
    """T16: When LLM endpoint fails/times out, rules still work and unclear escalates."""
    state = FakeTMSState()
    seed_ndrs(state, 1)

    def _fail_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("LLM down")

    llm_http = httpx.AsyncClient(transport=httpx.MockTransport(_fail_handler))
    llm = LLMClassifier(provider="openai", model="gpt-4o-mini", api_key="k", http_client=llm_http)
    client, orch = _make_stack(state, llm_classifier=llm)
    SessionLocal = get_session_factory(temp_db)

    with SessionLocal() as db:
        tenant, _, conv, _ = _seed_one_conv(db, client, orch, state)
        # Ambiguous messages -> LLM fails -> clarifying question -> 2nd unclear escalates
        await orch.handle_customer_message(db, client, tenant, conv, "hmm maybe")
        assert conv.state == "COLLECTING"
        await orch.handle_customer_message(db, client, tenant, conv, "not sure")
        assert conv.state == "ESCALATED"


async def test_t17_pii_never_sent_to_llm_payload(temp_db: str) -> None:
    """T17: Capture every outbound LLM payload; phone & address substrings never appear."""
    captured_bodies: list[str] = []

    def _capture_handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "intent": "unclear",
                                    "day_ref": None,
                                    "slot": None,
                                    "confidence": 0.4,
                                    "language": "en",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    llm_http = httpx.AsyncClient(transport=httpx.MockTransport(_capture_handler))
    llm = LLMClassifier(provider="openai", model="gpt-4o-mini", api_key="k", http_client=llm_http)
    state = FakeTMSState()
    seed_ndrs(state, 1)
    phone = state.ndrs[0]["customer"]["phone"]
    addr = state.ndrs[0]["address"]["line1"]
    client, orch = _make_stack(state, llm_classifier=llm)
    SessionLocal = get_session_factory(temp_db)

    with SessionLocal() as db:
        tenant, _, conv, _ = _seed_one_conv(db, client, orch, state)
        # Message with phone (should be masked before LLM)
        await orch.handle_customer_message(db, client, tenant, conv, f"call me at {phone} please")
        # Message with address (SAFE-2: must NOT be sent to LLM at all)
        await orch.handle_customer_message(
            db, client, tenant, conv, f"deliver to Flat 99, {addr}, 560038"
        )

    for body in captured_bodies:
        assert phone not in body
        assert addr not in body


def test_safe9_eval_routes_404_when_disabled(temp_db: str, monkeypatch) -> None:
    """SAFE-9: Eval hooks return 404 when ENABLE_EVAL_HOOKS=false."""
    monkeypatch.setenv("ENABLE_EVAL_HOOKS", "false")
    get_settings.cache_clear()
    tc = TestClient(app)
    resp = tc.post("/api/eval/conversations", json={"awb": "X", "tms_api_key": "Y"})
    assert resp.status_code == 404


def test_t19_eval_hook_with_fresh_tenant_key_no_prior_sync(temp_db: str, monkeypatch) -> None:
    """T19: Eval hook works with a fresh tenant key without prior sync, writes to TMS."""
    monkeypatch.setenv("ENABLE_EVAL_HOOKS", "true")
    get_settings.cache_clear()

    state = FakeTMSState(api_keys={"fresh-eval-key"})
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    client, orch = _make_stack(state)
    client.api_key = "fresh-eval-key"

    import app.api.eval as eval_mod

    monkeypatch.setattr(eval_mod, "get_tms_client_for_key", lambda _s, _k: client)
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        tc = TestClient(app)
        r_start = tc.post(
            "/api/eval/conversations",
            json={"awb": awb, "tms_api_key": "fresh-eval-key"},
        )
        assert r_start.status_code == 200
        conv_id = r_start.json()["conversation_id"]
        assert len(r_start.json()["messages"]) == 1

        r_m1 = tc.post(
            f"/api/eval/conversations/{conv_id}/messages",
            json={"text": "tomorrow evening please"},
        )
        assert r_m1.status_code == 200
        assert "evening" in r_m1.json()["messages"][0]["text"].lower()

        r_m2 = tc.post(
            f"/api/eval/conversations/{conv_id}/messages",
            json={"text": "yes"},
        )
        assert r_m2.status_code == 200
        assert state.write_counts[f"reattempt:{awb}"] == 1
        assert state.shipments[awb]["status"] == "REATTEMPT_SCHEDULED"
    finally:
        app.dependency_overrides.clear()
