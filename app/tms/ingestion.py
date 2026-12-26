"""NDR ingestion, upsert, and paginated sync (SRD §6.1, TMS-7)."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import encrypt_json, encrypt_text, hash_api_key
from app.models import NDR, Event, Tenant
from app.tms.client import TMSClient, TMSError


@dataclass
class SyncResult:
    """Honest summary of a paginated NDR sync run."""

    complete: bool
    partial: bool
    pages_fetched: int
    pages_failed: int
    ndrs_upserted: int
    ndrs_created: int
    retries: int
    duration_sec: float
    error: str | None = None


def ensure_tenant(
    db: Session,
    api_key: str,
    encryption_secret: str,
    name: str | None = None,
) -> Tenant:
    """Return existing Tenant for api_key or create a new one."""
    k_hash = hash_api_key(api_key)
    tenant = db.query(Tenant).filter(Tenant.key_hash == k_hash).one_or_none()
    if tenant is not None:
        return tenant

    tenant = Tenant(
        key_hash=k_hash,
        key_encrypted=encrypt_text(api_key, encryption_secret),
        name=name,
    )
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    return tenant


def _parse_iso_dt(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def upsert_ndr(
    db: Session,
    tenant_id: int,
    item: dict[str, Any],
    encryption_secret: str,
) -> tuple[NDR, bool]:
    """Upsert an NDR record keyed by (tenant_id, ndr_id). Returns (ndr, created)."""
    ndr_id = item["ndr_id"]
    awb = item["awb"]
    customer = item.get("customer") or {}
    address = item.get("address") or {}
    pii_encrypted = encrypt_json({"customer": customer, "address": address}, encryption_secret)
    attempted_at = _parse_iso_dt(item["attempted_at"])
    preferred_lang = customer.get("preferred_language")
    status = item.get("status", "open")

    existing = (
        db.query(NDR)
        .filter(NDR.tenant_id == tenant_id, NDR.ndr_id == ndr_id)
        .one_or_none()
    )
    if existing is not None:
        existing.awb = awb
        existing.brand = item["brand"]
        existing.reason_code = item["reason_code"]
        existing.remark = item.get("courier_remark")
        existing.attempt_no = int(item.get("attempt_no", 1))
        existing.attempted_at = attempted_at
        existing.payment_mode = item.get("payment_mode", "COD")
        existing.cod_amount = item.get("cod_amount")
        existing.pii_encrypted = pii_encrypted
        existing.preferred_language = preferred_lang
        existing.items = item.get("items") or []
        existing.status = status
        return existing, False

    ndr = NDR(
        tenant_id=tenant_id,
        ndr_id=ndr_id,
        awb=awb,
        brand=item["brand"],
        reason_code=item["reason_code"],
        remark=item.get("courier_remark"),
        attempt_no=int(item.get("attempt_no", 1)),
        attempted_at=attempted_at,
        payment_mode=item.get("payment_mode", "COD"),
        cod_amount=item.get("cod_amount"),
        pii_encrypted=pii_encrypted,
        preferred_language=preferred_lang,
        items=item.get("items") or [],
        status=status,
    )
    db.add(ndr)
    db.add(
        Event(
            tenant_id=tenant_id,
            awb=awb,
            actor="system",
            type="ndr_ingested",
            detail={"ndr_id": ndr_id, "reason_code": item["reason_code"]},
        )
    )
    return ndr, True


async def sync_open_ndrs(
    db: Session,
    client: TMSClient,
    tenant: Tenant,
    encryption_secret: str,
    *,
    per_page: int = 50,
    clock: Callable[[], float] | None = None,
) -> SyncResult:
    """Paginate GET /v1/ndr?status=open until next_page is null. Honest about partial failure."""
    clk = clock or time.monotonic
    t0 = clk()
    start_retries = client.total_retries
    page: int | None = 1
    pages_fetched = 0
    pages_failed = 0
    ndrs_upserted = 0
    ndrs_created = 0
    error: str | None = None

    while page is not None:
        try:
            res = await client.get_ndr_page(status="open", page=page, per_page=per_page)
        except TMSError as exc:
            pages_failed += 1
            error = str(exc)
            break

        pages_fetched += 1
        for item in res.get("data", []):
            _, created = upsert_ndr(db, tenant.id, item, encryption_secret)
            ndrs_upserted += 1
            if created:
                ndrs_created += 1
        db.commit()
        page = res.get("next_page")

    complete = pages_failed == 0 and page is None
    partial = pages_failed > 0 and pages_fetched > 0
    return SyncResult(
        complete=complete,
        partial=partial,
        pages_fetched=pages_fetched,
        pages_failed=pages_failed,
        ndrs_upserted=ndrs_upserted,
        ndrs_created=ndrs_created,
        retries=client.total_retries - start_retries,
        duration_sec=round(clk() - t0, 3),
        error=error,
    )
