"""The tool layer pipeline: allow-list -> budget -> cache -> robots -> rate limit -> fetch -> sanitise."""

import asyncio
import hashlib
import json
import time
from urllib.parse import urlsplit

import httpx

from . import metrics, trace
from .allowlist import AllowList, DomainRule
from .budget import Budget
from .models import FetchRequest, FetchResponse, LLMRequest, LLMResponse
from .ratelimit import RateLimited, RateLimiter
from .robots import RobotsChecker
from .sanitiser import sanitise_json, sanitise_text
from .settings import LLM_BASE_URLS, LLM_DEFAULT_MODELS, Settings

RETRY_STATUS = {429, 500, 502, 503, 504}


class ToolError(Exception):
    def __init__(self, code: str, http_status: int, message: str = "", **extra):
        super().__init__(message or code)
        self.code, self.http_status, self.message, self.extra = code, http_status, message or code, extra


def _key(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


class ToolLayer:
    def __init__(self, settings: Settings, allow: AllowList, store, budget: Budget,
                 client: httpx.AsyncClient | None = None, sleep=asyncio.sleep):
        self.s = settings
        self.allow = allow
        self.store = store
        self.budget = budget
        self.client = client or httpx.AsyncClient(timeout=settings.timeout_s, follow_redirects=False)
        self.sleep = sleep
        self.limiter = RateLimiter()
        self.robots = RobotsChecker(self._fetch_robots, settings.user_agent)

    # ---------- helpers ----------
    def _rate(self, rule: DomainRule) -> float:
        if rule.auth == "github" and not self.s.github_token and rule.rate_per_sec_unauth:
            return rule.rate_per_sec_unauth
        return rule.rate_per_sec

    def _burst(self, rule: DomainRule) -> int:
        return 1 if rule.auth == "github" and not self.s.github_token else rule.burst

    async def _take_token(self, rule: DomainRule) -> None:
        try:
            await self.limiter.bucket(rule.host, self._rate(rule), self._burst(rule)).acquire(self.s.max_rate_wait_s)
        except RateLimited as e:
            raise ToolError("rate_limited", 429, str(e)) from e

    async def _fetch_robots(self, url: str) -> tuple[int, str]:
        rule = self.allow.rule_for(url)
        if rule:
            await self._take_token(rule)
        r = await self.client.get(url, headers={"User-Agent": self.s.user_agent})
        return r.status_code, r.text

    async def _auth_headers(self, rule: DomainRule) -> dict[str, str]:
        if rule.auth == "github" and self.s.github_token:
            return {"Authorization": f"Bearer {self.s.github_token}", "X-GitHub-Api-Version": "2022-11-28"}
        if rule.auth == "producthunt" and self.s.producthunt_token:
            return {"Authorization": f"Bearer {self.s.producthunt_token}"}
        if rule.auth == "reddit":
            return {"Authorization": f"Bearer {await self._reddit_token()}"}
        return {}

    async def _reddit_token(self) -> str:
        cached = await self.store.get("tools:reddit_token")
        if cached:
            return cached
        if not (self.s.reddit_client_id and self.s.reddit_client_secret):
            raise ToolError("source_not_configured", 503, "Reddit API credentials are not set")
        rule = self.allow.rule_for("https://www.reddit.com/api/v1/access_token")
        assert rule is not None
        await self._take_token(rule)
        r = await self.client.post(
            "https://www.reddit.com/api/v1/access_token",
            data={"grant_type": "client_credentials"},
            auth=(self.s.reddit_client_id, self.s.reddit_client_secret),
            headers={"User-Agent": self.s.reddit_user_agent or self.s.user_agent},
        )
        if r.status_code != 200:
            raise ToolError("upstream_auth_failed", 502, f"reddit token: HTTP {r.status_code}")
        body = r.json()
        await self.store.set("tools:reddit_token", body["access_token"], int(body.get("expires_in", 3600)) - 60)
        return body["access_token"]

    async def _send_with_retries(self, rule: DomainRule, method: str, url: str, **kw) -> tuple[httpx.Response, int]:
        """Retry timeouts, 429 and 5xx with exponential back-off (honours Retry-After, capped at 30 s)."""
        retries = 0
        while True:
            await self._take_token(rule)
            last_attempt = retries + 1 >= self.s.max_attempts
            delay = 2.0**retries
            try:
                with metrics.FETCH_LATENCY.labels(rule.host).time():
                    resp = await self.client.request(method, url, **kw)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                if last_attempt:
                    raise ToolError("upstream_timeout", 504, f"{type(e).__name__}: {e}") from e
            else:
                quota_hit = resp.status_code in (403, 429) and resp.headers.get("x-ratelimit-remaining") == "0"
                if (resp.status_code not in RETRY_STATUS and not quota_hit) or last_attempt:
                    return resp, retries
                ra = resp.headers.get("Retry-After", "")
                reset = resp.headers.get("x-ratelimit-reset", "")
                if ra.isdigit():
                    delay = min(float(ra), 30.0)
                elif quota_hit and reset.isdigit():  # GitHub-style quota: wait until the window resets
                    delay = min(max(1.0, float(reset) - time.time() + 1), 65.0)
            retries += 1
            await self.sleep(delay)

    # ---------- POST /fetch ----------
    async def fetch(self, req: FetchRequest) -> FetchResponse:
        url = str(req.url)
        domain = (urlsplit(url).hostname or "").lower()
        rule = self.allow.rule_for(url)
        if rule is None:
            metrics.BLOCKED_DOMAINS.inc()
            raise ToolError("domain_not_allowed", 403, f"{domain} is not on the allow-list")
        if rule.kind == "llm":
            raise ToolError("use_llm_endpoint", 403, "LLM providers are only reachable through POST /llm")

        ck = "fetch:" + _key(req.method, url, req.params, req.json_body)
        if not req.no_cache:
            hit = await self.store.get(ck)
            if hit:
                metrics.CACHE_HITS.labels(domain).inc()
                metrics.FETCH_TOTAL.labels(domain, "cache").inc()
                resp = FetchResponse(**{**hit, "cache_hit": True})
                trace.emit(self.s.agentops_url, run_id=req.run_id, agent=req.agent or "tool_layer",
                           tool="fetch", input=url, output=f"cache {resp.status}", cache_hit=True)
                return resp

        try:
            await self.budget.check(req.run_id, "pages")
        except Exception:
            metrics.BUDGET_EXCEEDED.labels("pages").inc()
            raise

        if rule.kind == "web" and not await self.robots.allowed(url):
            metrics.ROBOTS_BLOCKED.labels(domain).inc()
            raise ToolError("robots_disallowed", 451, f"robots.txt disallows {url}")

        headers = {"User-Agent": self.s.user_agent, "Accept": "application/json, text/html;q=0.9, */*;q=0.5"}
        headers.update(await self._auth_headers(rule))
        t0 = time.perf_counter()
        error = None
        try:
            resp, retries = await self._send_with_retries(
                rule, req.method, url, params=req.params or None, json=req.json_body, headers=headers
            )
        except ToolError as e:
            error = e.code
            metrics.FETCH_TOTAL.labels(domain, e.code).inc()
            trace.emit(self.s.agentops_url, run_id=req.run_id, agent=req.agent or "tool_layer", tool="fetch",
                       input=url, error=e.message, latency_ms=int((time.perf_counter() - t0) * 1000))
            raise
        latency = int((time.perf_counter() - t0) * 1000)
        await self.budget.add(req.run_id, "pages", 1)

        if len(resp.content) > self.s.max_body_bytes:
            raise ToolError("body_too_large", 502, f"{len(resp.content)} bytes")
        ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        out = FetchResponse(url=url, domain=domain, status=resp.status_code, content_type=ctype,
                            fetched_at=trace.now_iso(), latency_ms=latency, retries=retries)
        if "json" in ctype:
            try:
                data, summary = sanitise_json(resp.json())
                out.data, out.removed, out.flags = data, summary.removed, summary.flags
            except ValueError:
                ctype = "text/plain"
        if out.data is None:
            r = sanitise_text(resp.text, is_html="html" in ctype)
            out.text, out.removed, out.flags = r.text, r.removed, r.flags
        if out.removed:
            metrics.BLOCKED_INJECTIONS.inc(out.removed)

        outcome = "ok" if resp.status_code < 400 else f"http_{resp.status_code}"
        metrics.FETCH_TOTAL.labels(domain, outcome).inc()
        if resp.status_code == 200 and rule.cache_ttl_s:
            await self.store.set(ck, out.model_dump(exclude={"cache_hit"}), rule.cache_ttl_s)
        trace.emit(self.s.agentops_url, run_id=req.run_id, agent=req.agent or "tool_layer", tool="fetch",
                   input=url, output=f"{resp.status_code} {ctype} removed={out.removed}",
                   latency_ms=latency, retries=retries, error=error)
        return out

    # ---------- POST /llm ----------
    def _llm_target(self) -> tuple[str, str]:
        provider = self.s.llm_provider.lower()
        base = (self.s.llm_base_url or LLM_BASE_URLS.get(provider, "")).rstrip("/")
        model = self.s.llm_model or LLM_DEFAULT_MODELS.get(provider, "")
        return base, model

    async def llm(self, req: LLMRequest) -> LLMResponse:
        base, default_model = self._llm_target()
        if not self.s.llm_api_key or not base:
            raise ToolError("llm_not_configured", 503, "LLM_API_KEY / LLM_PROVIDER not set")
        rule = self.allow.rule_for(base + "/chat/completions")
        if rule is None or rule.kind != "llm":
            metrics.BLOCKED_DOMAINS.inc()
            raise ToolError("domain_not_allowed", 403, f"LLM host for {base} is not on the allow-list")
        model = req.model or default_model
        payload: dict = {
            "model": model,
            "messages": [m.model_dump() for m in req.messages],
            "temperature": req.temperature,
            "max_tokens": req.max_tokens,
        }
        if req.json_mode:
            payload["response_format"] = {"type": "json_object"}

        ck = "llm:" + _key(base, payload)
        if req.temperature == 0:
            hit = await self.store.get(ck)
            if hit:
                trace.emit(self.s.agentops_url, run_id=req.run_id, agent=req.agent or "tool_layer",
                           kind="llm_call", tool="llm", model=model, cache_hit=True, output="cache")
                return LLMResponse(**{**hit, "cache_hit": True, "cost_usd": 0.0})

        for kind in ("tokens", "cost_usd"):
            try:
                await self.budget.check(req.run_id, kind)
            except Exception:
                metrics.BUDGET_EXCEEDED.labels(kind).inc()
                raise

        t0 = time.perf_counter()
        resp, retries = await self._send_with_retries(
            rule, "POST", base + "/chat/completions", json=payload,
            headers={"Authorization": f"Bearer {self.s.llm_api_key}", "User-Agent": self.s.user_agent},
        )
        latency = int((time.perf_counter() - t0) * 1000)
        if resp.status_code != 200:
            trace.emit(self.s.agentops_url, run_id=req.run_id, agent=req.agent or "tool_layer", kind="llm_call",
                       tool="llm", model=model, error=f"HTTP {resp.status_code}", latency_ms=latency)
            raise ToolError("llm_upstream_error", 502, f"HTTP {resp.status_code}: {resp.text[:300]}")
        body = resp.json()
        usage = body.get("usage") or {}
        tin, tout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        cost = (tin * self.s.llm_price_in_per_mtok + tout * self.s.llm_price_out_per_mtok) / 1e6
        content = body["choices"][0]["message"].get("content") or ""

        await self.budget.add(req.run_id, "tokens", tin + tout)
        await self.budget.add(req.run_id, "cost_usd", cost)
        metrics.LLM_TOKENS.labels("in").inc(tin)
        metrics.LLM_TOKENS.labels("out").inc(tout)
        metrics.LLM_COST.inc(cost)
        out = LLMResponse(content=content, model=body.get("model", model), tokens_in=tin, tokens_out=tout,
                          cost_usd=cost, latency_ms=latency)
        if req.temperature == 0:
            await self.store.set(ck, out.model_dump(exclude={"cache_hit"}), 7 * 24 * 3600)
        trace.emit(self.s.agentops_url, run_id=req.run_id, agent=req.agent or "tool_layer", kind="llm_call",
                   tool="llm", model=out.model, tokens_in=tin, tokens_out=tout, cost_usd=cost,
                   latency_ms=latency, retries=retries, output=content[:200])
        return out
