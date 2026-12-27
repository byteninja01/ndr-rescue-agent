"""Outbound voice nudge call for unanswered reminders (SRD §23 bonus)."""

import json
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import decrypt_text, hash_phone
from app.models import NDR, Conversation, OptOut
from app.writeback.timeline import append_event

IST = timezone(timedelta(hours=5, minutes=30))


def _is_quiet_hours_ist(now_ist: datetime | None = None) -> bool:
    dt = (now_ist or datetime.now(IST)).astimezone(IST)
    return dt.hour >= 21 or dt.hour < 9


def _normalize_indian_e164(phone: str) -> str | None:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) == 10 and digits[0] in "6789":
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    if phone.startswith("+") and len(digits) >= 10:
        return f"+{digits}"
    return None


def build_nudge_twiml(brand: str, callback_url: str) -> str:
    """Build TwiML asking the customer to use the chat or press 1 for a callback."""
    safe_brand = escape(brand)
    safe_url = escape(callback_url)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Gather numDigits="1" action="{safe_url}" method="POST" timeout="6">'
        f"<Say>Hello, this is Dellivery calling regarding your {safe_brand} cash on delivery order. "
        "Please check your chat link to reschedule or update your address, "
        "or press 1 to request a callback from our delivery desk.</Say>"
        "</Gather>"
        "<Say>Thank you. Goodbye.</Say>"
        "</Response>"
    )


async def place_voice_nudge(
    db: Session,
    settings: Settings,
    conv: Conversation,
    ndr: NDR,
    *,
    http_client: httpx.AsyncClient | None = None,
    now_ist: datetime | None = None,
) -> bool:
    """Place at most one voice call via Twilio if VOICE_ENABLED and all guards pass (§23)."""
    if not settings.VOICE_ENABLED:
        return False
    if conv.owner != "agent" or conv.state in {"OPTED_OUT", "RESOLVED", "CLOSED_ABUSE"}:
        return False
    if _is_quiet_hours_ist(now_ist):
        return False
    if not (
        settings.TWILIO_ACCOUNT_SID
        and settings.TWILIO_AUTH_TOKEN
        and settings.TWILIO_FROM_NUMBER
    ):
        return False

    pii = json.loads(decrypt_text(ndr.pii_encrypted, settings.DATA_ENCRYPTION_KEY))
    phone = (pii.get("customer") or {}).get("phone") or ""
    if not phone:
        return False

    p_hash = hash_phone(phone, settings.PII_HASH_SECRET)
    if (
        db.query(OptOut)
        .filter(OptOut.tenant_id == conv.tenant_id, OptOut.phone_hash == p_hash)
        .first()
        is not None
    ):
        return False

    to_number = _normalize_indian_e164(phone)
    if to_number is None:
        return False

    callback_url = f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/voice/callback/{conv.id}"
    twiml = build_nudge_twiml(ndr.brand, callback_url)
    twilio_url = (
        f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Calls.json"
    )

    client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
    owns_client = http_client is None
    try:
        resp = await client.post(
            twilio_url,
            auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
            data={
                "To": to_number,
                "From": settings.TWILIO_FROM_NUMBER,
                "Twiml": twiml,
            },
        )
        if resp.status_code not in {200, 201}:
            append_event(
                db,
                tenant_id=conv.tenant_id,
                awb=conv.awb,
                actor="system",
                event_type="voice_call_failed",
                detail={"status_code": resp.status_code},
            )
            db.commit()
            return False

        call_sid = resp.json().get("sid")
        append_event(
            db,
            tenant_id=conv.tenant_id,
            awb=conv.awb,
            actor="system",
            event_type="voice_call_placed",
            detail={"call_sid": call_sid},
        )
        db.commit()
        return True
    finally:
        if owns_client:
            await client.aclose()
