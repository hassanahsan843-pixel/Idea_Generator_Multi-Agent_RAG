"""M8 Idea Generator agents API: POST /discover runs the debate and returns surviving ideas plus the dropped log."""

import os
from functools import lru_cache

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from common.health import health_router
from common.llm import BudgetExceeded, LLMClient
from common.prompts import list_prompts

from .clients import Services
from .debate import discover
from .models import DiscoverRequest, DiscoverResponse

DROPPED = Counter("ideation_dropped_total", "Ideas dropped", ["kind"])
IDEAS = Counter("ideation_ideas_total", "Ideas that survived the debate")
app = FastAPI(title="M8 Idea Generator agents", version="1.0.0")


@lru_cache
def default_deps() -> tuple[LLMClient, Services]:
    return (
        LLMClient(os.getenv("TOOLS_URL", "http://tools:8000")),
        Services(
            os.getenv("ANALYST_URL", "http://analyst:8000"),
            os.getenv("KB_URL", "http://kb:8000"),
            os.getenv("CRITIC_URL", "http://critic:8000"),
        ),
    )


async def analyst_ready() -> None:
    _, s = default_deps()
    (await s.http.get(f"{s.analyst}/health")).raise_for_status()


app.include_router(health_router({"analyst": analyst_ready}))


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.exception_handler(BudgetExceeded)
async def budget_handler(_, e: BudgetExceeded):
    return JSONResponse(
        status_code=402, content={"error": "budget_exceeded", "kind": e.kind, "spent": e.spent, "limit": e.limit}
    )


@app.get("/prompts")
def prompts():
    return list_prompts()


@app.post("/discover", response_model=DiscoverResponse)
async def run_discover(req: DiscoverRequest, request: Request):
    llm, svc = getattr(request.app.state, "deps", None) or default_deps()
    res = await discover(req, llm, svc)
    for d in res.dropped:
        DROPPED.labels(d.kind).inc()
    IDEAS.inc(len(res.ideas))
    return res
