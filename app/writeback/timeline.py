"""Append-only masked timeline helper per SRD §7.3."""

from typing import Any

from sqlalchemy.orm import Session

from app.models import Event
from app.safety.masking import KnownPII, mask_value


def append_event(
    db: Session,
    *,
    tenant_id: int,
    awb: str,
    actor: str,
    event_type: str,
    detail: dict[str, Any] | None = None,
    request_id: str | None = None,
    known_pii: KnownPII | None = None,
) -> Event:
    """Append a masked event row to the append-only timeline."""
    masked_detail = mask_value(detail or {}, known_pii=known_pii)
    ev = Event(
        tenant_id=tenant_id,
        awb=awb,
        actor=actor,
        type=event_type,
        detail=masked_detail,
        request_id=request_id,
    )
    db.add(ev)
    return ev
