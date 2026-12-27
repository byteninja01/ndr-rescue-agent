"""DB-backed scheduler for reminders, handoffs, reconcilers, and outbound starter (§8.9)."""

import json
from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.conversation.orchestrator import ConversationOrchestrator
from app.conversation.templates import render_template
from app.core.brands import get_brand_config
from app.core.config import Settings
from app.core.security import decrypt_text, encrypt_json
from app.models import NDR, Conversation, Job, Message, Tenant
from app.safety.masking import KnownPII, mask_text
from app.scheduler.voice import place_voice_nudge
from app.tms.client import TMSClient
from app.writeback.timeline import append_event

IST = timezone(timedelta(hours=5, minutes=30))


def is_quiet_hours_ist(now_ist: datetime | None = None) -> bool:
    """Return True during 21:00–09:00 IST (§8.9 D10)."""
    dt = (now_ist or datetime.now(IST)).astimezone(IST)
    return dt.hour >= 21 or dt.hour < 9


def next_morning_utc(now_ist: datetime | None = None) -> datetime:
    """Return the next 09:00 IST converted to UTC."""
    dt = (now_ist or datetime.now(IST)).astimezone(IST)
    target_date = dt.date() if dt.hour < 9 else (dt.date() + timedelta(days=1))
    morning_ist = datetime(target_date.year, target_date.month, target_date.day, 9, 0, tzinfo=IST)
    return morning_ist.astimezone(UTC)


def schedule_reminder_job(
    db: Session,
    conv_id: str,
    *,
    delay_min: int = 30,
    now_utc: datetime | None = None,
) -> Job:
    """Persist a pending reminder job in the DB."""
    now = now_utc or datetime.now(UTC)
    job = Job(
        type="reminder",
        ref=conv_id,
        due_at=now + timedelta(minutes=delay_min),
        status="pending",
    )
    db.add(job)
    return job


async def process_due_jobs(
    db: Session,
    client: TMSClient | None,
    orchestrator: ConversationOrchestrator,
    *,
    now_utc: datetime | None = None,
    now_ist: datetime | None = None,
    handoff_after_min: int = 60,
    settings: Settings | None = None,
) -> dict[str, int]:
    """Process all pending DB jobs with due_at <= now_utc. Safe across restarts."""
    utc_now = now_utc or datetime.now(UTC)
    ist_now = (now_ist or utc_now.astimezone(IST)).astimezone(IST)
    counts = {"reminders": 0, "handoffs": 0, "reconciled": 0, "deferred": 0, "skipped": 0}

    due_jobs = (
        db.query(Job)
        .filter(Job.status == "pending", Job.due_at <= utc_now)
        .order_by(Job.due_at.asc(), Job.id.asc())
        .all()
    )

    for job in due_jobs:
        if job.type == "reconcile_action":
            if client is None:
                continue
            action = await orchestrator.writeback.reconcile_action(db, client, int(job.ref))
            if action.status in {"succeeded", "rejected"}:
                job.status = "done"
                counts["reconciled"] += 1
            else:
                job.due_at = utc_now + timedelta(seconds=60)
                counts["deferred"] += 1
            db.commit()
            continue

        conv = db.query(Conversation).filter(Conversation.id == job.ref).one_or_none()
        if conv is None:
            job.status = "done"
            counts["skipped"] += 1
            db.commit()
            continue

        if job.type == "reminder":
            # Never remind opted-out, resolved, human-owned, or closed conversations
            if (
                conv.state not in {"AWAITING_REPLY", "COLLECTING"}
                or conv.owner != "agent"
                or conv.reminder_sent_at is not None
            ):
                job.status = "done"
                counts["skipped"] += 1
                db.commit()
                continue

            ndr = (
                db.query(NDR)
                .filter(NDR.tenant_id == conv.tenant_id, NDR.ndr_id == conv.ndr_id)
                .one()
            )
            brand_cfg = get_brand_config(ndr.brand)
            if brand_cfg.quiet_hours and is_quiet_hours_ist(ist_now):
                job.due_at = next_morning_utc(ist_now)
                counts["deferred"] += 1
                db.commit()
                continue

            # Atomic DB guard against double reminders
            res = db.execute(
                update(Conversation)
                .where(
                    Conversation.id == conv.id,
                    Conversation.reminder_sent_at.is_(None),
                )
                .values(reminder_sent_at=utc_now)
            )
            if res.rowcount == 0:
                job.status = "done"
                counts["skipped"] += 1
                db.commit()
                continue

            pii = json.loads(decrypt_text(ndr.pii_encrypted, orchestrator.encryption_secret))
            cust = pii.get("customer") or {}
            known = KnownPII(
                names=(cust["name"],) if cust.get("name") else (),
                phones=(cust["phone"],) if cust.get("phone") else (),
            )
            msg_text = render_template(
                "reminder_nudge",
                conv.language,
                brand=ndr.brand,
                awb_last4=conv.awb[-4:],
            )
            masked = mask_text(msg_text, known_pii=known)
            db.add(
                Message(
                    conversation_id=conv.id,
                    direction="outbound",
                    sender="agent",
                    text_encrypted=encrypt_json({"text": msg_text}, orchestrator.encryption_secret),
                    text_masked=masked,
                )
            )
            append_event(
                db,
                tenant_id=conv.tenant_id,
                awb=conv.awb,
                actor="agent",
                event_type="reminder_sent",
                detail={"text": masked},
                known_pii=known,
            )
            db.add(
                Job(
                    type="handoff",
                    ref=conv.id,
                    due_at=utc_now + timedelta(minutes=handoff_after_min),
                    status="pending",
                )
            )
            job.status = "done"
            counts["reminders"] += 1
            db.commit()

        elif job.type == "handoff":
            if conv.state not in {"AWAITING_REPLY", "COLLECTING", "AWAITING_CONFIRM"} or conv.owner != "agent":
                job.status = "done"
                counts["skipped"] += 1
                db.commit()
                continue

            if settings is not None and settings.VOICE_ENABLED:
                ndr = (
                    db.query(NDR)
                    .filter(NDR.tenant_id == conv.tenant_id, NDR.ndr_id == conv.ndr_id)
                    .one_or_none()
                )
                if ndr is not None:
                    await place_voice_nudge(db, settings, conv, ndr, now_ist=ist_now)

            conv.state = "CLOSED_NO_RESPONSE"
            conv.outcome = "no_reply"
            conv.resolved_at = utc_now
            append_event(
                db,
                tenant_id=conv.tenant_id,
                awb=conv.awb,
                actor="system",
                event_type="handoff",
                detail={"reason": "no_response_after_reminder"},
            )
            job.status = "done"
            counts["handoffs"] += 1
            db.commit()

    return counts


def run_outbound_batch(
    db: Session,
    tenant: Tenant,
    orchestrator: ConversationOrchestrator,
    *,
    outbound_enabled: bool,
    batch_cap: int = 20,
    reminder_after_min: int = 30,
    now_utc: datetime | None = None,
    now_ist: datetime | None = None,
) -> int:
    """Start conversations for uncontacted open NDRs up to `batch_cap` (gated by OUTBOUND_ENABLED)."""
    if not outbound_enabled:
        return 0
    ist_now = now_ist or datetime.now(IST)
    if is_quiet_hours_ist(ist_now):
        return 0

    existing_ndr_ids = {
        row[0]
        for row in db.query(Conversation.ndr_id)
        .filter(Conversation.tenant_id == tenant.id)
        .all()
    }
    candidates = (
        db.query(NDR)
        .filter(NDR.tenant_id == tenant.id, NDR.status == "open")
        .order_by(NDR.attempted_at.desc())
        .all()
    )

    started = 0
    for ndr in candidates:
        if ndr.ndr_id in existing_ndr_ids:
            continue
        conv, msgs = orchestrator.start_conversation(db, tenant, ndr)
        if msgs:
            brand_cfg = get_brand_config(ndr.brand)
            schedule_reminder_job(
                db,
                conv.id,
                delay_min=brand_cfg.reminder_after_min or reminder_after_min,
                now_utc=now_utc,
            )
            db.commit()
        started += 1
        if started >= batch_cap:
            break
    return started
