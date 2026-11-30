"""robots.txt check (RFC 9309) for `web` domains, cached per host."""

import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

# fetch(url) -> (status_code, text); raises on network error
FetchFn = Callable[[str], Awaitable[tuple[int, str]]]


class RobotsChecker:
    def __init__(self, fetch: FetchFn, user_agent: str, ttl_s: int = 86400):
        self._fetch = fetch
        self._ua = user_agent
        self._ttl = ttl_s
        self._cache: dict[str, tuple[float, RobotFileParser]] = {}

    async def _parser_for(self, scheme: str, host: str) -> RobotFileParser:
        hit = self._cache.get(host)
        if hit and hit[0] > time.time():
            return hit[1]
        rp = RobotFileParser()
        try:
            status, text = await self._fetch(f"{scheme}://{host}/robots.txt")
            if 200 <= status < 300:
                rp.parse(text.splitlines())
            elif 400 <= status < 500:
                rp.allow_all = True  # RFC 9309 §2.3.1.3: unavailable -> may crawl
            else:
                rp.disallow_all = True  # unreachable (5xx) -> assume complete disallow
        except Exception:
            rp.disallow_all = True
        self._cache[host] = (time.time() + self._ttl, rp)
        return rp

    async def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        rp = await self._parser_for(parts.scheme, parts.netloc)
        return rp.can_fetch(self._ua, url)
