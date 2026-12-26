"""Idempotent write-back service implementing WB-1 to WB-11 and opt-out registry."""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import decrypt_text, encrypt_text, hash_phone
from app.models import Action, Job, OptOut, Tenant
from app.tms.client import TMSClient, TMSClientError, TMSUnavailableError
from app.tms.rate_limiter import PRIORITY_WRITE
from app.writeback.timeline import append_event
from app.writeback.validators import (
    ValidationError,
    validate_address_payload,
    validate_reattempt_date_and_slot,
)


class WriteConflictError(Exception):
    """Raised when WB-5, WB-9, or WB-10 blocks a conflicting or post-confirmation write."""


def canonical_json(payload: dict[str, Any]) -> str:
    """Return deterministic canonical JSON string for payload hashing and byte-identical retries."""
    return json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def compute_idempotency_key(
    tenant_key_hash: str,
    awb: str,
    ndr_id: str,
    action_type: str,
    canonical_payload: str,
) -> str:
    """WB-1: sha256(tenant_hash | awb | ndr_id | type | canonical_json(payload))."""
    raw = f"{tenant_key_hash}|{awb}|{ndr_id}|{action_type}|{canonical_payload}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def is_change_visible_in_shipment(
    action_type: str,
    payload: dict[str, Any],
    shipment: dict[str, Any],
) -> bool:
    """Check whether the intended write is already reflected in GET /v1/shipments/{awb}."""
    if action_type == "reattempt":
        return (
            shipment.get("status") == "REATTEMPT_SCHEDULED"
            and shipment.get("next_attempt")
            == {"date": payload.get("date"), "slot": payload.get("slot")}
        )
    if action_type == "address":
        addr = shipment.get("address") or {}
        return (
            addr.get("pincode") == payload.get("pincode")
            and addr.get("line1") == payload.get("line1")
        )
    if action_type == "payment_mode":
        return shipment.get("payment_mode") in {"PREPAID", "PREPAID_PENDING"}
    if action_type == "rto":
        return shipment.get("status") == "RTO_CONFIRMED"
    if action_type == "opt_out":
        return shipment.get("opted_out") is True
    return False


class ShipmentLockRegistry:
    """WB-11: Per-shipment asyncio locks to serialize concurrent write requests."""

    def __init__(self) -> None:
        self._locks: dict[tuple[int, str], asyncio.Lock] = {}

    def for_shipment(self, tenant_id: int, awb: str) -> asyncio.Lock:
        """Return the asyncio.Lock for (tenant_id, awb)."""
        key = (tenant_id, awb)
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock


_DEFAULT_SHIPMENT_LOCKS = ShipmentLockRegistry()


class WriteBackService:
    """Executes validated, idempotent TMS write-backs with lost-response recovery."""

    def __init__(
        self,
        *,
        encryption_secret: str,
        phone_hash_secret: str,
        lock_registry: ShipmentLockRegistry | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        now_ist_fn: Callable[[], datetime] | None = None,
        max_attempts: int = 5,
    ) -> None:
        self.encryption_secret = encryption_secret
        self.phone_hash_secret = phone_hash_secret
        self._locks = lock_registry or _DEFAULT_SHIPMENT_LOCKS
        self._sleep = sleep or asyncio.sleep
        self._now_ist_fn = now_ist_fn
        self.max_attempts = max_attempts

    async def execute_write(
        self,
        db: Session,
        client: TMSClient,
        tenant: Tenant,
        *,
        awb: str,
        ndr_id: str,
        action_type: str,
        payload: dict[str, Any],
        actor: str = "agent",
    ) -> Action:
        """Validate, persist Action (WB-2), and execute write with WB-1..WB-11 guards."""
        # Service-boundary validation (§8.5, §8.6)
        if action_type == "reattempt":
            now_ist = self._now_ist_fn() if self._now_ist_fn else None
            validate_reattempt_date_and_slot(
                str(payload.get("date", "")),
                str(payload.get("slot", "")),
                now_ist=now_ist,
            )
        elif action_type == "address":
            await validate_address_payload(client, payload)
        elif action_type not in {"payment_mode", "rto", "opt_out"}:
            raise ValidationError(f"Unsupported action_type: {action_type!r}")

        canon = canonical_json(payload)
        idem_key = compute_idempotency_key(tenant.key_hash, awb, ndr_id, action_type, canon)

        lock = self._locks.for_shipment(tenant.id, awb)
        async with lock:
            # Check existing non-rejected action of same type (WB-4, WB-5, WB-10)
            existing_same_type = (
                db.query(Action)
                .filter(
                    Action.tenant_id == tenant.id,
                    Action.ndr_id == ndr_id,
                    Action.type == action_type,
                    Action.status != "rejected",
                )
                .one_or_none()
            )
            if existing_same_type is not None:
                if existing_same_type.idempotency_key == idem_key:
                    if existing_same_type.status == "succeeded":
                        return existing_same_type
                    return await self._send_and_reconcile(db, client, existing_same_type, actor=actor)
                if existing_same_type.status == "unknown":
                    raise WriteConflictError(
                        f"Blocked {action_type} for {awb}: previous write is unknown"
                    )
                if existing_same_type.status == "succeeded":
                    raise WriteConflictError(
                        f"Blocked {action_type} for {awb}: already confirmed (WB-10)"
                    )
                raise WriteConflictError(
                    f"Blocked {action_type} for {awb}: active write in status {existing_same_type.status}"
                )

            # WB-9: Conflicting terminal actions (reattempt <-> rto)
            if action_type in {"reattempt", "rto"}:
                opposite = "rto" if action_type == "reattempt" else "reattempt"
                conflict = (
                    db.query(Action)
                    .filter(
                        Action.tenant_id == tenant.id,
                        Action.ndr_id == ndr_id,
                        Action.type == opposite,
                        Action.status.in_(["pending", "sending", "succeeded", "unknown"]),
                    )
                    .first()
                )
                if conflict is not None:
                    raise WriteConflictError(
                        f"Blocked {action_type} for {awb}: conflicting {opposite} ({conflict.status})"
                    )

            # WB-2: Commit row BEFORE HTTP call
            action = Action(
                tenant_id=tenant.id,
                awb=awb,
                ndr_id=ndr_id,
                type=action_type,
                payload_encrypted=encrypt_text(canon, self.encryption_secret),
                idempotency_key=idem_key,
                status="pending",
                attempts=0,
            )
            db.add(action)
            db.commit()
            db.refresh(action)

            return await self._send_and_reconcile(db, client, action, actor=actor)

    async def reconcile_action(
        self,
        db: Session,
        client: TMSClient,
        action_id: int,
    ) -> Action:
        """Reconciler job entrypoint (WB-3, WB-7): recover pending/sending/unknown action."""
        action = db.query(Action).filter(Action.id == action_id).one()
        if action.status in {"succeeded", "rejected"}:
            return action

        lock = self._locks.for_shipment(action.tenant_id, action.awb)
        async with lock:
            db.refresh(action)
            if action.status in {"succeeded", "rejected"}:
                return action
            return await self._send_and_reconcile(
                db, client, action, actor="system", check_first=True
            )

    async def record_and_execute_opt_out(
        self,
        db: Session,
        client: TMSClient,
        tenant: Tenant,
        *,
        awb: str,
        ndr_id: str,
        phone: str,
        actor: str = "agent",
    ) -> Action:
        """Record phone hash in opt_outs and sync opt-out to TMS."""
        p_hash = hash_phone(phone, self.phone_hash_secret)
        opt = (
            db.query(OptOut)
            .filter(OptOut.tenant_id == tenant.id, OptOut.phone_hash == p_hash)
            .one_or_none()
        )
        if opt is None:
            opt = OptOut(tenant_id=tenant.id, phone_hash=p_hash, tms_synced=False)
            db.add(opt)
            append_event(
                db,
                tenant_id=tenant.id,
                awb=awb,
                actor=actor,
                event_type="opted_out",
                detail={"ndr_id": ndr_id},
            )
            db.commit()

        action = await self.execute_write(
            db,
            client,
            tenant,
            awb=awb,
            ndr_id=ndr_id,
            action_type="opt_out",
            payload={},
            actor=actor,
        )
        if action.status == "succeeded":
            opt.tms_synced = True
            db.commit()
        return action

    async def _verify_change_on_tms(
        self,
        client: TMSClient,
        action: Action,
        payload: dict[str, Any],
    ) -> bool:
        """WB-6: Read GET /v1/shipments/{awb} and check if the write is already visible."""
        try:
            shipment = await client.get_shipment(action.awb, priority=PRIORITY_WRITE)
        except (TMSUnavailableError, TMSClientError):
            return False
        return is_change_visible_in_shipment(action.type, payload, shipment)

    async def _dispatch_to_tms(
        self,
        client: TMSClient,
        action: Action,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        if action.type == "reattempt":
            return await client.post_reattempt(action.awb, payload, action.idempotency_key)
        if action.type == "address":
            return await client.post_address(action.awb, payload, action.idempotency_key)
        if action.type == "payment_mode":
            return await client.post_payment_mode(action.awb, payload, action.idempotency_key)
        if action.type == "rto":
            return await client.post_rto(action.awb, payload, action.idempotency_key)
        if action.type == "opt_out":
            return await client.post_opt_out(action.awb, payload, action.idempotency_key)
        raise ValidationError(f"Unsupported action_type: {action.type}")

    async def _send_and_reconcile(
        self,
        db: Session,
        client: TMSClient,
        action: Action,
        *,
        actor: str,
        check_first: bool = False,
    ) -> Action:
        # WB-3: Always decode the stored canonical payload
        payload_bytes = decrypt_text(action.payload_encrypted, self.encryption_secret)
        payload: dict[str, Any] = json.loads(payload_bytes)

        if check_first:
            if await self._verify_change_on_tms(client, action, payload):
                action.status = "succeeded"
                action.confirmed_at = datetime.now(UTC)
                append_event(
                    db,
                    tenant_id=action.tenant_id,
                    awb=action.awb,
                    actor="tms",
                    event_type="write_succeeded",
                    detail={
                        "action_type": action.type,
                        "idempotency_key": action.idempotency_key,
                        "recovered": True,
                    },
                )
                db.commit()
                db.refresh(action)
                return action

        for attempt_idx in range(self.max_attempts):
            action.status = "sending"
            action.attempts += 1
            append_event(
                db,
                tenant_id=action.tenant_id,
                awb=action.awb,
                actor=actor,
                event_type="write_attempted",
                detail={
                    "action_type": action.type,
                    "attempt": action.attempts,
                    "idempotency_key": action.idempotency_key,
                },
            )
            db.commit()

            try:
                await self._dispatch_to_tms(client, action, payload)
                action.status = "succeeded"
                action.confirmed_at = datetime.now(UTC)
                action.last_error = None
                append_event(
                    db,
                    tenant_id=action.tenant_id,
                    awb=action.awb,
                    actor="tms",
                    event_type="write_succeeded",
                    detail={
                        "action_type": action.type,
                        "idempotency_key": action.idempotency_key,
                    },
                )
                db.commit()
                db.refresh(action)
                return action
            except TMSClientError as exc:
                # WB-8: 4xx rejection
                action.status = "rejected"
                action.last_error = str(exc)
                append_event(
                    db,
                    tenant_id=action.tenant_id,
                    awb=action.awb,
                    actor="tms",
                    event_type="write_rejected",
                    detail={
                        "action_type": action.type,
                        "status_code": exc.status_code,
                        "code": exc.code,
                        "idempotency_key": action.idempotency_key,
                    },
                )
                db.commit()
                db.refresh(action)
                return action
            except TMSUnavailableError as exc:
                action.last_error = str(exc)
                # WB-6: Check GET /v1/shipments/{awb} before retrying!
                if await self._verify_change_on_tms(client, action, payload):
                    action.status = "succeeded"
                    action.confirmed_at = datetime.now(UTC)
                    append_event(
                        db,
                        tenant_id=action.tenant_id,
                        awb=action.awb,
                        actor="tms",
                        event_type="write_succeeded",
                        detail={
                            "action_type": action.type,
                            "idempotency_key": action.idempotency_key,
                            "verified_after_drop": True,
                        },
                    )
                    db.commit()
                    db.refresh(action)
                    return action

                if attempt_idx + 1 < self.max_attempts:
                    await self._sleep(0.5 * (2**attempt_idx))

        # WB-7: Still unresolved -> unknown + schedule reconciler job
        action.status = "unknown"
        append_event(
            db,
            tenant_id=action.tenant_id,
            awb=action.awb,
            actor="system",
            event_type="write_unknown",
            detail={
                "action_type": action.type,
                "idempotency_key": action.idempotency_key,
            },
        )
        db.add(
            Job(
                type="reconcile_action",
                ref=str(action.id),
                due_at=datetime.now(UTC) + timedelta(seconds=30),
                status="pending",
            )
        )
        db.commit()
        db.refresh(action)
        return action
