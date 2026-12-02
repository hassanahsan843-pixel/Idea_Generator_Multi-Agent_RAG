"""M4 Scout agents — on-demand deep search API (the scheduled path is src/cli.py as a CronJob)."""

import os

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .models import ScoutRequest, ScoutResult
from .runner import run_source
from .sources import SOURCES
from .store import DbSink, kb_db_url
from .toolclient import ToolClient

app = FastAPI(title="M4 Scouts", version="0.1.0")
TOOLS_URL = os.getenv("TOOLS_URL", "http://tools:8000")
INGEST_URL = os.getenv("INGEST_URL", "")
_sink = None


def sink():
    global _sink
    if _sink is None:
        _sink = DbSink(kb_db_url())
    return _sink


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        sink().ping()
    except Exception as e:  # noqa: BLE001
        return JSONResponse(status_code=503, content={"status": "not ready", "error": str(e)[:200]})
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/sources")
def sources():
    return {"sources": sorted(SOURCES)}


@app.post("/scout", response_model=ScoutResult)
async def scout(req: ScoutRequest):
    """Deep search for one run. The orchestrator calls this only after the user approved the cost (U4)."""
    if req.source not in SOURCES:
        raise HTTPException(400, f"unknown source; choose from {sorted(SOURCES)}")
    tools = ToolClient(TOOLS_URL, run_id=req.run_id, agent=f"scout_{req.source}")
    result = await run_source(req.source, tools, sink(), req.limit, req.query)
    if req.ingest and INGEST_URL and result.inserted:
        try:
            async with httpx.AsyncClient(timeout=300) as c:
                r = await c.post(f"{INGEST_URL.rstrip('/')}/ingest/run", json={"run_id": req.run_id})
                result.ingest = r.json() if r.status_code == 200 else {"error": r.status_code}
        except httpx.HTTPError as e:
            result.ingest = {"error": str(e)}
    return result
