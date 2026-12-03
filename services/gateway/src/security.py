"""JWT login tokens and a Redis fixed-window rate limit (shared by every gateway replica)."""

import time
from datetime import UTC, datetime, timedelta

import jwt

ALGORITHM = "HS256"


class Tokens:
    def __init__(self, secret: str, ttl_hours: int = 12):
        if len(secret) < 16:
            raise RuntimeError("JWT_SECRET must be set and at least 16 characters long")
        self.secret, self.ttl = secret, timedelta(hours=ttl_hours)

    def issue(self, user_id: str) -> str:
        now = datetime.now(UTC)
        return jwt.encode({"sub": user_id, "iat": now, "exp": now + self.ttl}, self.secret, algorithm=ALGORITHM)

    def verify(self, token: str) -> str | None:
        try:
            return jwt.decode(token, self.secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})["sub"]
        except jwt.PyJWTError:
            return None


class RateLimiter:
    def __init__(self, redis, window_s: int = 60):
        self.r, self.window = redis, window_s

    def hit(self, key: str, limit: int, now: float | None = None) -> int:
        """Count one request. Returns 0 if allowed, else the seconds until the window resets."""
        now = time.time() if now is None else now
        bucket = int(now // self.window)
        name = f"rl:{key}:{bucket}"
        n = self.r.incr(name)
        if n == 1:
            self.r.expire(name, self.window * 2)
        return 0 if n <= limit else int((bucket + 1) * self.window - now) + 1
