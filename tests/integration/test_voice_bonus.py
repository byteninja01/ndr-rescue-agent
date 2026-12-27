"""Tests for §23 voice bonus behind VOICE_ENABLED."""

from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from app.conversation.orchestrator import ConversationOrchestrator
from app.core.config import Settings, get_settings
from app.main import app
from app.models import NDR, Action, Event, OptOut
from app.models.base import get_session_factory
from app.nlu.llm import LLMClassifier
from app.scheduler.voice import place_voice_nudge
from app.tms.ingestion import ensure_tenant, upsert_ndr
from app.writeback.service import WriteBackService
from tests.fakes.fake_tms import FakeTMSState, seed_ndrs

IST = timezone(timedelta(hours=5, minutes=30))


def _voice_settings(*, enabled: bool = True) -> Settings:
    return Settings(
        PII_HASH_SECRET="test-pii-hash-secret",
        DATA_ENCRYPTION_KEY="test-data-encryption-key",
        CONSOLE_USER="test-admin",
        CONSOLE_PASSWORD="test-password",
        VOICE_ENABLED=enabled,
        TWILIO_ACCOUNT_SID="AC_TEST",
        TWILIO_AUTH_TOKEN="auth_test",
        TWILIO_FROM_NUMBER="+15005550006",
        PUBLIC_BASE_URL="https://example.com",
    )


def _seed_conv(db):
    state = FakeTMSState()
    seed_ndrs(state, 1)
    tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="voice")
    ndr, _ = upsert_ndr(db, tenant.id, state.ndrs[0], "test-data-encryption-key")
    db.commit()
    db.refresh(ndr)
    wb = WriteBackService(
        encryption_secret="test-data-encryption-key",
        phone_hash_secret="test-pii-hash-secret",
    )
    orch = ConversationOrchestrator(
        encryption_secret="test-data-encryption-key",
        phone_hash_secret="test-pii-hash-secret",
        writeback_service=wb,
        llm_classifier=LLMClassifier(),
    )
    conv, _ = orch.start_conversation(db, tenant, ndr)
    return tenant, ndr, conv


async def test_voice_disabled_does_nothing(temp_db: str) -> None:
    """When VOICE_ENABLED=false, no call is placed."""
    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        _, ndr, conv = _seed_conv(db)
        ok = await place_voice_nudge(
            db, _voice_settings(enabled=False), conv, ndr, now_ist=datetime(2026, 12, 28, 12, 0, tzinfo=IST)
        )
        assert ok is False


async def test_voice_respects_quiet_hours_and_opt_out(temp_db: str) -> None:
    """Quiet hours (22:00 IST) and OptOut registry block voice calls."""
    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant, ndr, conv = _seed_conv(db)
        # Quiet hours -> blocked
        ok_quiet = await place_voice_nudge(
            db, _voice_settings(enabled=True), conv, ndr, now_ist=datetime(2026, 12, 28, 22, 0, tzinfo=IST)
        )
        assert ok_quiet is False

        # Opted out -> blocked
        conv.state = "OPTED_OUT"
        db.commit()
        ok_opt = await place_voice_nudge(
            db, _voice_settings(enabled=True), conv, ndr, now_ist=datetime(2026, 12, 28, 12, 0, tzinfo=IST)
        )
        assert ok_opt is False
        assert db.query(OptOut).count() == 0  # state check alone blocked it


async def test_voice_places_call_and_callback_escalates_with_no_write(temp_db: str, monkeypatch) -> None:
    """Valid voice call hits Twilio API and keypress '1' escalates without TMS write."""
    captured: list[httpx.Request] = []

    def _twilio_handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(201, json={"sid": "CA123456"})

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(_twilio_handler))
    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        _, ndr, conv = _seed_conv(db)
        conv_id = conv.id
        awb = conv.awb
        ok = await place_voice_nudge(
            db,
            _voice_settings(enabled=True),
            conv,
            ndr,
            http_client=http_client,
            now_ist=datetime(2026, 12, 28, 12, 0, tzinfo=IST),
        )
        assert ok is True
        assert len(captured) == 1
        assert "Dellivery" in captured[0].content.decode("utf-8")
        assert db.query(Event).filter(Event.awb == awb, Event.type == "voice_call_placed").count() == 1

    monkeypatch.setenv("VOICE_ENABLED", "true")
    get_settings.cache_clear()
    tc = TestClient(app)
    r_cb = tc.post(f"/api/voice/callback/{conv_id}", data={"Digits": "1"})
    assert r_cb.status_code == 200
    assert "<Say>" in r_cb.text

    with SessionLocal() as db:
        c = db.query(NDR).count()
        assert c == 1
        assert db.query(Action).count() == 0  # §23: No writes from voice input
        assert db.query(Event).filter(Event.type == "voice_callback_requested").count() == 1
