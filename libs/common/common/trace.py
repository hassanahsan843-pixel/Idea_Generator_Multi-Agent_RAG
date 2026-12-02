"""Trace client: every agent step writes a Guide 2.3 trace record to stdout and to M13 (fire-and-forget)."""

import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime
from typing import Any, Literal

import httpx

from .schemas import TraceRecord

_tasks: set[asyncio.Task] = set()


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


class Tracer:
    """One per run. Hands out step ids so the trace forms a tree (`parent_step`)."""

    def __init__(self, run_id: str, agentops_url: str | None = None, sink: list[dict] | None = None, listener=None):
        self.run_id = run_id
        self.url = agentops_url if agentops_url is not None else os.getenv("AGENTOPS_URL")
        self.sink = sink  # tests read records from here
        self.listener = listener  # called with every record (the orchestrator feeds its live event stream)
        self._step = 0

    def next_step(self) -> int:
        self._step += 1
        return self._step

    def emit(
        self,
        agent: str,
        kind: Literal["tool_call", "llm_call", "decision"] = "decision",
        parent_step: int | None = None,
        **fields: Any,
    ) -> int:
        """Write one record and return its step id."""
        step = self.next_step()
        rec = TraceRecord(
            run_id=self.run_id, step_id=step, parent_step=parent_step, agent=agent, kind=kind, ts=now_iso(), **fields
        ).model_dump(mode="json")  # type: ignore[arg-type]
        if self.sink is not None:
            self.sink.append(rec)
        if self.listener:
            self.listener(rec)
        sys.stdout.write(json.dumps(rec, default=str) + "\n")
        sys.stdout.flush()
        if self.url:
            try:
                t = asyncio.get_running_loop().create_task(_post(self.url, rec))
                _tasks.add(t)
                t.add_done_callback(_tasks.discard)
            except RuntimeError:
                pass
        return step

    class _Timer:
        def __init__(self) -> None:
            self.t0 = time.perf_counter()

        def ms(self) -> int:
            return int((time.perf_counter() - self.t0) * 1000)

    def timer(self) -> "Tracer._Timer":
        return Tracer._Timer()


async def _post(url: str, record: dict[str, Any]) -> None:
    try:
        async with httpx.AsyncClient(timeout=1.5) as c:
            await c.post(f"{url.rstrip('/')}/trace", json=record)
    except Exception:
        pass  # tracing must never break a request
