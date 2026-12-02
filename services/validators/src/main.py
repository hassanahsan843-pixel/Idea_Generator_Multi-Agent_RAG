"""M9 Validation agents API: POST /validate runs the four scorers and returns six scores plus the gate inputs."""

import os
from functools import lru_cache

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Histogram, generate_latest

from common.health import health_router
from common.llm import BudgetExceeded, LLMClient

from .clients import CriticClient, KBClient, ScoringBackend
from .runner import Deps, ValidateRequest, ValidateResponse, run_validation
from .settings import Settings

LATENCY = Histogram("validate_seconds", "Time to score one idea (4 scorers in parallel)")
app = FastAPI(title="M9 Validation agents", version="1.0.0")


@lru_cache
def default_deps() -> Deps:
    s = Settings()
    llm = LLMClient(s.tools_url, timeout=s.timeout_s)
    critic = CriticClient(s.critic_url)
    return Deps(s, llm, KBClient(s.kb_url), critic, ScoringBackend(llm, s.scorer_url, critic, s.timeout_s))


def deps(request: Request) -> Deps:
    return getattr(request.app.state, "deps", None) or default_deps()


async def kb_ready() -> None:
    d = default_deps()
    (await d.kb.http.get(f"{d.kb.url}/health")).raise_for_status()


app.include_router(health_router({"kb": kb_ready}))


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.exception_handler(BudgetExceeded)
async def budget_handler(_, e: BudgetExceeded):
    return JSONResponse(
        status_code=402, content={"error": "budget_exceeded", "kind": e.kind, "spent": e.spent, "limit": e.limit}
    )


@app.post("/validate", response_model=ValidateResponse)
async def validate(req: ValidateRequest, request: Request):
    with LATENCY.time():
        return await run_validation(deps(request), req)


@app.get("/rubrics")
def rubrics():
    from common import DIMENSIONS
    from common.rubrics import load_rubric

    return {d: load_rubric(d)["rubric_version"] for d in DIMENSIONS} | {"dir": os.getenv("RUBRICS_DIR", "default")}
