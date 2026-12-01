"""M6 Knowledge Base (RAG): searchable memory of ideas and the source of every piece of evidence."""

import hashlib
import json
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from kbcore.db import make_engine
from kbcore.qdrant import Qdrant

from .models import EvidenceBatch, EvidenceStats, SearchRequest, SearchResponse
from .repo import KBRepo
from .search import Searcher, timed

SEARCHES = Counter("kb_searches_total", "Searches", ["mode", "cache"])
LATENCY = Histogram("kb_search_latency_seconds", "Search latency (uncached)", ["mode"])
CACHE_TTL = int(os.getenv("KB_CACHE_TTL_S", "3600"))

app = FastAPI(title="M6 Knowledge Base", version="0.1.0")


class Cache:
    """Redis when REDIS_URL is set; otherwise a no-op (tests, local runs)."""

    def __init__(self, url: str | None):
        self.r = None
        if url:
            import redis

            self.r = redis.from_url(url, decode_responses=True, socket_timeout=0.5)

    def get(self, key: str):
        try:
            raw = self.r.get(key) if self.r else None
            return json.loads(raw) if raw else None
        except Exception:  # noqa: BLE001 - the cache must never break search
            return None

    def set(self, key: str, value, ttl: int) -> None:
        try:
            if self.r:
                self.r.set(key, json.dumps(value), ex=ttl)
        except Exception:  # noqa: BLE001
            pass


def state(request: Request) -> dict:
    s = request.app.state
    if not hasattr(s, "repo"):
        s.repo = KBRepo(make_engine())
        s.searcher = Searcher(Qdrant(os.getenv("QDRANT_URL", "http://qdrant:6333")))
        s.cache = Cache(os.getenv("REDIS_URL"))
    return {"repo": s.repo, "searcher": s.searcher, "cache": s.cache}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(request: Request):
    st = state(request)
    try:
        st["repo"].ping()
        if not st["searcher"].q.ready():
            raise RuntimeError("qdrant not ready")
    except Exception as e:  # noqa: BLE001
        return JSONResponse(status_code=503, content={"status": "not ready", "error": str(e)[:200]})
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/search", response_model=SearchResponse)
def search(req: SearchRequest, request: Request):
    st = state(request)
    version = st["repo"].index_version()
    key = "kb:search:" + hashlib.sha256(
        json.dumps([req.model_dump(mode="json", exclude={"run_id"}), version], sort_keys=True).encode()).hexdigest()
    hit = st["cache"].get(key)
    if hit:
        SEARCHES.labels(req.mode, "hit").inc()
        return SearchResponse(**{**hit, "cache_hit": True})
    items, ms = timed(st["searcher"].search, req)
    LATENCY.labels(req.mode).observe(ms / 1000)
    SEARCHES.labels(req.mode, "miss").inc()
    resp = SearchResponse(query=req.query, mode=req.mode, items=items, latency_ms=ms, index_version=version)
    st["cache"].set(key, resp.model_dump(mode="json"), CACHE_TTL)
    return resp


@app.get("/evidence/{evidence_id}")
def evidence_one(evidence_id: str, request: Request):
    ev = state(request)["repo"].evidence([evidence_id])
    if not ev:
        raise HTTPException(404, f"unknown evidence id {evidence_id}")
    return ev[0]


@app.post("/evidence/batch")
def evidence_batch(body: EvidenceBatch, request: Request):
    ev = state(request)["repo"].evidence(body.ids)
    found = {e["evidence_id"] for e in ev}
    return {"items": ev, "missing_ids": [i for i in body.ids if i not in found]}


@app.post("/evidence/stats", response_model=EvidenceStats)
def evidence_stats(body: EvidenceBatch, request: Request):
    return state(request)["repo"].evidence_stats(body.ids)


@app.get("/cards/{card_id}")
def card(card_id: str, request: Request):
    c = state(request)["repo"].card(card_id)
    if not c:
        raise HTTPException(404, f"unknown card {card_id}")
    return c


@app.get("/coverage")
def coverage(request: Request):
    return state(request)["repo"].coverage()


@app.get("/freshness")
def freshness(request: Request):
    return state(request)["repo"].freshness()
