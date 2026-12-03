"""M1 API Gateway: the only entrance. Login, rate limits, input validation, input rail, owner checks, SSE proxy.

The user id always comes from the verified token, never from the request body or query.
"""

import os
import re

import httpx
import redis as redis_lib
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from common.health import health_router

from .schemas import AnswerIn, ApproveIn, ChallengeIn, Credentials, DiscoverIn, ProfileIn, ValidateIn, WhatIfIn
from .security import RateLimiter, Tokens

REQUESTS = Counter("gateway_requests_total", "Requests", ["route", "status"])
LATENCY = Histogram("gateway_request_seconds", "Request time", ["route"])
LIMITED = Counter("gateway_rate_limited_total", "Requests refused by the rate limit", ["scope"])
BLOCKED = Counter("gateway_blocked_inputs_total", "User text refused by the input rail")
ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# requests per minute
LIMITS = {"ip": 120, "user": 60, "auth": 10, "runs": 6}


def create_app(
    redis_client=None, transport: httpx.AsyncBaseTransport | None = None, secret: str | None = None
) -> FastAPI:
    app = FastAPI(title="M1 API Gateway", version="1.0.0")
    r = redis_client or redis_lib.Redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379/0"), decode_responses=True)
    tokens = Tokens(secret if secret is not None else os.getenv("JWT_SECRET", ""))
    limiter = RateLimiter(r)
    http = httpx.AsyncClient(timeout=60, transport=transport)
    urls = {
        n: os.getenv(f"{n.upper()}_URL", f"http://{n}:8000").rstrip("/")
        for n in ("profile", "orchestrator", "critic", "agentops")
    }
    app.include_router(health_router({"redis": lambda: r.ping()}))

    def limit(scope: str, key: str) -> None:
        wait = limiter.hit(f"{scope}:{key}", LIMITS[scope])
        if wait:
            LIMITED.labels(scope).inc()
            raise HTTPException(429, "too many requests, slow down", headers={"Retry-After": str(wait)})

    def client_ip(request: Request) -> str:
        # The ingress controller sets X-Real-IP itself (a client cannot override it there).
        return request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")

    @app.middleware("http")
    async def observe(request: Request, call_next):
        if request.url.path not in ("/health", "/ready", "/metrics"):
            wait = limiter.hit(f"ip:{client_ip(request)}", LIMITS["ip"])
            if wait:
                LIMITED.labels("ip").inc()
                return JSONResponse({"detail": "too many requests, slow down"}, 429, headers={"Retry-After": str(wait)})
        with LATENCY.labels(request.url.path.split("/")[1] or "root").time():
            response = await call_next(request)
        route = request.scope.get("route")
        REQUESTS.labels(getattr(route, "path", "unknown"), str(response.status_code)).inc()
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def user(authorization: str | None = Header(default=None)) -> str:
        scheme, _, token = (authorization or "").partition(" ")
        uid = tokens.verify(token) if scheme.lower() == "bearer" else None
        if not uid:
            raise HTTPException(401, "log in first", headers={"WWW-Authenticate": "Bearer"})
        limit("user", uid)
        return uid

    async def call(service: str, method: str, path: str, **kw):
        try:
            res = await http.request(method, f"{urls[service]}{path}", **kw)
        except httpx.HTTPError:
            raise HTTPException(502, f"{service} is not reachable") from None
        if res.status_code >= 500:
            raise HTTPException(502, f"{service} failed")
        data = res.json() if res.content else None
        if res.status_code >= 400:
            raise HTTPException(res.status_code, data.get("detail", data) if isinstance(data, dict) else data)
        return data

    async def rail(text: str, kind: str) -> str:
        """M12 input rail for all user text, before any agent sees it. If M12 is down the text is refused."""
        res = await call("critic", "POST", "/rail/input", json={"text": text, "kind": kind})
        if not res["allowed"]:
            BLOCKED.inc()
            raise HTTPException(422, {"code": "input_blocked", "reasons": res["reasons"]})
        return res["cleaned_text"]

    def safe_id(value: str) -> str:
        if not ID.match(value):
            raise HTTPException(404, "not found")
        return value

    async def own_run(run_id: str, uid: str) -> dict:
        run = await call("orchestrator", "GET", f"/runs/{safe_id(run_id)}")
        if run.get("user_id") != uid:
            raise HTTPException(404, "no such run")  # do not reveal other users' runs
        return run

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    # ---------------------------------------------------------------- auth and profile (U1)
    @app.post("/auth/register", status_code=201)
    async def register(body: Credentials, request: Request):
        limit("auth", client_ip(request))
        u = await call("profile", "POST", "/users", json=body.model_dump())
        return {"token": tokens.issue(u["id"]), "user": u}

    @app.post("/auth/login")
    async def login(body: Credentials, request: Request):
        limit("auth", client_ip(request))
        u = await call("profile", "POST", "/users/verify", json=body.model_dump())
        return {"token": tokens.issue(u["id"]), "user": u}

    @app.get("/profile")
    async def get_profile(uid: str = Depends(user)):
        return await call("profile", "GET", f"/profiles/{uid}")

    @app.put("/profile")
    async def put_profile(body: ProfileIn, uid: str = Depends(user)):
        words = ", ".join(body.skills + body.interests)
        if words:
            await rail(words[:4000], "profile")
        return await call("profile", "PUT", f"/profiles/{uid}", json=body.model_dump())

    # ---------------------------------------------------------------- runs (U2-U5)
    @app.post("/validate", status_code=202)
    async def validate(body: ValidateIn, uid: str = Depends(user)):
        limit("runs", uid)
        text = await rail(body.idea_text, "idea")
        if body.idea_id:
            await call("profile", "GET", f"/ideas/{safe_id(body.idea_id)}", params={"user_id": uid})  # 404 if not yours
        return await call(
            "orchestrator", "POST", "/validate", json={"user_id": uid, "idea_text": text, "idea_id": body.idea_id}
        )

    @app.post("/discover", status_code=202)
    async def discover(body: DiscoverIn, uid: str = Depends(user)):
        limit("runs", uid)
        wish = await rail(body.niche_wish, "chat") if body.niche_wish else None
        return await call(
            "orchestrator", "POST", "/discover", json={**body.model_dump(), "niche_wish": wish, "user_id": uid}
        )

    @app.get("/runs/{run_id}")
    async def get_run(run_id: str, uid: str = Depends(user)):
        return await own_run(run_id, uid)

    @app.post("/runs/{run_id}/answer", status_code=202)
    async def answer(run_id: str, body: AnswerIn, uid: str = Depends(user)):
        await own_run(run_id, uid)
        text = await rail(body.answer, "answer")
        return await call(
            "orchestrator", "POST", f"/runs/{run_id}/answer", json={"question_id": body.question_id, "answer": text}
        )

    @app.post("/runs/{run_id}/approve", status_code=202)
    async def approve(run_id: str, body: ApproveIn, uid: str = Depends(user)):
        await own_run(run_id, uid)
        return await call("orchestrator", "POST", f"/runs/{run_id}/approve", json=body.model_dump())

    @app.get("/runs/{run_id}/events")
    async def events(run_id: str, uid: str = Depends(user)):
        """Live progress (U3). The token travels in the Authorization header, never in the URL."""
        await own_run(run_id, uid)
        req = http.build_request(
            "GET", f"{urls['orchestrator']}/runs/{run_id}/events", timeout=httpx.Timeout(10, read=None)
        )
        try:
            upstream = await http.send(req, stream=True)
        except httpx.HTTPError:
            raise HTTPException(502, "orchestrator is not reachable") from None

        async def pipe():
            try:
                async for chunk in upstream.aiter_bytes():
                    yield chunk
            finally:
                await upstream.aclose()

        return StreamingResponse(
            pipe(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        )

    @app.get("/runs/{run_id}/trace")
    async def trace(run_id: str, uid: str = Depends(user)):
        await own_run(run_id, uid)
        t = await call("agentops", "GET", f"/runs/{run_id}/trace")
        keep = (
            "seq",
            "agent",
            "kind",
            "tool",
            "tokens_in",
            "tokens_out",
            "cost_usd",
            "latency_ms",
            "cache_hit",
            "error",
            "ts",
        )
        return {"summary": t["summary"], "records": [{k: x.get(k) for k in keep} for x in t["records"]]}

    # ---------------------------------------------------------------- ideas (U6-U9)
    @app.get("/ideas")
    async def ideas(uid: str = Depends(user)):
        return await call("profile", "GET", "/ideas", params={"user_id": uid})

    @app.get("/ideas/{idea_id}/versions")
    async def versions(idea_id: str, uid: str = Depends(user)):
        return await call("profile", "GET", f"/ideas/{safe_id(idea_id)}/versions", params={"user_id": uid})

    @app.get("/ideas/{idea_id}/verdict")
    async def verdict(idea_id: str, version: int | None = None, uid: str = Depends(user)):
        params = {"user_id": uid, **({"version": version} if version else {})}
        return await call("profile", "GET", f"/ideas/{safe_id(idea_id)}/verdict", params=params)

    @app.get("/compare")
    async def compare(ids: str, uid: str = Depends(user)):
        return await call("profile", "GET", "/compare", params={"user_id": uid, "ids": ids[:200]})

    @app.post("/ideas/{idea_id}/challenge")
    async def challenge(idea_id: str, body: ChallengeIn, uid: str = Depends(user)):
        limit("runs", uid)
        data = body.model_dump()
        if body.objection:
            data["objection"] = await rail(body.objection, "chat")
        return await call("orchestrator", "POST", f"/ideas/{safe_id(idea_id)}/challenge", json={**data, "user_id": uid})

    @app.post("/ideas/{idea_id}/whatif")
    async def whatif(idea_id: str, body: WhatIfIn, uid: str = Depends(user)):
        if not body.preview:
            limit("runs", uid)
        data = {**body.model_dump(), "change": await rail(body.change, "chat"), "user_id": uid}
        return await call("orchestrator", "POST", f"/ideas/{safe_id(idea_id)}/whatif", json=data)

    return app


def build() -> FastAPI:
    return create_app()
