"""Clients for the services the debate reads: analyst (gaps, niches), KB (search), critic (claim check)."""

from __future__ import annotations

import httpx


class Services:
    def __init__(
        self,
        analyst_url: str,
        kb_url: str,
        critic_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 20.0,
    ):
        self.analyst, self.kb, self.critic = analyst_url.rstrip("/"), kb_url.rstrip("/"), critic_url.rstrip("/")
        self.http = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def gaps(self, limit: int = 20) -> list[dict]:
        r = await self.http.get(f"{self.analyst}/gaps", params={"limit": limit})
        r.raise_for_status()
        return r.json().get("gaps", [])

    async def match_niches(self, text: str, interests: list[str]) -> list[dict]:
        try:
            r = await self.http.post(
                f"{self.analyst}/niches/match", json={"text": text, "interests": interests, "k": 5}
            )
            r.raise_for_status()
            return r.json().get("matches", [])
        except httpx.HTTPError:
            return []  # niche matching only narrows the gaps; the debate can still run on all gaps

    async def search(self, query: str, kinds: list[str], k: int, run_id: str) -> list[dict]:
        body = {"query": query[:900], "k": k, "mode": "hybrid_rerank", "filters": {"kinds": kinds}, "run_id": run_id}
        try:
            r = await self.http.post(f"{self.kb}/search", json=body)
            r.raise_for_status()
            return r.json().get("items", [])
        except httpx.HTTPError:
            return []

    async def evidence_exists(self, ids: list[str]) -> set[str]:
        """Which of these evidence ids are real KB chunks."""
        if not ids:
            return set()
        try:
            r = await self.http.post(f"{self.kb}/evidence/batch", json={"ids": ids[:200]})
            r.raise_for_status()
            data = r.json()
            items = data.get("items", data) if isinstance(data, dict) else data
            return {i["evidence_id"] for i in items}
        except (httpx.HTTPError, KeyError, TypeError):
            return set()

    async def check(self, claims: list[dict], run_id: str) -> dict[str, dict]:
        """M12 /check: claim_id -> result. If the critic is unreachable nothing is accepted (fail closed)."""
        try:
            r = await self.http.post(
                f"{self.critic}/check", json={"claims": claims, "run_id": run_id, "use_llm": False}
            )
            r.raise_for_status()
            return {x["claim_id"]: x for x in r.json()["results"]}
        except (httpx.HTTPError, KeyError):
            return {}
