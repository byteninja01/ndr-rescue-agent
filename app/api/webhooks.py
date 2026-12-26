"""Webhook receiver endpoint (SRD §6.1)."""

import hmac
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.base import get_db
from app.tms.client import TMSClient
from app.tms.ingestion import ensure_tenant, upsert_ndr

router = APIRouter(tags=["webhooks"])


def get_tms_client(settings: Annotated[Settings, Depends(get_settings)]) -> TMSClient:
    """Provide a TMSClient configured from application settings."""
    if not settings.TMS_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TMS_API_KEY is not configured",
        )
    return TMSClient(base_url=settings.TMS_BASE_URL, api_key=settings.TMS_API_KEY)


@router.post("/api/webhooks/tms/{secret}")
async def receive_tms_webhook(
    secret: str,
    payload: dict[str, Any],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
    client: Annotated[TMSClient, Depends(get_tms_client)],
) -> dict[str, Any]:
    """Treat webhook payload as untrusted hint; re-read NDR from TMS by AWB and upsert."""
    if settings.WEBHOOK_SECRET and not hmac.compare_digest(secret, settings.WEBHOOK_SECRET):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid webhook secret")

    awb = payload.get("awb") or (
        payload.get("data", {}).get("awb") if isinstance(payload.get("data"), dict) else None
    )
    if not awb or not isinstance(awb, str):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing awb")

    ndr_item = await client.get_ndr_by_awb(awb)
    if ndr_item is None:
        return {"status": "ignored", "awb": awb}

    tenant = ensure_tenant(db, client.api_key, settings.DATA_ENCRYPTION_KEY, name="default")
    ndr, created = upsert_ndr(db, tenant.id, ndr_item, settings.DATA_ENCRYPTION_KEY)
    db.commit()
    return {"status": "ok", "awb": awb, "ndr_id": ndr.ndr_id, "created": created}
