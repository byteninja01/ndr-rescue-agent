"""Per-API-key sliding-window rate limiter with priority lanes (TMS-2, TMS-3)."""

import asyncio
import heapq
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

PRIORITY_WRITE = 1
PRIORITY_CONVERSATION = 2
PRIORITY_POLL = 3


@dataclass(order=True)
class _Waiter:
    priority: int
    seq: int
    future: asyncio.Future[None] = field(compare=False)


class KeyRateLimiter:
    """Enforces at most `max_per_window` requests in any `window_sec` window, with priority lanes."""

    def __init__(
        self,
        max_per_window: int = 28,
        window_sec: float = 60.0,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.max_per_window = max_per_window
        self.window_sec = window_sec
        self._clock = clock or time.monotonic
        self._sleep = sleep or asyncio.sleep
        self._timestamps: deque[float] = deque()
        self._waiters: list[_Waiter] = []
        self._seq = 0
        self._pump_task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_sec
        while self._timestamps and self._timestamps[0] <= cutoff:
            self._timestamps.popleft()

    async def acquire(self, priority: int = PRIORITY_CONVERSATION) -> None:
        """Wait until a rate-limit slot is available, respecting priority order."""
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[None] = loop.create_future()

        async with self._lock:
            now = self._clock()
            self._prune(now)
            if not self._waiters and len(self._timestamps) < self.max_per_window:
                self._timestamps.append(now)
                return

            self._seq += 1
            heapq.heappush(self._waiters, _Waiter(priority=priority, seq=self._seq, future=fut))
            if self._pump_task is None or self._pump_task.done():
                self._pump_task = loop.create_task(self._pump())

        await fut

    async def _pump(self) -> None:
        while True:
            wait_sec = 0.0
            async with self._lock:
                # Drop cancelled waiters
                while self._waiters and self._waiters[0].future.cancelled():
                    heapq.heappop(self._waiters)
                if not self._waiters:
                    return

                now = self._clock()
                self._prune(now)
                while self._waiters and len(self._timestamps) < self.max_per_window:
                    waiter = heapq.heappop(self._waiters)
                    if not waiter.future.done():
                        self._timestamps.append(now)
                        waiter.future.set_result(None)

                if not self._waiters:
                    return

                oldest = self._timestamps[0]
                wait_sec = max(0.001, (oldest + self.window_sec) - now + 1e-6)

            await self._sleep(wait_sec)


class RateLimiterRegistry:
    """Shared per-API-key rate limiters across all tasks in the process."""

    def __init__(
        self,
        max_per_window: int = 28,
        window_sec: float = 60.0,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.max_per_window = max_per_window
        self.window_sec = window_sec
        self._clock = clock
        self._sleep = sleep
        self._limiters: dict[str, KeyRateLimiter] = {}

    def for_key(self, api_key: str) -> KeyRateLimiter:
        """Return the shared KeyRateLimiter for the given API key."""
        limiter = self._limiters.get(api_key)
        if limiter is None:
            limiter = KeyRateLimiter(
                max_per_window=self.max_per_window,
                window_sec=self.window_sec,
                clock=self._clock,
                sleep=self._sleep,
            )
            self._limiters[api_key] = limiter
        return limiter
