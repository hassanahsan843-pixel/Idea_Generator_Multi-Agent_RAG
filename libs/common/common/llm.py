"""Hosted-LLM client. Agents never call a provider directly: everything goes through M5 POST /llm (handoff rule 1)."""

import json
import os
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError


class BudgetExceeded(Exception):
    """M5 answered 402: the run is over a budget. M3 must stop and ask the user (U4)."""

    def __init__(self, kind: str, spent: float, limit: float):
        super().__init__(f"{kind} budget exceeded: {spent} > {limit}")
        self.kind, self.spent, self.limit = kind, spent, limit


class LLMError(Exception):
    pass


class InvalidModelOutput(LLMError):
    """The model did not return JSON that matches the schema, even after the retry."""


@dataclass
class LLMResult:
    content: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    cache_hit: bool


class LLMClient:
    def __init__(
        self, tools_url: str | None = None, timeout: float = 30.0, transport: httpx.AsyncBaseTransport | None = None
    ):
        self.tools_url = (tools_url or os.getenv("TOOLS_URL") or "http://tools:8000").rstrip("/")
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        run_id: str,
        agent: str,
        json_mode: bool = True,
        temperature: float = 0.0,
        max_tokens: int = 600,
    ) -> LLMResult:
        body = {
            "messages": messages,
            "temperature": temperature,
            "json_mode": json_mode,
            "max_tokens": max_tokens,
            "run_id": run_id,
            "agent": agent,
        }
        r = await self._client.post(f"{self.tools_url}/llm", json=body)
        if r.status_code == 402:
            d = r.json()
            raise BudgetExceeded(d.get("kind", "?"), d.get("spent", 0), d.get("limit", 0))
        if r.status_code >= 400:
            raise LLMError(f"/llm answered {r.status_code}: {r.text[:200]}")
        d = r.json()
        return LLMResult(
            content=d["content"],
            model=d.get("model", ""),
            tokens_in=d.get("tokens_in", 0),
            tokens_out=d.get("tokens_out", 0),
            cost_usd=d.get("cost_usd", 0.0),
            latency_ms=d.get("latency_ms", 0),
            cache_hit=d.get("cache_hit", False),
        )

    async def chat_json(
        self,
        messages: list[dict[str, str]],
        schema: type[BaseModel],
        *,
        run_id: str,
        agent: str,
        max_tokens: int = 600,
        retries: int = 1,
    ) -> tuple[BaseModel, LLMResult]:
        """Ask for JSON, validate it against `schema`, retry once with the error, then give up (Guide 6.2)."""
        msgs = list(messages)
        last: Exception | None = None
        for _ in range(retries + 1):
            res = await self.chat(msgs, run_id=run_id, agent=agent, json_mode=True, max_tokens=max_tokens)
            try:
                return schema.model_validate(parse_json(res.content)), res
            except (ValueError, ValidationError) as e:
                last = e
                msgs = [
                    *messages,
                    {"role": "assistant", "content": res.content[:1500]},
                    {"role": "user", "content": f"That was not valid. Reply with JSON only. Error: {str(e)[:300]}"},
                ]
        raise InvalidModelOutput(str(last))


def parse_json(text: str) -> Any:
    """Parse a JSON object even if the model wrapped it in a code fence or added a sentence around it."""
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[4:] if t.lower().startswith("json") else t
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a != -1 and b > a:
            return json.loads(t[a : b + 1])
        raise
