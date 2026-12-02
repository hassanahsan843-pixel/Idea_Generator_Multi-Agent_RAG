"""M11 Verdict Engine API. Pure functions behind HTTP: POST /verdict, POST /whatif."""

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from common import Verdict, VerdictRequest, WhatIfRequest
from common.config import load_engine_config
from common.health import health_router

from .engine import ENGINE_VERSION, compute_verdict, compute_whatif

app = FastAPI(title="M11 Verdict Engine", version="1.0.0")
VERDICTS = Counter("verdict_total", "Verdicts computed", ["verdict", "stability"])
GATES = Counter("verdict_gate_failures_total", "Hard gates that failed", ["gate"])
LATENCY = Histogram("verdict_compute_seconds", "Engine compute time")

# Loaded once at start. Kubernetes mounts the ConfigMap at CONFIG_DIR; a change means a new rollout.
CFG = load_engine_config()
app.include_router(health_router())


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/config")
def config():
    """The values in force, so the UI and the report show exactly what decided a verdict."""
    return {
        "engine": ENGINE_VERSION,
        "weights_version": CFG.weights_version,
        "thresholds_version": CFG.thresholds_version,
        "weights": CFG.weights,
        "thresholds": CFG.thresholds(),
    }


def _record(v: Verdict) -> Verdict:
    VERDICTS.labels(v.verdict, v.stability).inc()
    for g, state in v.gates.items():
        if state == "fail":
            GATES.labels(g).inc()
    return v


@app.post("/verdict", response_model=Verdict)
def verdict(req: VerdictRequest):
    with LATENCY.time():
        return _record(compute_verdict(req, CFG))


@app.post("/whatif", response_model=Verdict)
def whatif(req: WhatIfRequest):
    with LATENCY.time():
        return _record(compute_whatif(req.base, dict(req.overrides), CFG, req.est_hours))
