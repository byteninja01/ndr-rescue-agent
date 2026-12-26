"""Unit tests for §13 database models and constraints."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import (
    NDR,
    Action,
    Conversation,
    Event,
    Job,
    LLMCall,
    Message,
    OptOut,
    Tenant,
)
from app.models.base import get_session_factory


def test_create_all_tables_and_constraints(temp_db: str) -> None:
    """Verify all §13 tables can be written and unique constraints hold."""
    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = Tenant(key_hash="hash1", key_encrypted="enc1", name="pilot")
        db.add(tenant)
        db.flush()

        ndr = NDR(
            tenant_id=tenant.id,
            ndr_id="NDR001",
            awb="AWB001",
            brand="Wakefit",
            reason_code="CUSTOMER_NOT_REACHABLE",
            remark="No answer",
            attempt_no=1,
            attempted_at=datetime.now(UTC),
            payment_mode="COD",
            cod_amount=499,
            pii_encrypted="enc_pii",
            preferred_language="en",
            items=[{"name": "Pillow", "qty": 1}],
            status="open",
        )
        db.add(ndr)

        conv = Conversation(
            id="conv-uuid-1",
            tenant_id=tenant.id,
            awb="AWB001",
            ndr_id="NDR001",
            state="CREATED",
            language="en",
            chat_token="tok-123",
            owner="agent",
        )
        db.add(conv)
        db.flush()

        msg = Message(
            conversation_id=conv.id,
            direction="outbound",
            sender="agent",
            text_encrypted="enc_msg",
            text_masked="masked_msg",
            client_msg_id="m1",
        )
        db.add(msg)

        action = Action(
            tenant_id=tenant.id,
            awb="AWB001",
            ndr_id="NDR001",
            type="reattempt",
            payload_encrypted="enc_payload",
            idempotency_key="idem-1",
            status="pending",
        )
        db.add(action)

        ev = Event(
            tenant_id=tenant.id,
            awb="AWB001",
            actor="system",
            type="ndr_ingested",
            detail={"ndr_id": "NDR001"},
            request_id="req-1",
        )
        db.add(ev)

        opt = OptOut(tenant_id=tenant.id, phone_hash="ph-1", tms_synced=True)
        db.add(opt)

        llm = LLMCall(
            conversation_id=conv.id,
            model="test-model",
            input_tokens=10,
            output_tokens=5,
            latency_ms=100,
            cost_inr=0.01,
        )
        db.add(llm)

        job = Job(type="reminder", ref=conv.id, due_at=datetime.now(UTC), status="pending")
        db.add(job)
        db.commit()

        assert db.query(NDR).count() == 1
        assert db.query(Action).count() == 1


def test_action_partial_unique_constraint_wb4(temp_db: str) -> None:
    """WB-4: at most one non-rejected action per (tenant, ndr_id, type); rejected allows retry."""
    SessionLocal = get_session_factory(temp_db)
    with SessionLocal() as db:
        tenant = Tenant(key_hash="hash2", key_encrypted="enc2", name="pilot2")
        db.add(tenant)
        db.flush()

        a1 = Action(
            tenant_id=tenant.id,
            awb="AWB002",
            ndr_id="NDR002",
            type="reattempt",
            payload_encrypted="p1",
            idempotency_key="k1",
            status="rejected",
        )
        db.add(a1)
        db.commit()

        # Allowed because a1 is rejected
        a2 = Action(
            tenant_id=tenant.id,
            awb="AWB002",
            ndr_id="NDR002",
            type="reattempt",
            payload_encrypted="p2",
            idempotency_key="k2",
            status="pending",
        )
        db.add(a2)
        db.commit()

        # Blocked because a2 is non-rejected
        a3 = Action(
            tenant_id=tenant.id,
            awb="AWB002",
            ndr_id="NDR002",
            type="reattempt",
            payload_encrypted="p3",
            idempotency_key="k3",
            status="pending",
        )
        db.add(a3)
        with pytest.raises(IntegrityError):
            db.commit()
