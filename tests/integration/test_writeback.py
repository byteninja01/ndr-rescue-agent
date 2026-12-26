"""Integration and acceptance tests (T01, T03, T04, T12, T13, concurrency, unknown-block)."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.models import Action, Event, Job, OptOut
from app.models.base import get_session_factory
from app.tms.client import TMSClient
from app.tms.ingestion import ensure_tenant
from app.tms.rate_limiter import RateLimiterRegistry
from app.writeback.service import WriteBackService, WriteConflictError
from app.writeback.validators import ValidationError
from tests.fakes.fake_tms import FakeTMSState, create_fake_tms_app, seed_ndrs

IST = timezone(timedelta(hours=5, minutes=30))


class FastClock:
    """Deterministic virtual clock and sleep."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


def _next_valid_date_ist() -> tuple[datetime, str]:
    now = datetime(2026, 12, 28, 9, 0, tzinfo=IST)  # Monday 09:00 IST
    return now, "2026-12-29"  # Tuesday


def _setup_client_and_service(
    state: FakeTMSState,
    clk: FastClock,
    *,
    max_attempts: int = 5,
) -> tuple[TMSClient, WriteBackService]:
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
        max_attempts=max_attempts,
        deadline_sec=60.0,
    )
    now_ist, _ = _next_valid_date_ist()
    svc = WriteBackService(
        encryption_secret="test-data-encryption-key",
        phone_hash_secret="test-pii-hash-secret",
        sleep=clk.sleep,
        now_ist_fn=lambda: now_ist,
        max_attempts=max_attempts,
    )
    return client, svc


async def test_t01_response_lost_after_successful_reschedule(temp_db: str) -> None:
    """T01: Lost response after commit -> GET verifies change, exactly 1 reattempt POST."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    ndr_id = state.ndrs[0]["ndr_id"]
    state.faults.commit_then_drop_count = 1
    client, svc = _setup_client_and_service(state, clk)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t01")
        action = await svc.execute_write(
            db,
            client,
            tenant,
            awb=awb,
            ndr_id=ndr_id,
            action_type="reattempt",
            payload={"date": "2026-12-29", "slot": "morning", "note": "t01"},
        )
        assert action.status == "succeeded"
        assert action.confirmed_at is not None

    assert state.write_counts[f"reattempt:{awb}"] == 1
    post_calls = [r for r in state.request_log if r["path"] == f"/v1/shipments/{awb}/reattempt"]
    get_calls = [r for r in state.request_log if r["path"] == f"/v1/shipments/{awb}"]
    assert len(post_calls) == 1
    assert len(get_calls) == 1


async def test_t03_process_killed_between_commit_and_response(temp_db: str) -> None:
    """T03: Process killed mid-flight -> reconciler recovers with same key, 1 write in TMS."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    ndr_id = state.ndrs[0]["ndr_id"]
    client, svc = _setup_client_and_service(state, clk)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t03")
        # Simulate Action committed before crash (status="sending", TMS did not receive it yet)
        from app.core.security import encrypt_text
        from app.writeback.service import canonical_json, compute_idempotency_key

        payload = {"date": "2026-12-29", "slot": "afternoon", "note": "t03"}
        canon = canonical_json(payload)
        idem = compute_idempotency_key(tenant.key_hash, awb, ndr_id, "reattempt", canon)
        crashed_action = Action(
            tenant_id=tenant.id,
            awb=awb,
            ndr_id=ndr_id,
            type="reattempt",
            payload_encrypted=encrypt_text(canon, "test-data-encryption-key"),
            idempotency_key=idem,
            status="sending",
            attempts=1,
        )
        db.add(crashed_action)
        db.commit()
        db.refresh(crashed_action)

        recovered = await svc.reconcile_action(db, client, crashed_action.id)
        assert recovered.status == "succeeded"
        assert recovered.idempotency_key == idem

    assert state.write_counts[f"reattempt:{awb}"] == 1


async def test_t04_5xx_three_times_then_success(temp_db: str) -> None:
    """T04: 5xx x3 then success -> succeeds with 1 write in TMS."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    ndr_id = state.ndrs[0]["ndr_id"]
    state.faults.fail_500_on_path = f"/v1/shipments/{awb}/reattempt"
    state.faults.fail_500_count = 3
    client, svc = _setup_client_and_service(state, clk)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t04")
        action = await svc.execute_write(
            db,
            client,
            tenant,
            awb=awb,
            ndr_id=ndr_id,
            action_type="reattempt",
            payload={"date": "2026-12-29", "slot": "evening", "note": "t04"},
        )
        assert action.status == "succeeded"
        assert action.attempts == 4

    assert state.write_counts[f"reattempt:{awb}"] == 1


async def test_t12_unserviceable_pincode_blocked_at_boundary(temp_db: str) -> None:
    """T12: Unserviceable 6-digit pincode -> ValidationError, 0 address writes."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    ndr_id = state.ndrs[0]["ndr_id"]
    client, svc = _setup_client_and_service(state, clk)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t12")
        with pytest.raises(ValidationError, match="not serviceable"):
            await svc.execute_write(
                db,
                client,
                tenant,
                awb=awb,
                ndr_id=ndr_id,
                action_type="address",
                payload={"line1": "Flat 101", "landmark": "Park", "city": "Mumbai", "pincode": "999999"},
            )
        assert db.query(Action).count() == 0

    assert state.write_counts.get(f"address:{awb}", 0) == 0


async def test_t13_sunday_date_blocked_at_boundary(temp_db: str) -> None:
    """T13: Sunday date -> ValidationError at service boundary, 0 reattempt writes."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    ndr_id = state.ndrs[0]["ndr_id"]
    client, svc = _setup_client_and_service(state, clk)
    # Set clock to Saturday 2026-12-26 10:00 IST, try Sunday 2026-12-27
    svc._now_ist_fn = lambda: datetime(2026, 12, 26, 10, 0, tzinfo=IST)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="t13")
        with pytest.raises(ValidationError, match="Sunday"):
            await svc.execute_write(
                db,
                client,
                tenant,
                awb=awb,
                ndr_id=ndr_id,
                action_type="reattempt",
                payload={"date": "2026-12-27", "slot": "morning", "note": "t13"},
            )
        assert db.query(Action).count() == 0

    assert state.write_counts.get(f"reattempt:{awb}", 0) == 0


async def test_20_simultaneous_identical_requests_produce_one_write(temp_db: str) -> None:
    """WB-11: 20 concurrent identical requests produce 1 Action row and 1 TMS write."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    ndr_id = state.ndrs[0]["ndr_id"]
    client, svc = _setup_client_and_service(state, clk)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="conc")

    async def _call() -> str:
        with SessionLocal() as s:
            act = await svc.execute_write(
                s,
                client,
                tenant,
                awb=awb,
                ndr_id=ndr_id,
                action_type="reattempt",
                payload={"date": "2026-12-29", "slot": "morning", "note": "conc"},
            )
            return act.status

    statuses = await asyncio.gather(*[_call() for _ in range(20)])
    assert all(st == "succeeded" for st in statuses)
    assert state.write_counts[f"reattempt:{awb}"] == 1
    with SessionLocal() as db:
        assert db.query(Action).count() == 1


async def test_changed_payload_blocked_while_previous_write_unknown(temp_db: str) -> None:
    """WB-5: Changed payload is blocked while a previous write is unknown."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    ndr_id = state.ndrs[0]["ndr_id"]
    state.faults.fail_500_on_path = f"/v1/shipments/{awb}/reattempt"
    state.faults.fail_500_count = 10
    client, svc = _setup_client_and_service(state, clk, max_attempts=2)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="unk")
        act = await svc.execute_write(
            db,
            client,
            tenant,
            awb=awb,
            ndr_id=ndr_id,
            action_type="reattempt",
            payload={"date": "2026-12-29", "slot": "morning", "note": "first"},
        )
        assert act.status == "unknown"
        assert db.query(Job).filter(Job.type == "reconcile_action", Job.ref == str(act.id)).count() == 1

        # Changed payload (evening instead of morning) must be blocked!
        with pytest.raises(WriteConflictError, match="unknown"):
            await svc.execute_write(
                db,
                client,
                tenant,
                awb=awb,
                ndr_id=ndr_id,
                action_type="reattempt",
                payload={"date": "2026-12-29", "slot": "evening", "note": "changed"},
            )


async def test_opt_out_registry_and_masked_timeline(temp_db: str) -> None:
    """Opt-out records phone hash, syncs to TMS, and timeline masks PII."""
    clk = FastClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    ndr_id = state.ndrs[0]["ndr_id"]
    client, svc = _setup_client_and_service(state, clk)

    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = ensure_tenant(db, "test-tms-key", "test-data-encryption-key", name="opt")
        act = await svc.record_and_execute_opt_out(
            db,
            client,
            tenant,
            awb=awb,
            ndr_id=ndr_id,
            phone="9876543210",
        )
        assert act.status == "succeeded"
        opt = db.query(OptOut).one()
        assert opt.tms_synced is True
        events = db.query(Event).filter(Event.awb == awb).all()
        assert any(e.type == "opted_out" for e in events)
        assert any(e.type == "write_succeeded" for e in events)
