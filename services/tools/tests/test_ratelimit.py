import asyncio

import pytest

from src.ratelimit import RateLimited, TokenBucket


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.t += s


def test_bucket_allows_burst_then_waits():
    clock = FakeClock()
    b = TokenBucket(rate_per_sec=2.0, burst=2, clock=clock, sleep=clock.sleep)

    async def run():
        waits = [await b.acquire(10) for _ in range(4)]
        return waits

    waits = asyncio.run(run())
    assert waits[:2] == [0.0, 0.0]
    assert waits[2] == pytest.approx(0.5)
    assert clock.t == pytest.approx(1.0)


def test_bucket_refuses_when_wait_too_long():
    clock = FakeClock()
    b = TokenBucket(rate_per_sec=0.1, burst=1, clock=clock, sleep=clock.sleep)

    async def run():
        await b.acquire(1)
        await b.acquire(1)

    with pytest.raises(RateLimited):
        asyncio.run(run())
