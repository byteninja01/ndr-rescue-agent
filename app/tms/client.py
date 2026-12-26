"""Unified TMS HTTP client (TMS-1 to TMS-10)."""

import asyncio
import json
import logging
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

from app.tms.rate_limiter import (
    PRIORITY_CONVERSATION,
    PRIORITY_POLL,
    PRIORITY_WRITE,
    RateLimiterRegistry,
)

logger = logging.getLogger("tms.client")

_DEFAULT_REGISTRY = RateLimiterRegistry(max_per_window=28, window_sec=60.0)


class TMSError(Exception):
    """Base error for TMS client failures."""


class TMSClientError(TMSError):
    """Non-retryable 4xx error from TMS."""

    def __init__(
        self,
        status_code: int,
        code: str | None = None,
        message: str = "",
        body: Any = None,
    ) -> None:
        super().__init__(f"TMS {status_code} ({code}): {message}")
        self.status_code = status_code
        self.code = code
        self.message = message
        self.body = body


class TMSUnavailableError(TMSError):
    """Raised when TMS fails after retries or deadline."""


class TMSCircuitOpenError(TMSError):
    """Raised when the polling circuit breaker is open."""


@dataclass
class _CacheEntry:
    value: Any
    expires_at: float


class PollCircuitBreaker:
    """Circuit breaker for background polling only (TMS-10)."""

    def __init__(
        self,
        failure_threshold: int = 5,
        cooldown_sec: float = 60.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_sec = cooldown_sec
        self._clock = clock or time.monotonic
        self._consecutive_failures = 0
        self._open_until: float = 0.0

    def is_open(self) -> bool:
        """Return True if polling is currently paused."""
        return self._clock() < self._open_until

    def record_success(self) -> None:
        """Reset failure counter on successful poll."""
        self._consecutive_failures = 0
        self._open_until = 0.0

    def record_failure(self) -> None:
        """Increment failure counter and open circuit if threshold reached."""
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.failure_threshold:
            self._open_until = self._clock() + self.cooldown_sec


class TMSClient:
    """Single HTTP client for all TMS communication (TMS-1)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        rate_limiter_registry: RateLimiterRegistry | None = None,
        http_client: httpx.AsyncClient | None = None,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        jitter_fn: Callable[[float, float], float] | None = None,
        max_attempts: int = 5,
        deadline_sec: float = 30.0,
        poll_circuit_breaker: PollCircuitBreaker | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._registry = rate_limiter_registry or _DEFAULT_REGISTRY
        self._limiter = self._registry.for_key(api_key)
        self._external_client = http_client
        self._clock = clock or time.monotonic
        self._sleep = sleep or asyncio.sleep
        self._jitter = jitter_fn or random.uniform
        self.max_attempts = max_attempts
        self.deadline_sec = deadline_sec
        self.poll_breaker = poll_circuit_breaker or PollCircuitBreaker(clock=self._clock)

        self._pincode_cache: dict[str, _CacheEntry] = {}
        self._shipment_cache: dict[tuple[str, str], Any] = {}
        self.total_retries = 0

    def _make_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(15.0, connect=5.0),
        )

    def _log_request(
        self,
        *,
        method: str,
        path_template: str,
        status: int | str,
        attempt: int,
        latency_ms: int,
        request_id: str,
    ) -> None:
        payload = {
            "method": method,
            "path_template": path_template,
            "status": status,
            "attempt": attempt,
            "latency_ms": latency_ms,
            "request_id": request_id,
        }
        logger.info(json.dumps(payload))

    async def _request(
        self,
        method: str,
        path: str,
        *,
        path_template: str,
        priority: int = PRIORITY_CONVERSATION,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retry_transient: bool = True,
    ) -> Any:
        start_deadline = self._clock()
        attempt = 0
        rate_limit_waits = 0
        req_headers = {"Authorization": f"Bearer {self.api_key}"}
        if headers:
            req_headers.update(headers)

        client = self._external_client or self._make_client()
        owns_client = self._external_client is None
        try:
            while True:
                if self._clock() - start_deadline > self.deadline_sec and attempt > 0:
                    raise TMSUnavailableError(f"Deadline exceeded for {method} {path_template}")

                await self._limiter.acquire(priority=priority)
                request_id = str(uuid.uuid4())[:8]
                req_start = self._clock()

                try:
                    resp = await client.request(
                        method,
                        path,
                        params=params,
                        json=json_body,
                        headers=req_headers,
                    )
                    latency_ms = int((self._clock() - req_start) * 1000)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    attempt += 1
                    latency_ms = int((self._clock() - req_start) * 1000)
                    self._log_request(
                        method=method,
                        path_template=path_template,
                        status=type(exc).__name__,
                        attempt=attempt,
                        latency_ms=latency_ms,
                        request_id=request_id,
                    )
                    if not retry_transient or attempt >= self.max_attempts:
                        raise TMSUnavailableError(
                            f"TMS transport failure after {attempt} attempts: {exc}"
                        ) from exc
                    self.total_retries += 1
                    await self._backoff(attempt, start_deadline)
                    continue

                self._log_request(
                    method=method,
                    path_template=path_template,
                    status=resp.status_code,
                    attempt=attempt + 1,
                    latency_ms=latency_ms,
                    request_id=request_id,
                )

                # TMS-4: 429 does not count as a failure attempt
                if resp.status_code == 429:
                    rate_limit_waits += 1
                    if rate_limit_waits > 10:
                        raise TMSUnavailableError("Too many 429 responses")
                    retry_after_raw = resp.headers.get("Retry-After", "1")
                    try:
                        retry_after = max(0.0, float(retry_after_raw))
                    except ValueError:
                        retry_after = 1.0
                    self.total_retries += 1
                    await self._sleep(retry_after)
                    continue

                # TMS-5: Retry 5xx
                if resp.status_code >= 500:
                    attempt += 1
                    if not retry_transient or attempt >= self.max_attempts:
                        raise TMSUnavailableError(
                            f"TMS returned {resp.status_code} after {attempt} attempts"
                        )
                    self.total_retries += 1
                    await self._backoff(attempt, start_deadline)
                    continue

                # Non-429 4xx: do not retry
                if 400 <= resp.status_code < 500:
                    try:
                        err_body = resp.json()
                    except Exception:
                        err_body = resp.text
                    err_obj = err_body.get("error", {}) if isinstance(err_body, dict) else {}
                    raise TMSClientError(
                        status_code=resp.status_code,
                        code=err_obj.get("code") if isinstance(err_obj, dict) else None,
                        message=(
                            err_obj.get("message", "")
                            if isinstance(err_obj, dict)
                            else str(err_body)
                        ),
                        body=err_body,
                    )

                return resp.json()
        finally:
            if owns_client:
                await client.aclose()

    async def _backoff(self, attempt: int, start_deadline: float) -> None:
        base = 0.5 * (2 ** (attempt - 1))
        delay = base + self._jitter(0.0, base * 0.25)
        remaining = self.deadline_sec - (self._clock() - start_deadline)
        if remaining <= 0:
            raise TMSUnavailableError("TMS retry deadline exceeded")
        await self._sleep(min(delay, remaining))

    async def get_ndr_page(
        self,
        *,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
    ) -> dict[str, Any]:
        """Fetch one page of NDRs using polling priority and circuit breaker."""
        if self.poll_breaker.is_open():
            raise TMSCircuitOpenError("Polling circuit breaker is open")
        try:
            data = await self._request(
                "GET",
                "/v1/ndr",
                path_template="/v1/ndr",
                priority=PRIORITY_POLL,
                params={"status": status, "page": page, "per_page": per_page},
            )
            self.poll_breaker.record_success()
            return data
        except (TMSUnavailableError, TMSClientError):
            self.poll_breaker.record_failure()
            raise

    async def get_ndr_by_awb(self, awb: str) -> dict[str, Any] | None:
        """Fetch single NDR by AWB (returns None if data list is empty)."""
        res = await self._request(
            "GET",
            "/v1/ndr",
            path_template="/v1/ndr",
            priority=PRIORITY_CONVERSATION,
            params={"awb": awb},
        )
        items = res.get("data", [])
        return items[0] if items else None

    async def get_shipment(
        self,
        awb: str,
        *,
        priority: int = PRIORITY_CONVERSATION,
        turn_id: str | None = None,
    ) -> dict[str, Any]:
        """Fetch shipment details, optionally cached for a single conversation turn."""
        if turn_id is not None and (turn_id, awb) in self._shipment_cache:
            return self._shipment_cache[(turn_id, awb)]
        data = await self._request(
            "GET",
            f"/v1/shipments/{awb}",
            path_template="/v1/shipments/{awb}",
            priority=priority,
        )
        if turn_id is not None:
            self._shipment_cache[(turn_id, awb)] = data
        return data

    def invalidate_shipment(self, awb: str) -> None:
        """Invalidate any cached shipment reads for an AWB."""
        keys = [k for k in self._shipment_cache if k[1] == awb]
        for k in keys:
            del self._shipment_cache[k]

    async def get_pincode(
        self,
        pincode: str,
        *,
        priority: int = PRIORITY_CONVERSATION,
    ) -> dict[str, Any]:
        """Check pincode serviceability with 24h TTL cache (TMS-8)."""
        now = self._clock()
        cached = self._pincode_cache.get(pincode)
        if cached is not None and now < cached.expires_at:
            return cached.value
        data = await self._request(
            "GET",
            f"/v1/pincodes/{pincode}",
            path_template="/v1/pincodes/{pincode}",
            priority=priority,
        )
        self._pincode_cache[pincode] = _CacheEntry(value=data, expires_at=now + 86400.0)
        return data

    async def register_webhook(self, url: str) -> dict[str, Any]:
        """Register webhook URL with TMS."""
        return await self._request(
            "POST",
            "/v1/webhooks",
            path_template="/v1/webhooks",
            priority=PRIORITY_CONVERSATION,
            json_body={"url": url},
        )

    async def post_reattempt(
        self,
        awb: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        """POST /v1/shipments/{awb}/reattempt (single attempt; WB-6 handles retry/verify)."""
        res = await self._request(
            "POST",
            f"/v1/shipments/{awb}/reattempt",
            path_template="/v1/shipments/{awb}/reattempt",
            priority=PRIORITY_WRITE,
            json_body=payload,
            headers={"Idempotency-Key": idempotency_key},
            retry_transient=False,
        )
        self.invalidate_shipment(awb)
        return res

    async def post_address(
        self,
        awb: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        """POST /v1/shipments/{awb}/address (single attempt; WB-6 handles retry/verify)."""
        res = await self._request(
            "POST",
            f"/v1/shipments/{awb}/address",
            path_template="/v1/shipments/{awb}/address",
            priority=PRIORITY_WRITE,
            json_body=payload,
            headers={"Idempotency-Key": idempotency_key},
            retry_transient=False,
        )
        self.invalidate_shipment(awb)
        return res

    async def post_payment_mode(
        self,
        awb: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        """POST /v1/shipments/{awb}/payment-mode (single attempt; WB-6 handles retry/verify)."""
        res = await self._request(
            "POST",
            f"/v1/shipments/{awb}/payment-mode",
            path_template="/v1/shipments/{awb}/payment-mode",
            priority=PRIORITY_WRITE,
            json_body=payload,
            headers={"Idempotency-Key": idempotency_key},
            retry_transient=False,
        )
        self.invalidate_shipment(awb)
        return res

    async def post_rto(
        self,
        awb: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        """POST /v1/shipments/{awb}/rto (single attempt; WB-6 handles retry/verify)."""
        res = await self._request(
            "POST",
            f"/v1/shipments/{awb}/rto",
            path_template="/v1/shipments/{awb}/rto",
            priority=PRIORITY_WRITE,
            json_body=payload,
            headers={"Idempotency-Key": idempotency_key},
            retry_transient=False,
        )
        self.invalidate_shipment(awb)
        return res

    async def post_opt_out(
        self,
        awb: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        """POST /v1/shipments/{awb}/opt-out (single attempt; WB-6 handles retry/verify)."""
        res = await self._request(
            "POST",
            f"/v1/shipments/{awb}/opt-out",
            path_template="/v1/shipments/{awb}/opt-out",
            priority=PRIORITY_WRITE,
            json_body=payload,
            headers={"Idempotency-Key": idempotency_key},
            retry_transient=False,
        )
        self.invalidate_shipment(awb)
        return res
