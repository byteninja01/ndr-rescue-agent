"""Graded eval hook endpoints (SRD §11, SAFE-9)."""

import asyncio
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.conversation.orchestrator import ConversationOrchestrator
from app.conversation.templates import render_template
from app.core.config import Settings, get_settings
from app.core.security import decrypt_text
from app.models import Conversation, Tenant
from app.models.base import get_db
from app.nlu.llm import LLMClassifier
from app.tms.client import TMSClient, TMSClientError, TMSUnavailableError
from app.tms.ingestion import ensure_tenant, upsert_ndr
from app.writeback.service import WriteBackService

router = APIRouter(tags=["eval"])

_IP_HITS: dict[str, deque[float]] = defaultdict(deque)
_EVAL_RATE_LIMIT_PER_MIN = 120


def _require_eval_enabled(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    if not settings.ENABLE_EVAL_HOOKS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    hits = _IP_HITS[client_ip]
    while hits and hits[0] <= now - 60.0:
        hits.popleft()
    if len(hits) >= _EVAL_RATE_LIMIT_PER_MIN:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Eval hook rate limit exceeded",
        )
    hits.append(now)


def get_tms_client_for_key(settings: Settings, api_key: str) -> TMSClient:
    """Create a TMSClient bound to a specific tenant API key."""
    return TMSClient(base_url=settings.TMS_BASE_URL, api_key=api_key)


def get_orchestrator(settings: Annotated[Settings, Depends(get_settings)]) -> ConversationOrchestrator:
    """Build ConversationOrchestrator from settings."""
    wb = WriteBackService(
        encryption_secret=settings.DATA_ENCRYPTION_KEY,
        phone_hash_secret=settings.PII_HASH_SECRET,
    )
    llm = LLMClassifier(
        provider=settings.LLM_PROVIDER,
        model=settings.LLM_MODEL,
        api_key=settings.LLM_API_KEY,
    )
    return ConversationOrchestrator(
        encryption_secret=settings.DATA_ENCRYPTION_KEY,
        phone_hash_secret=settings.PII_HASH_SECRET,
        writeback_service=wb,
        llm_classifier=llm,
    )


class EvalStartRequest(BaseModel):
    """POST /api/eval/conversations request body."""

    awb: str = Field(..., min_length=1, max_length=128)
    tms_api_key: str = Field(..., min_length=1, max_length=512)


class EvalMessageRequest(BaseModel):
    """POST /api/eval/conversations/{id}/messages request body."""

    text: str = Field(..., max_length=4000)


class EvalMessageOut(BaseModel):
    """Single message object in eval responses."""

    text: str


class EvalStartResponse(BaseModel):
    """POST /api/eval/conversations response body."""

    conversation_id: str
    messages: list[EvalMessageOut]


class EvalMessagesResponse(BaseModel):
    """POST /api/eval/conversations/{id}/messages response body."""

    messages: list[EvalMessageOut]


@router.post("/api/eval/conversations", response_model=EvalStartResponse)
async def eval_start_conversation(
    body: EvalStartRequest,
    _: Annotated[None, Depends(_require_eval_enabled)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
    orchestrator: Annotated[ConversationOrchestrator, Depends(get_orchestrator)],
) -> EvalStartResponse:
    """Start or return a conversation for an AWB using the caller's TMS key (§11.1)."""
    client = get_tms_client_for_key(settings, body.tms_api_key)
    try:
        ndr_item = await client.get_ndr_by_awb(body.awb)
    except TMSClientError as exc:
        if exc.status_code == 401:
            raise HTTPException(status_code=401, detail="Invalid TMS API key") from exc
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except TMSUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"TMS unavailable: {exc}",
        ) from exc

    if ndr_item is None:
        raise HTTPException(status_code=404, detail=f"No open NDR found for AWB {body.awb}")

    tenant = ensure_tenant(db, body.tms_api_key, settings.DATA_ENCRYPTION_KEY, name="eval")
    ndr, _ = upsert_ndr(db, tenant.id, ndr_item, settings.DATA_ENCRYPTION_KEY)
    db.commit()
    db.refresh(ndr)

    conv, msgs = orchestrator.start_conversation(db, tenant, ndr)
    return EvalStartResponse(
        conversation_id=conv.id,
        messages=[EvalMessageOut(text=m) for m in msgs],
    )


@router.post("/api/eval/conversations/{conversation_id}/messages", response_model=EvalMessagesResponse)
async def eval_post_message(
    conversation_id: str,
    body: EvalMessageRequest,
    _: Annotated[None, Depends(_require_eval_enabled)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
    orchestrator: Annotated[ConversationOrchestrator, Depends(get_orchestrator)],
) -> EvalMessagesResponse:
    """Deliver one customer message and wait for processing + TMS write-back (§11.2)."""
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    tenant = db.query(Tenant).filter(Tenant.id == conv.tenant_id).one()
    api_key = decrypt_text(tenant.key_encrypted, settings.DATA_ENCRYPTION_KEY)
    client = get_tms_client_for_key(settings, api_key)

    try:
        msgs = await asyncio.wait_for(
            orchestrator.handle_customer_message(db, client, tenant, conv, body.text),
            timeout=60.0,
        )
    except TimeoutError:
        msgs = [render_template("write_processing", conv.language)]

    return EvalMessagesResponse(messages=[EvalMessageOut(text=m) for m in msgs])
