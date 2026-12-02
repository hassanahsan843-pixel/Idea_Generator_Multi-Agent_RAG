"""M13 AgenticOps: traces, run summaries, budgets, prompt/rubric registry, drift reports, dashboard metrics."""

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

from common import DIMENSIONS, TraceRecord
from common.budget import RunBudget
from common.config import load_yaml
from common.health import health_router
from common.prompts import list_prompts
from common.rubrics import load_rubric

from . import drift
from .store import TraceStore, summarise

TRACES = Counter("agentops_trace_records_total", "Trace records received", ["kind"])
COST = Counter("agentops_cost_usd_total", "Spend by agent", ["agent"])
TOKENS = Counter("agentops_tokens_total", "Tokens by agent", ["agent", "direction"])
LATENCY = Histogram(
    "agentops_agent_latency_seconds",
    "Latency per agent step",
    ["agent"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
)
CACHE = Counter("agentops_cache_hits_total", "Trace records served from cache")
FALLBACKS = Counter("agentops_fallbacks_total", "Fallback decisions (M10 to hosted model, and others)")
APPROVALS = Counter("agentops_approvals_total", "Approval decisions", ["decision"])
BLOCKED = Counter("agentops_blocked_injections_total", "Inputs or pages blocked as injection")
ERRORS = Counter("agentops_errors_total", "Trace records with an error", ["agent"])
VERDICTS = Counter("agentops_verdicts_total", "Verdicts by label", ["verdict", "stability"])
RUN_COST = Histogram(
    "agentops_run_cost_usd",
    "Cost of one finished run (cost per verdict)",
    buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.02, 0.05, 0.1),
)
DRIFT_ALERTS = Gauge("agentops_drift_alerts", "Alerts in the latest drift report")
VERDICT_SHIFT = Gauge("agentops_verdict_shift", "Total variation distance of the verdict distribution")


def create_app(store: TraceStore | None = None, http: httpx.AsyncClient | None = None) -> FastAPI:
    app = FastAPI(title="M13 AgenticOps", version="1.0.0")
    app.state.store = store or TraceStore()
    app.state.http = http or httpx.AsyncClient(timeout=10)
    app.state.budgets = {}  # run_id -> RunBudget
    app.include_router(
        health_router(
            {
                "trace_volume": lambda: (
                    os.access(app.state.store.root, os.W_OK) or (_ for _ in ()).throw(OSError("read-only"))
                )
            }
        )
    )
    profile_url = os.getenv("PROFILE_URL", "")

    async def index(run_id: str):
        """Keep M2's traces_index row up to date (fire-and-forget)."""
        if not profile_url:
            return
        s = summarise(run_id, app.state.store.read(run_id))
        try:
            await app.state.http.put(
                f"{profile_url}/traces-index",
                json={
                    "run_id": run_id,
                    "cost_usd": s["cost_usd"],
                    "latency_ms": s["latency_ms"],
                    "status": s["status"],
                    "steps": s["steps"],
                },
            )
        except httpx.HTTPError:
            pass

    def ingest(rec: TraceRecord) -> dict:
        d = rec.model_dump(mode="json")
        if not d.get("run_id"):
            raise HTTPException(422, "run_id is required")
        try:
            app.state.store.append(d)
        except ValueError:
            raise HTTPException(422, "bad run_id") from None
        TRACES.labels(rec.kind).inc()
        COST.labels(rec.agent).inc(rec.cost_usd)
        TOKENS.labels(rec.agent, "in").inc(rec.tokens_in)
        TOKENS.labels(rec.agent, "out").inc(rec.tokens_out)
        if rec.latency_ms:
            LATENCY.labels(rec.agent).observe(rec.latency_ms / 1000)
        if rec.cache_hit:
            CACHE.inc()
        if rec.error:
            ERRORS.labels(rec.agent).inc()
        if rec.tool == "fallback":
            FALLBACKS.inc()
        if rec.tool in ("approval_granted", "approval_declined"):
            APPROVALS.labels(rec.tool.removeprefix("approval_")).inc()
        if rec.tool == "injection_blocked":
            BLOCKED.inc()
        if rec.tool == "run_done":
            RUN_COST.observe(summarise(rec.run_id, app.state.store.read(rec.run_id))["cost_usd"])  # type: ignore[arg-type]
        return d

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/trace", status_code=202)
    async def trace(rec: TraceRecord):
        ingest(rec)
        asyncio.get_running_loop().create_task(index(rec.run_id))  # type: ignore[arg-type]
        return {"accepted": True}

    @app.get("/runs/{run_id}/trace")
    def run_trace(run_id: str, after: int = 0):
        try:
            recs = app.state.store.read(run_id)
        except ValueError:
            raise HTTPException(422, "bad run id") from None
        if not recs:
            raise HTTPException(404, "no trace for this run")
        fresh = [r for r in recs if r.get("seq", 0) > after]
        return {"run_id": run_id, "summary": summarise(run_id, recs), "records": fresh}

    @app.get("/runs")
    def runs(limit: int = 20):
        return [summarise(r, app.state.store.read(r)) for r in app.state.store.runs(min(limit, 100))]

    # ---- budgets (enforced by M3 and M5; M13 shows them)
    @app.get("/budgets/{run_id}")
    def budget(run_id: str):
        s = summarise(run_id, app.state.store.read(run_id))
        b = app.state.budgets.setdefault(run_id, RunBudget.from_config())
        return {
            "run_id": run_id,
            "config": load_yaml("budgets.yaml")["per_run"],
            "spent": {"steps": s["steps"], "tokens": s["tokens_in"] + s["tokens_out"], "cost_usd": s["cost_usd"]},
            "extended": b.extended,
        }

    class Extend(BaseModel):
        kind: str = Field(pattern="^(tokens|pages|steps|cost_usd)$")
        amount: float = Field(gt=0)

    @app.post("/budgets/{run_id}/extend")
    def extend(run_id: str, body: Extend):
        b = app.state.budgets.setdefault(run_id, RunBudget.from_config())
        b.extend(body.kind, body.amount)
        return {"extended": b.extended}

    # ---- prompt and rubric registry (files in git; every verdict stores the versions it used)
    @app.get("/registry")
    def registry():
        cfg = Path(os.getenv("CONFIG_DIR", "config"))
        versions = {}
        for f in ("weights", "thresholds", "budgets"):
            try:
                versions[f] = str(load_yaml(f"{f}.yaml").get("version", "?"))
            except Exception:
                versions[f] = "?"
        return {
            "prompts": list_prompts(),
            "rubrics": {d: load_rubric(d)["rubric_version"] for d in DIMENSIONS},
            "config": versions,
            "engine": "m11@v1",
            "config_dir": str(cfg),
        }

    # ---- verdict log and drift
    class VerdictLog(BaseModel):
        run_id: str
        verdict: str
        stability: str = "STABLE"
        score: float | None = None
        goal: str | None = None

    @app.post("/verdicts/record", status_code=202)
    def record_verdict(v: VerdictLog):
        app.state.store.record_verdict({**v.model_dump(), "ts": datetime.now(UTC).isoformat()})
        VERDICTS.labels(v.verdict, v.stability).inc()
        return {"recorded": True}

    @app.post("/drift/report")
    async def drift_report():
        kb, ingest_url = os.getenv("KB_URL", "http://kb:8000"), os.getenv("INGEST_URL", "http://ingest:8000")
        try:
            fresh = (await app.state.http.get(f"{kb}/freshness")).json()
            cov = (await app.state.http.get(f"{kb}/coverage")).json()
        except (httpx.HTTPError, ValueError) as e:
            raise HTTPException(502, f"knowledge base unreachable: {e}") from None
        try:
            runs_ = (await app.state.http.get(f"{ingest_url}/ingest/runs", params={"limit": 1})).json()
            last = runs_[0] if runs_ else None
        except (httpx.HTTPError, ValueError, IndexError):
            last = None
        report = drift.build_report(fresh, cov, [v["verdict"] for v in app.state.store.verdicts()], last)
        DRIFT_ALERTS.set(len(report["alerts"]))
        VERDICT_SHIFT.set(report["verdict_shift"].get("tv_distance", 0))
        out = app.state.store.root / "drift"
        out.mkdir(exist_ok=True)
        (out / f"{datetime.now(UTC):%Y%m%dT%H%M%S}.json").write_text(json.dumps(report, indent=2, default=str))
        (out / "latest.json").write_text(json.dumps(report, indent=2, default=str))
        return report

    @app.get("/drift/latest")
    def drift_latest():
        p = app.state.store.root / "drift" / "latest.json"
        if not p.exists():
            raise HTTPException(404, "no drift report yet: POST /drift/report")
        return json.loads(p.read_text())

    return app


def build() -> FastAPI:  # uvicorn --factory src.main:build
    return create_app()


def _unused(_: Request) -> None: ...  # keeps the Request import for type hints in extensions
