"""Service-boundary validators for dates, slots, and pincodes (§8.5, §8.6)."""

from datetime import datetime, timedelta, timezone
from typing import Any

from app.tms.client import TMSClient, TMSError

IST = timezone(timedelta(hours=5, minutes=30))

VALID_SLOTS = ("morning", "afternoon", "evening")
# Slot cutoff hours in IST for same-day bookings
SLOT_CUTOFF_HOUR_IST = {
    "morning": 12,
    "afternoon": 16,
    "evening": 20,
}


class ValidationError(Exception):
    """Raised when a date, slot, or address/pincode fails service-boundary validation."""


def validate_reattempt_date_and_slot(
    date_str: str,
    slot: str,
    *,
    now_ist: datetime | None = None,
) -> None:
    """Validate reattempt date (today..today+3 IST, not Sunday) and slot."""
    if slot not in VALID_SLOTS:
        raise ValidationError(f"Invalid slot {slot!r}; must be one of {VALID_SLOTS}")

    try:
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError(f"Invalid date format {date_str!r}; expected YYYY-MM-DD") from exc

    now = now_ist or datetime.now(IST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=IST)
    else:
        now = now.astimezone(IST)

    today = now.date()
    if target_date < today or target_date > today + timedelta(days=3):
        raise ValidationError(
            f"Date {date_str} out of allowed range ({today} to {today + timedelta(days=3)})"
        )
    if target_date.weekday() == 6:
        raise ValidationError(f"Sunday deliveries are not allowed ({date_str})")

    if target_date == today and now.hour >= SLOT_CUTOFF_HOUR_IST[slot]:
        raise ValidationError(f"Slot {slot!r} is already over for today ({date_str})")


async def validate_address_payload(
    client: TMSClient,
    payload: dict[str, Any],
) -> None:
    """Validate address fields and check pincode serviceability via TMS (§8.6)."""
    line1 = (payload.get("line1") or "").strip()
    pincode = (payload.get("pincode") or "").strip()

    if not line1:
        raise ValidationError("Address line1 is required")
    if len(pincode) != 6 or not pincode.isdigit() or pincode[0] == "0":
        raise ValidationError(f"Invalid 6-digit pincode: {pincode!r}")

    try:
        res = await client.get_pincode(pincode)
    except TMSError as exc:
        raise ValidationError(f"Could not verify pincode {pincode}: {exc}") from exc

    if not res.get("valid") or not res.get("serviceable"):
        raise ValidationError(f"Pincode {pincode} is not serviceable")
