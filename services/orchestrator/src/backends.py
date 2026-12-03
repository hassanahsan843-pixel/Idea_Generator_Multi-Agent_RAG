"""Calls to other modules: timeouts, retries with back-off, budget steps and a trace record for each call.

Every call is recorded in full (input and output) so `python -m src.replay` can re-run a stored run from the trace.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from common.budget import RunBudget
from common.llm import BudgetExceeded
from common.trace import Tracer

NAMES = ("profile", "validators", "verdict", "critic", "ideation", "agentops", "tools", "scouts")


class BackendError(Exception):
    def __init__(self, name: str, detail: str, status: int | None = None):
        super().__init__(f"{name}: {detail}")
        self.name, self.detail, self.status = name, detail, status


class Backends:
    def __init__(
        self,
        urls: dict[str, str],
        timeout_s: float = 30,
        attempts: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff_s: float = 0.3,
    ):
        self.urls = {k: v.rstrip("/") for k, v in urls.items()}
        self.timeout_s, self.attempts, self.backoff_s = timeout_s, attempts, backoff_s
        self.http = httpx.AsyncClient(timeout=timeout_s, transport=transport)

    async def call(
        self,
        name: str,
        method: str,
        path: str,
        *,
        tracer: Tracer | None = None,
        budget: RunBudget | None = None,
        parent: int | None = None,
        json: Any = None,
        params: dict | None = None,
        agent: str = "orchestrator",
        timeout_s: float | None = None,
        record: bool = True,
    ) -> Any:
        """Returns the JSON body. 402 -> BudgetExceeded (never retried). 5xx/timeouts are retried, then BackendError."""
        if budget is not None:
            budget.spend(steps=1)
            budget.check()
        last = ""
        for n in range(self.attempts):
            t = tracer.timer() if tracer else None
            try:
                r = await self.http.request(
                    method,
                    f"{self.urls[name]}{path}",
                    json=json,
                    params=params,
                    headers={} if record else {"x-bookkeeping": "1"},
                    timeout=timeout_s or self.timeout_s,
                )
            except (httpx.HTTPError, TimeoutError) as e:
                last = f"{type(e).__name__}: {str(e)[:120]}"
                status = None
            else:
                status = r.status_code
                if status == 402:
                    d = r.json()
                    raise BudgetExceeded(d.get("kind", "?"), d.get("spent", 0), d.get("limit", 0))
                if status < 500:
                    body = r.json() if r.content else None
                    if tracer and record:
                        tracer.emit(
                            agent,
                            "tool_call",
                            parent,
                            tool=f"{name}:{method} {path}",
                            input=json if json is not None else params,
                            output=body,
                            latency_ms=t.ms() if t else 0,
                            retries=n,
                            error=None if status < 400 else f"HTTP {status}",
                        )
                    if status >= 400:
                        raise BackendError(name, f"HTTP {status}: {str(body)[:200]}", status)
                    return body
                last = f"HTTP {status}"
            if tracer:
                tracer.emit(
                    agent,
                    "tool_call",
                    parent,
                    tool=f"{name}:{method} {path}",
                    error=last,
                    retries=n,
                    latency_ms=t.ms() if t else 0,
                )
            if n + 1 < self.attempts:
                await asyncio.sleep(self.backoff_s * 2**n)
        raise BackendError(name, f"failed after {self.attempts} attempts ({last})", status)
