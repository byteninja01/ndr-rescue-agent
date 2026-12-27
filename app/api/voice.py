"""Voice webhook endpoints for Twilio callback keypress (SRD §23)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Response
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import Conversation
from app.models.base import get_db
from app.writeback.timeline import append_event

router = APIRouter(prefix="/api/voice", tags=["voice"])


@router.post("/callback/{conversation_id}")
def voice_callback(
    conversation_id: str,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
    Digits: Annotated[str, Form()] = "",
) -> Response:
    """Handle Twilio <Gather> keypress. Never triggers TMS writes (§23)."""
    if not settings.VOICE_ENABLED:
        raise HTTPException(status_code=404, detail="Not found")

    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is not None and Digits.strip() == "1":
        if conv.state not in {"OPTED_OUT", "RESOLVED", "CLOSED_ABUSE"}:
            conv.state = "ESCALATED"
        append_event(
            db,
            tenant_id=conv.tenant_id,
            awb=conv.awb,
            actor="customer",
            event_type="voice_callback_requested",
            detail={"digits": "1"},
        )
        db.commit()
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response><Say>Thank you. Our delivery desk will call you back shortly.</Say></Response>"
        )
    else:
        xml = '<?xml version="1.0" encoding="UTF-8"?><Response><Say>Goodbye.</Say></Response>'

    return Response(content=xml, media_type="application/xml")
