"""Minimal trace emitter (Guide §2.3 trace record).

Writes JSON lines to stdout and, if AGENTOPS_URL is set, posts them to M13 in the background.
TODO: switch to the shared trace client in libs/common once M13 publishes it.
"""

import asyncio
import json
import sys
from datetime import UTC, datetime
from typing import Any

import httpx

_tasks: set[asyncio.Task] = set()


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


async def _post(url: str, record: dict[str, Any]) -> None:
    try:
        async with httpx.AsyncClient(timeout=1.0) as c:
            await c.post(f"{url.rstrip('/')}/trace", json=record)
    except Exception:
        pass  # tracing must never break the request


def emit(agentops_url: str | None, **fields: Any) -> dict[str, Any]:
    record = {
        "run_id": None,
        "step_id": None,
        "parent_step": None,
        "agent": "tool_layer",
        "kind": "tool_call",
        "tool": None,
        "input": None,
        "output": None,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd": 0.0,
        "latency_ms": 0,
        "retries": 0,
        "model": None,
        "cache_hit": False,
        "error": None,
        "ts": now_iso(),
    }
    record.update(fields)
    sys.stdout.write(json.dumps(record, default=str) + "\n")
    sys.stdout.flush()
    if agentops_url:
        try:
            t = asyncio.get_running_loop().create_task(_post(agentops_url, record))
            _tasks.add(t)
            t.add_done_callback(_tasks.discard)
        except RuntimeError:
            pass
    return record
