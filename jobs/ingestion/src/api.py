"""Small HTTP front for on-demand ingestion (deep search: scouts -> POST /ingest/run)."""

import os
import threading

from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel
from sqlalchemy import select

from kbcore.db import ingestion_runs, make_engine
from kbcore.qdrant import Qdrant

from .pipeline import Ingestor

app = FastAPI(title="M6i Ingestion", version="0.1.0")
ADDED = Counter("ingest_cards_added_total", "Cards added", ["trigger"])
DROPPED = Counter("ingest_cards_dropped_total", "Near-duplicates dropped", ["trigger"])
MERGED = Counter("ingest_cards_merged_total", "Items merged into existing cards", ["trigger"])
_lock = threading.Lock()  # one ingestion at a time per pod
_state: dict = {}


def ingestor() -> Ingestor:
    if "ing" not in _state:
        _state["ing"] = Ingestor(make_engine(), Qdrant(os.getenv("QDRANT_URL", "http://qdrant:6333")))
    return _state["ing"]


class RunRequest(BaseModel):
    run_id: str | None = None
    source: str | None = None
    limit: int | None = 500


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        ing = ingestor()
        with ing.engine.connect() as c:
            c.exec_driver_sql("SELECT 1")
        if not ing.q.ready():
            raise RuntimeError("qdrant not ready")
    except Exception as e:  # noqa: BLE001
        return JSONResponse(status_code=503, content={"status": "not ready", "error": str(e)[:200]})
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/ingest/run")
def run(req: RunRequest):
    with _lock:
        st = ingestor().run(source=req.source, limit=req.limit, trigger="on_demand",
                            run_id=f"ing_{req.run_id}" if req.run_id else None)
    ADDED.labels("on_demand").inc(st.added)
    DROPPED.labels("on_demand").inc(st.dropped)
    MERGED.labels("on_demand").inc(st.merged)
    return st.__dict__


@app.get("/ingest/runs")
def runs(limit: int = 20):
    with ingestor().engine.connect() as c:
        rows = c.execute(select(ingestion_runs).order_by(ingestion_runs.c.started_at.desc()).limit(limit))
        return [dict(r._mapping) for r in rows]
