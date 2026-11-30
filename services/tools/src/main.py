"""M5 Tool Layer: the single controlled exit to the internet."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .allowlist import AllowList
from .budget import Budget, BudgetExceeded, load_limits
from .fetcher import ToolError, ToolLayer
from .models import BudgetExtend, FetchRequest, FetchResponse, LLMRequest, LLMResponse
from .sanitiser import sanitise_text
from .settings import settings
from .store import make_store


def build_layer(client=None, sleep=None) -> ToolLayer:
    store = make_store(settings.redis_url)
    kw = {"client": client}
    if sleep is not None:
        kw["sleep"] = sleep
    return ToolLayer(settings, AllowList.load(settings.domains_file), store,
                     Budget(store, load_limits(settings.budgets_file)), **kw)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "layer"):
        app.state.layer = build_layer()
    yield


app = FastAPI(title="M5 Tool Layer", version="0.1.0", lifespan=lifespan)


@app.exception_handler(ToolError)
async def _tool_error(_: Request, e: ToolError):
    return JSONResponse(status_code=e.http_status, content={"error": e.code, "detail": e.message, **e.extra})


@app.exception_handler(BudgetExceeded)
async def _budget_error(_: Request, e: BudgetExceeded):
    return JSONResponse(status_code=402, content={
        "error": "budget_exceeded", "kind": e.kind, "spent": e.spent, "limit": e.limit,
        "detail": "Run budget reached. Ask the user, then POST /budget/{run_id}/extend.",
    })


def layer(request: Request) -> ToolLayer:
    return request.app.state.layer


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/ready")
async def ready(request: Request):
    try:
        await layer(request).store.ping()
    except Exception as e:  # noqa: BLE001
        return JSONResponse(status_code=503, content={"status": "not ready", "error": str(e)})
    return {"status": "ready", "allowlist_version": layer(request).allow.version}


@app.get("/metrics")
async def metrics_endpoint():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/fetch", response_model=FetchResponse)
async def fetch(req: FetchRequest, request: Request):
    return await layer(request).fetch(req)


@app.post("/llm", response_model=LLMResponse)
async def llm(req: LLMRequest, request: Request):
    return await layer(request).llm(req)


@app.post("/sanitise")
async def sanitise(body: dict):
    r = sanitise_text(str(body.get("text", "")), is_html=bool(body.get("is_html")))
    return {"text": r.text, "removed": r.removed, "flags": r.flags}


@app.get("/allowlist")
async def allowlist(request: Request):
    a = layer(request).allow
    return {"version": a.version, "domains": {h: r.kind for h, r in a.rules.items()}}


@app.get("/budget/{run_id}")
async def budget_status(run_id: str, request: Request):
    return await layer(request).budget.status(run_id)


@app.post("/budget/{run_id}/extend")
async def budget_extend(run_id: str, body: BudgetExtend, request: Request):
    b = layer(request).budget
    for kind, amount in (("pages", body.pages), ("tokens", body.tokens), ("cost_usd", body.cost_usd)):
        if amount:
            await b.extend(run_id, kind, amount)
    return await b.status(run_id)
