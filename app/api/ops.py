"""Ops console API endpoints with session auth, takeover, manual actions, and metrics (§12, §15)."""

import hashlib
import hmac
import json
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.eval import get_tms_client_for_key
from app.core.config import Settings, get_settings
from app.core.security import decrypt_text, encrypt_json, hash_phone
from app.metrics.service import compute_ops_metrics
from app.models import NDR, Action, Conversation, Event, Message, OptOut, Tenant
from app.models.base import get_db
from app.safety.masking import KnownPII, mask_text
from app.tms.ingestion import ensure_tenant, sync_open_ndrs
from app.writeback.service import WriteBackService, WriteConflictError
from app.writeback.timeline import append_event
from app.writeback.validators import ValidationError

router = APIRouter(prefix="/api/ops", tags=["ops"])

_LOGIN_HITS: dict[str, deque[float]] = defaultdict(deque)
_LOGIN_LIMIT_PER_MIN = 10


def _sign_session(username: str, secret: str) -> str:
    sig = hmac.new(secret.encode("utf-8"), username.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{username}:{sig}"


def _verify_session(cookie_val: str | None, settings: Settings) -> str | None:
    if not cookie_val or ":" not in cookie_val:
        return None
    username, sig = cookie_val.split(":", 1)
    expected = hmac.new(
        settings.PII_HASH_SECRET.encode("utf-8"),
        username.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if hmac.compare_digest(sig, expected) and username == settings.CONSOLE_USER:
        return username
    return None


def require_ops_user(
    settings: Annotated[Settings, Depends(get_settings)],
    ops_session: Annotated[str | None, Cookie()] = None,
) -> str:
    """Authenticate ops console request via signed HttpOnly cookie (SAFE-7)."""
    user = _verify_session(ops_session, settings)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return user


class LoginRequest(BaseModel):
    """POST /api/ops/login request body."""

    username: str
    password: str


class OpsMessageIn(BaseModel):
    """POST /api/ops/conversations/{id}/messages request body."""

    text: str = Field(..., min_length=1, max_length=4000)


class OpsManualActionIn(BaseModel):
    """POST /api/ops/conversations/{id}/actions request body."""

    action_type: str
    payload: dict[str, Any]


class OpsCloseIn(BaseModel):
    """POST /api/ops/conversations/{id}/close request body."""

    outcome: str = Field(default="closed", max_length=64)


@router.post("/login")
def ops_login(
    request: Request,
    response: Response,
    body: LoginRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, str]:
    """Rate-limited console login setting an HttpOnly cookie (SAFE-7)."""
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    hits = _LOGIN_HITS[ip]
    while hits and hits[0] <= now - 60.0:
        hits.popleft()
    if len(hits) >= _LOGIN_LIMIT_PER_MIN:
        raise HTTPException(status_code=429, detail="Too many login attempts")
    hits.append(now)

    user_ok = hmac.compare_digest(body.username, settings.CONSOLE_USER)
    pass_ok = hmac.compare_digest(body.password, settings.CONSOLE_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = _sign_session(body.username, settings.PII_HASH_SECRET)
    response.set_cookie(
        key="ops_session",
        value=token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=86400,
    )
    return {"status": "ok", "user": body.username}


@router.post("/logout")
def ops_logout(response: Response) -> dict[str, str]:
    """Clear console session cookie."""
    response.delete_cookie("ops_session")
    return {"status": "ok"}


@router.get("/me")
def ops_me(user: Annotated[str, Depends(require_ops_user)]) -> dict[str, str]:
    """Return current authenticated console user."""
    return {"user": user}


@router.get("/conversations")
def list_conversations(
    _: Annotated[str, Depends(require_ops_user)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    reason: str | None = Query(default=None),
    brand: str | None = Query(default=None),
    language: str | None = Query(default=None),
    q: str | None = Query(default=None),
    attention: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=25, ge=1, le=100),
) -> dict[str, Any]:
    """Paginated live list of conversations with filters (§15.1)."""
    query = db.query(Conversation, NDR).join(
        NDR,
        (Conversation.tenant_id == NDR.tenant_id) & (Conversation.ndr_id == NDR.ndr_id),
    )
    if status_filter:
        query = query.filter(Conversation.state == status_filter)
    if reason:
        query = query.filter(NDR.reason_code == reason)
    if brand:
        query = query.filter(NDR.brand == brand)
    if language:
        query = query.filter(Conversation.language == language)
    if q:
        query = query.filter(Conversation.awb.ilike(f"%{q.strip()}%"))
    if attention:
        query = query.filter(
            Conversation.state.in_(["ESCALATED", "PROCESSING", "CLOSED_NO_RESPONSE"])
        )

    total = query.count()
    rows = (
        query.order_by(Conversation.updated_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    items = []
    for conv, ndr in rows:
        last_msg = (
            db.query(Message)
            .filter(Message.conversation_id == conv.id)
            .order_by(Message.id.desc())
            .first()
        )
        items.append(
            {
                "id": conv.id,
                "awb": conv.awb,
                "ndr_id": conv.ndr_id,
                "brand": ndr.brand,
                "reason_code": ndr.reason_code,
                "language": conv.language,
                "state": conv.state,
                "owner": conv.owner,
                "outcome": conv.outcome,
                "last_message": last_msg.text_masked if last_msg else "",
                "attempted_at": ndr.attempted_at.isoformat(),
                "updated_at": conv.updated_at.isoformat(),
            }
        )

    return {"items": items, "total": total, "page": page, "per_page": per_page}


@router.get("/conversations/{conversation_id}")
def get_conversation_detail(
    conversation_id: str,
    _: Annotated[str, Depends(require_ops_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Full conversation detail with masked PII, timeline, and action statuses (§15.1)."""
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    ndr = db.query(NDR).filter(NDR.tenant_id == conv.tenant_id, NDR.ndr_id == conv.ndr_id).one()
    pii_raw = json.loads(decrypt_text(ndr.pii_encrypted, settings.DATA_ENCRYPTION_KEY))
    cust = pii_raw.get("customer") or {}
    addr = pii_raw.get("address") or {}

    msgs = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.id.asc())
        .all()
    )
    events = (
        db.query(Event)
        .filter(Event.tenant_id == conv.tenant_id, Event.awb == conv.awb)
        .order_by(Event.id.asc())
        .all()
    )
    actions = (
        db.query(Action)
        .filter(Action.tenant_id == conv.tenant_id, Action.ndr_id == conv.ndr_id)
        .order_by(Action.id.asc())
        .all()
    )

    return {
        "id": conv.id,
        "awb": conv.awb,
        "ndr_id": conv.ndr_id,
        "state": conv.state,
        "owner": conv.owner,
        "language": conv.language,
        "outcome": conv.outcome,
        "chat_token": conv.chat_token,
        "ndr": {
            "brand": ndr.brand,
            "reason_code": ndr.reason_code,
            "remark": ndr.remark,
            "attempt_no": ndr.attempt_no,
            "attempted_at": ndr.attempted_at.isoformat(),
            "payment_mode": ndr.payment_mode,
            "cod_amount": float(ndr.cod_amount) if ndr.cod_amount is not None else None,
            "items": ndr.items,
            "customer_masked": {
                "name": "[REDACTED_NAME]",
                "phone": f"******{str(cust.get('phone', ''))[-4:]}",
            },
            "address_masked": {
                "line1": "[REDACTED_ADDRESS]",
                "city": addr.get("city"),
                "pincode": addr.get("pincode"),
            },
        },
        "messages": [
            {
                "id": m.id,
                "direction": m.direction,
                "sender": m.sender,
                "text": m.text_masked,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
        "timeline": [
            {
                "id": e.id,
                "at": e.at.isoformat(),
                "actor": e.actor,
                "type": e.type,
                "detail": e.detail,
            }
            for e in events
        ],
        "actions": [
            {
                "id": a.id,
                "type": a.type,
                "status": a.status,
                "idempotency_key": a.idempotency_key,
                "attempts": a.attempts,
                "last_error": a.last_error,
                "created_at": a.created_at.isoformat(),
                "confirmed_at": a.confirmed_at.isoformat() if a.confirmed_at else None,
            }
            for a in actions
        ],
    }


@router.post("/conversations/{conversation_id}/reveal")
def reveal_pii(
    conversation_id: str,
    user: Annotated[str, Depends(require_ops_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Audited PII reveal for desk agents (SRD §15.1 D11)."""
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ndr = db.query(NDR).filter(NDR.tenant_id == conv.tenant_id, NDR.ndr_id == conv.ndr_id).one()
    pii_raw = json.loads(decrypt_text(ndr.pii_encrypted, settings.DATA_ENCRYPTION_KEY))
    append_event(
        db,
        tenant_id=conv.tenant_id,
        awb=conv.awb,
        actor="ops",
        event_type="pii_revealed",
        detail={"user": user},
    )
    db.commit()
    return pii_raw


@router.post("/conversations/{conversation_id}/takeover")
def takeover_conversation(
    conversation_id: str,
    user: Annotated[str, Depends(require_ops_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Take over conversation (agent stays silent while HUMAN; §15.2)."""
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.state == "WRITING":
        raise HTTPException(status_code=409, detail="Write in progress; retry takeover shortly")
    conv.owner = "human"
    conv.state = "HUMAN"
    append_event(
        db,
        tenant_id=conv.tenant_id,
        awb=conv.awb,
        actor="ops",
        event_type="takeover",
        detail={"user": user},
    )
    db.commit()
    return {"status": "ok", "state": conv.state}


@router.post("/conversations/{conversation_id}/release")
def release_conversation(
    conversation_id: str,
    user: Annotated[str, Depends(require_ops_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Release conversation back to agent."""
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv.owner = "agent"
    if conv.state == "HUMAN":
        conv.state = "AWAITING_REPLY"
    append_event(
        db,
        tenant_id=conv.tenant_id,
        awb=conv.awb,
        actor="ops",
        event_type="released",
        detail={"user": user},
    )
    db.commit()
    return {"status": "ok", "state": conv.state}


@router.post("/conversations/{conversation_id}/messages")
def send_ops_message(
    conversation_id: str,
    body: OpsMessageIn,
    user: Annotated[str, Depends(require_ops_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Send a manual message as ops; blocked server-side if opted out (§15.2)."""
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.state == "OPTED_OUT":
        raise HTTPException(status_code=403, detail="Customer opted out; messaging blocked")

    ndr = db.query(NDR).filter(NDR.tenant_id == conv.tenant_id, NDR.ndr_id == conv.ndr_id).one()
    pii_raw = json.loads(decrypt_text(ndr.pii_encrypted, settings.DATA_ENCRYPTION_KEY))
    cust = pii_raw.get("customer") or {}
    phone = cust.get("phone") or ""
    if phone:
        p_hash = hash_phone(phone, settings.PII_HASH_SECRET)
        if db.query(OptOut).filter(OptOut.tenant_id == conv.tenant_id, OptOut.phone_hash == p_hash).first():
            raise HTTPException(status_code=403, detail="Customer phone opted out; messaging blocked")

    known = KnownPII(
        names=(cust["name"],) if cust.get("name") else (),
        phones=(phone,) if phone else (),
    )
    masked = mask_text(body.text, known_pii=known)
    msg = Message(
        conversation_id=conv.id,
        direction="outbound",
        sender="ops",
        text_encrypted=encrypt_json({"text": body.text}, settings.DATA_ENCRYPTION_KEY),
        text_masked=masked,
    )
    db.add(msg)
    append_event(
        db,
        tenant_id=conv.tenant_id,
        awb=conv.awb,
        actor="ops",
        event_type="message_out",
        detail={"text": masked, "user": user},
        known_pii=known,
    )
    db.commit()
    return {"status": "ok", "text_masked": masked}


@router.post("/conversations/{conversation_id}/actions")
async def trigger_manual_action(
    conversation_id: str,
    body: OpsManualActionIn,
    _: Annotated[str, Depends(require_ops_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Execute a manual TMS write-back through WriteBackService (§12)."""
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    tenant = db.query(Tenant).filter(Tenant.id == conv.tenant_id).one()
    api_key = decrypt_text(tenant.key_encrypted, settings.DATA_ENCRYPTION_KEY)
    client = get_tms_client_for_key(settings, api_key)
    wb = WriteBackService(
        encryption_secret=settings.DATA_ENCRYPTION_KEY,
        phone_hash_secret=settings.PII_HASH_SECRET,
    )
    try:
        action = await wb.execute_write(
            db,
            client,
            tenant,
            awb=conv.awb,
            ndr_id=conv.ndr_id,
            action_type=body.action_type,
            payload=body.payload,
            actor="ops",
        )
    except (ValidationError, WriteConflictError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if action.status == "succeeded":
        conv.state = "RESOLVED"
        conv.outcome = body.action_type
        conv.resolved_at = datetime.now(UTC)
        db.commit()
    elif action.status == "unknown":
        conv.state = "PROCESSING"
        db.commit()

    return {
        "action_id": action.id,
        "status": action.status,
        "idempotency_key": action.idempotency_key,
        "last_error": action.last_error,
    }


@router.post("/conversations/{conversation_id}/close")
def close_conversation(
    conversation_id: str,
    body: OpsCloseIn,
    user: Annotated[str, Depends(require_ops_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Close conversation manually from the ops console."""
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv.state = "RESOLVED"
    conv.outcome = body.outcome
    conv.resolved_at = datetime.now(UTC)
    append_event(
        db,
        tenant_id=conv.tenant_id,
        awb=conv.awb,
        actor="ops",
        event_type="closed",
        detail={"user": user, "outcome": body.outcome},
    )
    db.commit()
    return {"status": "ok", "state": conv.state}


@router.get("/metrics")
def get_metrics(
    _: Annotated[str, Depends(require_ops_user)],
    db: Annotated[Session, Depends(get_db)],
    brand: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query(alias="from")] = None,
    date_to: Annotated[datetime | None, Query(alias="to")] = None,
) -> dict[str, Any]:
    """Return §15.3 operational metrics and cost-per-rescue."""
    return compute_ops_metrics(db, brand=brand, date_from=date_from, date_to=date_to)


@router.post("/sync")
async def manual_sync(
    _: Annotated[str, Depends(require_ops_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Trigger manual paginated NDR poll from TMS."""
    if not settings.TMS_API_KEY:
        raise HTTPException(status_code=503, detail="TMS_API_KEY is not configured")
    client = get_tms_client_for_key(settings, settings.TMS_API_KEY)
    tenant = ensure_tenant(db, settings.TMS_API_KEY, settings.DATA_ENCRYPTION_KEY, name="default")
    res = await sync_open_ndrs(db, client, tenant, settings.DATA_ENCRYPTION_KEY)
    return {
        "complete": res.complete,
        "partial": res.partial,
        "pages_fetched": res.pages_fetched,
        "ndrs_upserted": res.ndrs_upserted,
        "ndrs_created": res.ndrs_created,
        "retries": res.retries,
        "duration_sec": res.duration_sec,
        "error": res.error,
    }
