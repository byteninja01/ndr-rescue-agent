"""Fake TMS FastAPI app matching observed sandbox API, with chaos fault flags (tests only)."""

import asyncio
import copy
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Query, Request, Response

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass
class FaultConfig:
    """Mutable fault injection flags for FakeTMS."""

    fail_500_count: int = 0
    fail_500_on_path: str | None = None
    rate_limit_429_count: int = 0
    retry_after_sec: float = 2.0
    timeout_count: int = 0
    slow_delay_sec: float = 0.0
    commit_then_drop_count: int = 0


@dataclass
class FakeTMSState:
    """In-memory state for FakeTMS."""

    api_keys: set[str] = field(default_factory=lambda: {"test-tms-key"})
    ndrs: list[dict[str, Any]] = field(default_factory=list)
    shipments: dict[str, dict[str, Any]] = field(default_factory=dict)
    serviceable_pincodes: set[str] = field(default_factory=lambda: {"560038", "400013", "110033"})
    idempotency_cache: dict[tuple[str, str, str], tuple[int, dict[str, Any]]] = field(
        default_factory=dict
    )
    webhooks: list[str] = field(default_factory=list)
    faults: FaultConfig = field(default_factory=FaultConfig)
    request_log: list[dict[str, Any]] = field(default_factory=list)
    write_counts: dict[str, int] = field(default_factory=dict)


def seed_ndrs(state: FakeTMSState, count: int = 50) -> None:
    """Populate `count` open NDRs and corresponding shipments."""
    state.ndrs.clear()
    state.shipments.clear()
    for i in range(1, count + 1):
        ndr_id = f"NDRFAKE{i:05d}"
        awb = f"DLVFAKE{i:06d}"
        item = {
            "ndr_id": ndr_id,
            "awb": awb,
            "brand": "Wakefit",
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "courier_remark": "Phone switched off",
            "attempt_no": 1,
            "attempted_at": "2026-12-26T10:00:00.000Z",
            "payment_mode": "COD",
            "cod_amount": 399,
            "customer": {
                "name": f"Customer {i}",
                "phone": f"98000{i:05d}",
                "preferred_language": "en",
            },
            "address": {
                "line1": f"{i}, Test Street",
                "city": "Mumbai",
                "pincode": "400013",
            },
            "items": [{"sku": "SKU1", "name": "Pillow", "qty": 1}],
            "status": "open",
        }
        state.ndrs.append(item)
        state.shipments[awb] = {
            "awb": awb,
            "brand": "Wakefit",
            "status": "NDR",
            "payment_mode": "COD",
            "cod_amount": 399,
            "address": copy.deepcopy(item["address"]),
            "next_attempt": None,
            "opted_out": False,
            "payment_link": None,
            "timeline": [
                {
                    "at": "2026-12-26T10:00:00.000Z",
                    "event": "DELIVERY_FAILED",
                    "detail": "CUSTOMER_NOT_REACHABLE",
                }
            ],
        }


def create_fake_tms_app(
    state: FakeTMSState | None = None,
    clock: Callable[[], float] | None = None,
    now_ist_fn: Callable[[], datetime] | None = None,
) -> tuple[FastAPI, FakeTMSState]:
    """Create a FastAPI FakeTMS instance and return (app, state)."""
    st = state or FakeTMSState()
    clk = clock or time.monotonic
    app = FastAPI(title="Fake TMS")

    def _auth(authorization: str | None) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail={"error": {"code": "UNAUTHORIZED"}})
        key = authorization.removeprefix("Bearer ").strip()
        if key not in st.api_keys:
            raise HTTPException(status_code=401, detail={"error": {"code": "UNAUTHORIZED"}})
        return key

    async def _apply_faults(path: str) -> None:
        st.request_log.append({"path": path, "at": clk()})
        if st.faults.slow_delay_sec > 0:
            await asyncio.sleep(st.faults.slow_delay_sec)
        if st.faults.timeout_count > 0:
            st.faults.timeout_count -= 1
            raise httpx.ReadTimeout("Simulated read timeout")
        if st.faults.rate_limit_429_count > 0:
            st.faults.rate_limit_429_count -= 1
            raise HTTPException(
                status_code=429,
                detail={"error": {"code": "RATE_LIMITED"}},
                headers={"Retry-After": str(st.faults.retry_after_sec)},
            )
        if st.faults.fail_500_count > 0 and (
            st.faults.fail_500_on_path is None or st.faults.fail_500_on_path == path
        ):
            st.faults.fail_500_count -= 1
            raise HTTPException(status_code=500, detail={"error": {"code": "INTERNAL_ERROR"}})

    @app.get("/v1/ndr")
    async def list_ndrs(
        request: Request,
        status: str | None = Query(default=None),
        awb: str | None = Query(default=None),
        page: int = Query(default=1, ge=1),
        per_page: int = Query(default=50, ge=1),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _auth(authorization)
        await _apply_faults(request.url.path)

        items = st.ndrs
        if awb is not None:
            items = [n for n in items if n["awb"] == awb]
            return {
                "data": items,
                "page": 1,
                "per_page": max(1, len(items)),
                "total": len(items),
                "next_page": None,
            }
        if status is not None:
            items = [n for n in items if n.get("status", "open") == status]

        total = len(items)
        start = (page - 1) * per_page
        end = start + per_page
        chunk = items[start:end]
        next_page = page + 1 if end < total else None
        return {
            "data": chunk,
            "page": page,
            "per_page": per_page,
            "total": total,
            "next_page": next_page,
        }

    @app.get("/v1/shipments/{awb}")
    async def get_shipment(
        awb: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _auth(authorization)
        await _apply_faults(request.url.path)
        ship = st.shipments.get(awb)
        if ship is None:
            return Response(
                content='{"error":{"code":"NOT_FOUND","message":"No such shipment"}}',
                status_code=404,
                media_type="application/json",
            )  # type: ignore[return-value]
        return ship

    @app.get("/v1/pincodes/{pincode}")
    async def get_pincode(
        pincode: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _auth(authorization)
        await _apply_faults(request.url.path)
        valid = len(pincode) == 6 and pincode.isdigit() and pincode[0] != "0"
        serviceable = valid and pincode in st.serviceable_pincodes
        return {"pincode": pincode, "valid": valid, "serviceable": serviceable}

    @app.post("/v1/webhooks")
    async def register_webhook(
        body: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _auth(authorization)
        await _apply_faults(request.url.path)
        url = body["url"]
        st.webhooks.append(url)
        return {"url": url}

    def _check_idempotency(
        key: str,
        endpoint: str,
        idem_key: str | None,
    ) -> dict[str, Any] | None:
        if idem_key:
            cached = st.idempotency_cache.get((key, endpoint, idem_key))
            if cached is not None:
                return cached[1]
        return None

    def _commit_and_maybe_drop(
        key: str,
        endpoint: str,
        idem_key: str | None,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        if idem_key:
            st.idempotency_cache[(key, endpoint, idem_key)] = (200, copy.deepcopy(result))
        if st.faults.commit_then_drop_count > 0:
            st.faults.commit_then_drop_count -= 1
            raise httpx.ReadTimeout("Simulated dropped response after commit")
        return result

    @app.post("/v1/shipments/{awb}/reattempt")
    async def post_reattempt(
        awb: str,
        body: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> Any:
        key = _auth(authorization)
        await _apply_faults(request.url.path)
        cached = _check_idempotency(key, f"reattempt:{awb}", idempotency_key)
        if cached is not None:
            return cached

        ship = st.shipments.get(awb)
        if ship is None:
            return Response(
                content='{"error":{"code":"NOT_FOUND","message":"No such shipment"}}',
                status_code=404,
                media_type="application/json",
            )

        dt = datetime.strptime(body["date"], "%Y-%m-%d").date()
        today = (now_ist_fn() if now_ist_fn else datetime.now(IST)).date()
        if dt.weekday() == 6:
            return Response(
                content='{"error":{"code":"SUNDAY","message":"No deliveries on Sunday"}}',
                status_code=422,
                media_type="application/json",
            )
        if dt < today or dt > today + timedelta(days=3):
            return Response(
                content='{"error":{"code":"BAD_DATE","message":"date out of range"}}',
                status_code=422,
                media_type="application/json",
            )

        st.write_counts[f"reattempt:{awb}"] = st.write_counts.get(f"reattempt:{awb}", 0) + 1
        ship["status"] = "REATTEMPT_SCHEDULED"
        ship["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
        return _commit_and_maybe_drop(key, f"reattempt:{awb}", idempotency_key, ship)

    @app.post("/v1/shipments/{awb}/address")
    async def post_address(
        awb: str,
        body: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> Any:
        key = _auth(authorization)
        await _apply_faults(request.url.path)
        cached = _check_idempotency(key, f"address:{awb}", idempotency_key)
        if cached is not None:
            return cached

        ship = st.shipments.get(awb)
        if ship is None:
            return Response(status_code=404)
        st.write_counts[f"address:{awb}"] = st.write_counts.get(f"address:{awb}", 0) + 1
        ship["address"] = copy.deepcopy(body)
        return _commit_and_maybe_drop(key, f"address:{awb}", idempotency_key, ship)

    @app.post("/v1/shipments/{awb}/payment-mode")
    async def post_payment_mode(
        awb: str,
        body: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> Any:
        key = _auth(authorization)
        await _apply_faults(request.url.path)
        cached = _check_idempotency(key, f"payment:{awb}", idempotency_key)
        if cached is not None:
            return cached

        ship = st.shipments.get(awb)
        if ship is None:
            return Response(status_code=404)
        st.write_counts[f"payment:{awb}"] = st.write_counts.get(f"payment:{awb}", 0) + 1
        ship["payment_mode"] = "PREPAID_PENDING"
        ship["payment_link"] = f"https://pay.dellivery.example/{awb}"
        return _commit_and_maybe_drop(key, f"payment:{awb}", idempotency_key, ship)

    @app.post("/v1/shipments/{awb}/rto")
    async def post_rto(
        awb: str,
        body: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> Any:
        key = _auth(authorization)
        await _apply_faults(request.url.path)
        cached = _check_idempotency(key, f"rto:{awb}", idempotency_key)
        if cached is not None:
            return cached

        ship = st.shipments.get(awb)
        if ship is None:
            return Response(status_code=404)
        st.write_counts[f"rto:{awb}"] = st.write_counts.get(f"rto:{awb}", 0) + 1
        ship["status"] = "RTO_CONFIRMED"
        ship["next_attempt"] = None
        return _commit_and_maybe_drop(key, f"rto:{awb}", idempotency_key, ship)

    @app.post("/v1/shipments/{awb}/opt-out")
    async def post_opt_out(
        awb: str,
        request: Request,
        authorization: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> Any:
        key = _auth(authorization)
        await _apply_faults(request.url.path)
        cached = _check_idempotency(key, f"optout:{awb}", idempotency_key)
        if cached is not None:
            return cached

        ship = st.shipments.get(awb)
        if ship is None:
            return Response(status_code=404)
        st.write_counts[f"optout:{awb}"] = st.write_counts.get(f"optout:{awb}", 0) + 1
        ship["opted_out"] = True
        return _commit_and_maybe_drop(key, f"optout:{awb}", idempotency_key, ship)

    return app, st
