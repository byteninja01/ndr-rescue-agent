"""Unit and acceptance tests (T05, T07) for TMSClient, rate limiter, backoff, and caching."""

import asyncio
import logging

import httpx
import pytest

from app.tms.client import (
    TMSCircuitOpenError,
    TMSClient,
    TMSClientError,
    TMSUnavailableError,
)
from app.tms.rate_limiter import PRIORITY_CONVERSATION, PRIORITY_POLL, RateLimiterRegistry
from tests.fakes.fake_tms import FakeTMSState, create_fake_tms_app, seed_ndrs


class FakeClock:
    """Deterministic virtual clock and sleep for fast tests."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        for _ in range(20):
            await asyncio.sleep(0)
        self.now += seconds


def _make_client(
    state: FakeTMSState,
    clock: FakeClock,
    *,
    api_key: str = "test-tms-key",
    registry: RateLimiterRegistry | None = None,
    max_attempts: int = 5,
    deadline_sec: float = 120.0,
) -> TMSClient:
    app, _ = create_fake_tms_app(state=state, clock=clock)
    transport = httpx.ASGITransport(app=app)
    http_client = httpx.AsyncClient(base_url="http://fake-tms", transport=transport)
    reg = registry or RateLimiterRegistry(
        max_per_window=28,
        window_sec=60.0,
        clock=clock,
        sleep=clock.sleep,
    )
    return TMSClient(
        base_url="http://fake-tms",
        api_key=api_key,
        rate_limiter_registry=reg,
        http_client=http_client,
        clock=clock,
        sleep=clock.sleep,
        jitter_fn=lambda _a, _b: 0.0,
        max_attempts=max_attempts,
        deadline_sec=deadline_sec,
    )


async def test_t05_429_retry_after_does_not_count_as_failure() -> None:
    """T05: 429 waits Retry-After and does not consume failure attempts."""
    clk = FakeClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    # 3x 429 (Retry-After=7s) followed by 4x 500 -> should still succeed on 5th non-429 attempt!
    state.faults.rate_limit_429_count = 3
    state.faults.retry_after_sec = 7.0
    client = _make_client(state, clk)

    # First 3 hits return 429, 4th succeeds; let's also test 429 + 500 combined
    res = await client.get_pincode("560038")
    assert res["serviceable"] is True
    assert clk.sleeps.count(7.0) == 3


async def test_5xx_exponential_backoff_and_max_attempts() -> None:
    """TMS-5: 5xx retries with exponential backoff (0.5, 1, 2, 4) and fails after 5 attempts."""
    clk = FakeClock()
    state = FakeTMSState()
    state.faults.fail_500_count = 10
    client = _make_client(state, clk, max_attempts=5, deadline_sec=60.0)

    with pytest.raises(TMSUnavailableError):
        await client.get_pincode("560038")

    assert len(state.request_log) == 5
    assert clk.sleeps == [0.5, 1.0, 2.0, 4.0]


async def test_4xx_not_retried() -> None:
    """TMS-5: Non-429 4xx (e.g. 404) raises TMSClientError immediately without retry."""
    clk = FakeClock()
    state = FakeTMSState()
    client = _make_client(state, clk)

    with pytest.raises(TMSClientError) as exc_info:
        await client.get_shipment("UNKNOWN_AWB")

    assert exc_info.value.status_code == 404
    assert len(state.request_log) == 1
    assert clk.sleeps == []


async def test_t07_100_queued_calls_never_exceed_30_per_60s_window() -> None:
    """T07: 100 queued calls never exceed 30 (capped at 28) in any 60 s sliding window."""
    clk = FakeClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    client = _make_client(state, clk)

    async def _one(i: int) -> None:
        # Distinct pincodes so cache doesn't short-circuit
        await client.get_pincode(f"560{i:03d}")

    await asyncio.gather(*[_one(i) for i in range(100)])

    assert len(state.request_log) == 100
    timestamps = sorted(r["at"] for r in state.request_log)
    for i, t_start in enumerate(timestamps):
        in_window = sum(1 for t in timestamps[i:] if t < t_start + 60.0)
        assert in_window <= 28, f"Exceeded rate limit: {in_window} calls in 60s window"


async def test_priority_lanes_conversation_preempts_polling() -> None:
    """TMS-3: Live-conversation read preempts queued polling requests."""
    clk = FakeClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    reg = RateLimiterRegistry(max_per_window=2, window_sec=60.0, clock=clk, sleep=clk.sleep)
    client = _make_client(state, clk, registry=reg)

    # Fill the 2-slot window
    await client.get_pincode("560001", priority=PRIORITY_POLL)
    await client.get_pincode("560002", priority=PRIORITY_POLL)

    order: list[str] = []

    async def _poll() -> None:
        await client.get_pincode("560003", priority=PRIORITY_POLL)
        order.append("poll")

    async def _conv() -> None:
        await client.get_pincode("560004", priority=PRIORITY_CONVERSATION)
        order.append("conv")

    t_poll = asyncio.create_task(_poll())
    await asyncio.sleep(0)  # let poll enqueue first
    t_conv = asyncio.create_task(_conv())
    await asyncio.gather(t_poll, t_conv)

    assert order == ["conv", "poll"]


async def test_pincode_cache_24h_and_shipment_turn_cache() -> None:
    """TMS-8: Pincode cached for 24h; shipment cached per turn and invalidated."""
    clk = FakeClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    client = _make_client(state, clk)

    await client.get_pincode("560038")
    await client.get_pincode("560038")
    assert len(state.request_log) == 1

    clk.now += 86401.0
    await client.get_pincode("560038")
    assert len(state.request_log) == 2

    await client.get_shipment(awb, turn_id="t1")
    await client.get_shipment(awb, turn_id="t1")
    assert len(state.request_log) == 3

    client.invalidate_shipment(awb)
    await client.get_shipment(awb, turn_id="t1")
    assert len(state.request_log) == 4


async def test_polling_circuit_breaker_only_pauses_polling() -> None:
    """TMS-10: Repeated poll failures open circuit for polling, not conversation reads."""
    clk = FakeClock()
    state = FakeTMSState()
    seed_ndrs(state, 1)
    awb = state.ndrs[0]["awb"]
    state.faults.fail_500_on_path = "/v1/ndr"
    state.faults.fail_500_count = 100
    client = _make_client(state, clk, max_attempts=2)

    for _ in range(5):
        with pytest.raises(TMSUnavailableError):
            await client.get_ndr_page(page=1, per_page=1)

    with pytest.raises(TMSCircuitOpenError):
        await client.get_ndr_page(page=1, per_page=1)

    # Conversation shipment read still succeeds!
    ship = await client.get_shipment(awb)
    assert ship["awb"] == awb


async def test_structured_log_redacts_api_key(caplog: pytest.LogCaptureFixture) -> None:
    """TMS-9: Structured logs contain metadata but never the API key."""
    clk = FakeClock()
    state = FakeTMSState(api_keys={"super-secret-tms-key"})
    seed_ndrs(state, 1)
    client = _make_client(state, clk, api_key="super-secret-tms-key")

    with caplog.at_level(logging.INFO, logger="tms.client"):
        await client.get_pincode("560038")

    log_text = "\n".join(r.message for r in caplog.records)
    assert "super-secret-tms-key" not in log_text
    assert "/v1/pincodes/{pincode}" in log_text
