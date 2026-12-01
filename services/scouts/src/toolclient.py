"""Scouts never touch the internet directly: every request goes through M5 POST /fetch."""

from typing import Any

import httpx


class SourceError(Exception):
    pass


class BudgetExceeded(SourceError):
    def __init__(self, body: dict):
        super().__init__(f"budget exceeded: {body}")
        self.body = body


class ToolClient:
    def __init__(self, tools_url: str, client: httpx.AsyncClient | None = None, run_id: str | None = None,
                 agent: str = "scout"):
        self.base = tools_url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=120)
        self.run_id = run_id
        self.agent = agent

    async def get_json(self, url: str, params: dict | None = None) -> Any:
        return await self._call({"url": url, "params": params or {}})

    async def post_json(self, url: str, body: dict) -> Any:
        return await self._call({"url": url, "method": "POST", "json_body": body})

    async def _call(self, payload: dict) -> Any:
        payload = {**payload, "run_id": self.run_id, "agent": self.agent, "purpose": "scout"}
        try:
            r = await self.client.post(f"{self.base}/fetch", json=payload)
        except httpx.HTTPError as e:
            raise SourceError(f"tool layer unreachable: {e}") from e
        if r.status_code == 402:
            raise BudgetExceeded(r.json())
        if r.status_code != 200:
            raise SourceError(f"tool layer {r.status_code}: {r.text[:200]}")
        body = r.json()
        if body["status"] >= 400:
            raise SourceError(f"{body['domain']} returned HTTP {body['status']}")
        return body["data"] if body["data"] is not None else body["text"]
