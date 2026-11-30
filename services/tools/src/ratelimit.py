import asyncio
import time


class RateLimited(Exception):
    pass


class TokenBucket:
    """Async token bucket. One per domain, so one slow source never blocks another."""

    def __init__(self, rate_per_sec: float, burst: int, clock=time.monotonic, sleep=asyncio.sleep):
        self.rate = rate_per_sec
        self.capacity = max(1, burst)
        self.tokens = float(self.capacity)
        self.updated = clock()
        self._clock = clock
        self._sleep = sleep
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = self._clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
        self.updated = now

    async def acquire(self, max_wait_s: float) -> float:
        """Take one token, waiting if needed. Returns seconds waited. Raises RateLimited."""
        waited = 0.0
        async with self._lock:
            while True:
                self._refill()
                if self.tokens >= 1:
                    self.tokens -= 1
                    return waited
                need = (1 - self.tokens) / self.rate
                if waited + need > max_wait_s:
                    raise RateLimited(f"would wait {waited + need:.1f}s > {max_wait_s}s")
                await self._sleep(need)
                waited += need


class RateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, TokenBucket] = {}

    def bucket(self, key: str, rate: float, burst: int) -> TokenBucket:
        b = self._buckets.get(key)
        if b is None or b.rate != rate:
            b = TokenBucket(rate, burst)
            self._buckets[key] = b
        return b
