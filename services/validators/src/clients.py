"""HTTP clients for the services M9 uses: KB (search, stats), critic (data fence), scoring model (M10 or hosted)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
from prometheus_client import Counter

from common.llm import BudgetExceeded, InvalidModelOutput, LLMClient, LLMError
from common.rubrics import load_rubric
from common.scoring import ScoreOutput, ScoreRequest, local_wrap, system_prompt, user_prompt
from common.trace import Tracer

FALLBACKS = Counter("scorer_fallbacks_total", "Scores that fell back from M10 to the hosted model", ["reason"])
INVALID = Counter("scorer_invalid_json_total", "Scorer replies that failed schema validation", ["backend"])
ABSTAINED = Counter("scorer_abstentions_total", "Scores where the scorer abstained", ["dimension"])
KB_FAILURES = Counter("validators_kb_failures_total", "KB calls that failed after retries", ["op"])


async def with_retries(fn, attempts: int = 2, base: float = 0.2):
    """Retry transient errors with back-off. BudgetExceeded is never retried."""
    last: Exception | None = None
    for n in range(attempts):
        try:
            return await fn()
        except BudgetExceeded:
            raise
        except (httpx.HTTPError, LLMError, TimeoutError) as e:
            last = e
            if n + 1 < attempts:
                await asyncio.sleep(base * 2**n)
    assert last is not None
    raise last


class KBClient:
    def __init__(self, url: str, timeout: float = 20.0, transport: httpx.AsyncBaseTransport | None = None):
        self.url = url.rstrip("/")
        self.http = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def search(self, query: str, kinds: list[str], k: int, run_id: str, attempts: int = 2) -> list[dict]:
        body = {"query": query[:900], "k": k, "mode": "hybrid_rerank", "filters": {"kinds": kinds}, "run_id": run_id}

        async def call():
            r = await self.http.post(f"{self.url}/search", json=body)
            r.raise_for_status()
            return r.json().get("items", [])

        return await with_retries(call, attempts)

    async def stats(self, ids: list[str]) -> dict[str, Any]:
        r = await self.http.post(f"{self.url}/evidence/stats", json={"ids": ids[:200]})
        r.raise_for_status()
        return r.json()


class CriticClient:
    """Wraps fetched text as data. If the critic is down the local fence is used: the text is never left bare."""

    def __init__(self, url: str, transport: httpx.AsyncBaseTransport | None = None):
        self.url = url.rstrip("/")
        self.http = httpx.AsyncClient(timeout=5.0, transport=transport)

    async def wrap(self, text: str, source_id: str) -> tuple[str, list[str]]:
        try:
            r = await self.http.post(f"{self.url}/rail/fetched", json={"text": text, "source_id": source_id})
            r.raise_for_status()
            d = r.json()
            return d["wrapped"], d.get("flags", [])
        except (httpx.HTTPError, KeyError, ValueError):
            return local_wrap(text), []


class ScoringBackend:
    """Ask M10 (fine-tuned model) first. Invalid reply -> retry once -> hosted model via M5 -> abstain.

    Every fallback is logged as a trace record and counted (dashboard: fallbacks).
    """

    def __init__(
        self,
        llm: LLMClient,
        scorer_url: str = "",
        critic: CriticClient | None = None,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.llm, self.scorer_url = llm, scorer_url.rstrip("/")
        self.critic = critic
        self.http = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def score(self, req: ScoreRequest, tracer: Tracer, parent: int | None) -> tuple[ScoreOutput | None, str]:
        """Returns (output, model name). Output is None when every backend failed."""
        t = tracer.timer()
        if self.scorer_url:
            err = ""
            for attempt in range(2):  # first try + one retry (Guide 6.2)
                try:
                    r = await self.http.post(f"{self.scorer_url}/score", json=req.model_dump(mode="json"))
                    r.raise_for_status()
                    d = r.json()
                    out = ScoreOutput.model_validate(d.get("score_output", d))
                    model = d.get("model", "scorer")
                    tracer.emit(
                        f"{req.dimension}_scorer",
                        "llm_call",
                        parent,
                        tool="m10_score",
                        model=model,
                        latency_ms=t.ms(),
                        retries=attempt,
                        output=out.model_dump(),
                    )
                    return out, model
                except (httpx.HTTPError, ValueError) as e:
                    err = f"{type(e).__name__}: {str(e)[:120]}"
                    INVALID.labels("m10").inc()
            FALLBACKS.labels("m10_failed").inc()
            tracer.emit(
                f"{req.dimension}_scorer",
                "decision",
                parent,
                tool="fallback",
                input=err,
                output="m10 failed twice, using hosted model",
                error=err,
            )
        return await self._hosted(req, tracer, parent)

    async def _hosted(self, req: ScoreRequest, tracer: Tracer, parent: int | None) -> tuple[ScoreOutput | None, str]:
        rubric = load_rubric(req.dimension, int(req.rubric_version.split("@v")[1]))
        quotes = "\n".join(f"[{e.evidence_id}] ({e.source}) {e.quote}" for e in req.evidence) or "(none)"
        flags: list[str] = []
        wrap = None
        if self.critic:
            wrapped, flags = await self.critic.wrap(quotes, f"{req.dimension}")
            wrap = lambda _text: wrapped  # noqa: E731  (the critic already wrapped the exact text)
        msgs = [
            {"role": "system", "content": system_prompt(req.dimension, req.rubric_version, rubric["anchors"])},
            {"role": "user", "content": user_prompt(req.idea, req.evidence, req.features, req.profile, wrap=wrap)},
        ]
        t = time.perf_counter()
        try:
            out, res = await self.llm.chat_json(
                msgs, ScoreOutput, run_id=req.run_id or "run_0", agent=f"{req.dimension}_scorer", max_tokens=500
            )
        except InvalidModelOutput as e:
            INVALID.labels("hosted").inc()
            tracer.emit(
                f"{req.dimension}_scorer",
                "llm_call",
                parent,
                tool="hosted_score",
                error=f"invalid json: {e}"[:200],
                latency_ms=int((time.perf_counter() - t) * 1000),
            )
            return None, "hosted"
        tracer.emit(
            f"{req.dimension}_scorer",
            "llm_call",
            parent,
            tool="hosted_score",
            model=res.model,
            tokens_in=res.tokens_in,
            tokens_out=res.tokens_out,
            cost_usd=res.cost_usd,
            latency_ms=res.latency_ms,
            cache_hit=res.cache_hit,
            output={"flags": flags, **out.model_dump()},
        )  # type: ignore[attr-defined]
        return out, res.model  # type: ignore[return-value]
