"""Tiny key-value store: Redis when REDIS_URL is set, otherwise in-process memory (dev/tests)."""

import json
import time
from typing import Any


class MemoryStore:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float | None, str]] = {}

    def _alive(self, key: str) -> bool:
        item = self._data.get(key)
        if item is None:
            return False
        exp = item[0]
        if exp is not None and exp < time.time():
            del self._data[key]
            return False
        return True

    async def get(self, key: str) -> Any | None:
        return json.loads(self._data[key][1]) if self._alive(key) else None

    async def set(self, key: str, value: Any, ttl_s: int | None = None) -> None:
        self._data[key] = (time.time() + ttl_s if ttl_s else None, json.dumps(value))

    async def incrbyfloat(self, key: str, amount: float, ttl_s: int | None = None) -> float:
        cur = float(await self.get(key) or 0.0) + amount
        await self.set(key, cur, ttl_s)
        return cur

    async def ping(self) -> bool:
        return True


class RedisStore:
    def __init__(self, url: str) -> None:
        import redis.asyncio as redis

        self._r = redis.from_url(url, decode_responses=True)

    async def get(self, key: str) -> Any | None:
        raw = await self._r.get(key)
        return json.loads(raw) if raw is not None else None

    async def set(self, key: str, value: Any, ttl_s: int | None = None) -> None:
        await self._r.set(key, json.dumps(value), ex=ttl_s)

    async def incrbyfloat(self, key: str, amount: float, ttl_s: int | None = None) -> float:
        val = float(await self._r.incrbyfloat(key, amount))
        if ttl_s:
            await self._r.expire(key, ttl_s)
        return val

    async def ping(self) -> bool:
        return bool(await self._r.ping())


def make_store(redis_url: str | None):
    return RedisStore(redis_url) if redis_url else MemoryStore()
