"""Customer web chat and reviewer demo endpoints (SRD §12, §15.4, SAFE-8)."""

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.eval import get_orchestrator, get_tms_client_for_key
from app.conversation.orchestrator import ConversationOrchestrator
from app.core.config import Settings, get_settings
from app.core.security import decrypt_text
from app.models import NDR, Conversation, Message, Tenant
from app.models.base import get_db

router = APIRouter(tags=["chat"])


class ChatMessageIn(BaseModel):
    """POST /api/chat/{token}/messages request body."""

    text: str = Field(..., min_length=1, max_length=4000)
    client_msg_id: str | None = Field(default=None, max_length=128)


@router.get("/api/chat/{token}")
def get_chat_session(
    token: str,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Fetch customer chat session by unguessable token (SAFE-8)."""
    conv = db.query(Conversation).filter(Conversation.chat_token == token).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Chat session not found")

    ndr = db.query(NDR).filter(NDR.tenant_id == conv.tenant_id, NDR.ndr_id == conv.ndr_id).one()
    msgs = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.id.asc())
        .all()
    )
    rendered_msgs = []
    for m in msgs:
        raw_txt = json.loads(decrypt_text(m.text_encrypted, settings.DATA_ENCRYPTION_KEY))["text"]
        rendered_msgs.append(
            {
                "id": m.id,
                "direction": m.direction,
                "sender": m.sender,
                "text": raw_txt,
                "created_at": m.created_at.isoformat(),
            }
        )

    item_name = (ndr.items[0].get("name") if ndr.items else None) or "Order"
    return {
        "conversation_id": conv.id,
        "state": conv.state,
        "language": conv.language,
        "brand": ndr.brand,
        "awb_last4": conv.awb[-4:],
        "reason_code": ndr.reason_code,
        "item_name": item_name,
        "messages": rendered_msgs,
    }


@router.post("/api/chat/{token}/messages")
async def post_chat_message(
    token: str,
    body: ChatMessageIn,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
    orchestrator: Annotated[ConversationOrchestrator, Depends(get_orchestrator)],
) -> dict[str, Any]:
    """Deliver a customer message in the web chat and return agent replies."""
    conv = db.query(Conversation).filter(Conversation.chat_token == token).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Chat session not found")

    tenant = db.query(Tenant).filter(Tenant.id == conv.tenant_id).one()
    api_key = decrypt_text(tenant.key_encrypted, settings.DATA_ENCRYPTION_KEY)
    client = get_tms_client_for_key(settings, api_key)

    replies = await orchestrator.handle_customer_message(
        db,
        client,
        tenant,
        conv,
        body.text,
        client_msg_id=body.client_msg_id,
    )
    db.refresh(conv)
    return {
        "state": conv.state,
        "language": conv.language,
        "replies": [{"text": r} for r in replies],
    }


@router.get("/api/demo/ndrs")
def list_demo_ndrs(
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """List open NDRs (masked) for the reviewer demo page (§15.4)."""
    ndrs = (
        db.query(NDR)
        .filter(NDR.status == "open")
        .order_by(NDR.id.desc())
        .limit(30)
        .all()
    )
    convs = {
        (c.tenant_id, c.ndr_id): c.chat_token
        for c in db.query(Conversation).all()
    }
    return {
        "items": [
            {
                "id": n.id,
                "ndr_id": n.ndr_id,
                "awb": n.awb,
                "brand": n.brand,
                "reason_code": n.reason_code,
                "preferred_language": n.preferred_language,
                "cod_amount": float(n.cod_amount) if n.cod_amount is not None else None,
                "chat_token": convs.get((n.tenant_id, n.ndr_id)),
            }
            for n in ndrs
        ]
    }


@router.post("/api/demo/start/{ndr_id}")
def start_demo_chat(
    ndr_id: str,
    db: Annotated[Session, Depends(get_db)],
    orchestrator: Annotated[ConversationOrchestrator, Depends(get_orchestrator)],
) -> dict[str, Any]:
    """Start or resume a chat for an ingested NDR and return its chat_token."""
    ndr = db.query(NDR).filter(NDR.ndr_id == ndr_id).first()
    if ndr is None:
        raise HTTPException(status_code=404, detail="NDR not found")
    tenant = db.query(Tenant).filter(Tenant.id == ndr.tenant_id).one()
    conv, _ = orchestrator.start_conversation(db, tenant, ndr)
    return {"conversation_id": conv.id, "chat_token": conv.chat_token}
