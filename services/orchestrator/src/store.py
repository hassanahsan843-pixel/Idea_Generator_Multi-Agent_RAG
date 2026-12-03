"""Run state in Redis: the whole run as JSON (so a restart can resume it) and an event list the live view reads."""

import json
from typing import Any

TTL = 7 * 24 * 3600


class RunStore:
    def __init__(self, redis):
        self.r = redis

    def save(self, run: dict[str, Any]) -> None:
        self.r.set(f"run:{run['id']}", json.dumps(run, default=str), ex=TTL)

    def load(self, run_id: str) -> dict[str, Any] | None:
        raw = self.r.get(f"run:{run_id}")
        return json.loads(raw) if raw else None

    def event(self, run_id: str, type_: str, **data: Any) -> None:
        """Append to the run's event list (the SSE endpoint reads it by index) and publish for other listeners."""
        msg = json.dumps({"type": type_, **data}, default=str)
        self.r.rpush(f"events:{run_id}", msg)
        self.r.expire(f"events:{run_id}", TTL)
        self.r.publish(f"run:{run_id}", msg)

    def events(self, run_id: str, start: int = 0) -> list[dict[str, Any]]:
        return [json.loads(x) for x in self.r.lrange(f"events:{run_id}", start, -1)]
