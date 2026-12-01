"""M7 Niche & Trend Analyst API. Recompute with POST /analyse or the `analyse` CronJob."""

import os
import threading
from collections import Counter

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from pydantic import BaseModel, Field
from sqlalchemy import select

from kbcore.db import cards, gaps, make_engine, niche_stats, niches
from kbcore.qdrant import CARDS, Qdrant

from .analysis import build_niches, find_gaps
from .store import load_cards, save

app = FastAPI(title="M7 Niche & Trend Analyst", version="0.1.0")
NICHES = Gauge("analyst_niches", "Niches by trend", ["trend"])
GAPS = Gauge("analyst_gaps", "Gaps found")
_lock = threading.Lock()


def deps(request: Request):
    s = request.app.state
    if not hasattr(s, "engine"):
        s.engine = make_engine()
        s.q = Qdrant(os.getenv("QDRANT_URL", "http://qdrant:6333"))
    return s.engine, s.q


def run_analysis(engine, q, k: int | None = None) -> dict:
    cs, chunk_of = load_cards(engine, q)
    if len(cs) < 50:
        raise HTTPException(409, f"only {len(cs)} cards with vectors; ingest more data first")
    ns = build_niches(cs, k=k)
    gs = find_gaps(cs, ns, chunk_of)
    save(engine, q, ns, gs)
    trends = Counter(n.trend for n in ns)
    for t in ("rising", "flat", "saturated"):
        NICHES.labels(t).set(trends.get(t, 0))
    GAPS.set(len(gs))
    return {"cards": len(cs), "niches": len(ns), "trends": dict(trends), "gaps": len(gs)}


class AnalyseRequest(BaseModel):
    k: int | None = Field(None, ge=2, le=100)


class MatchRequest(BaseModel):
    text: str = Field(min_length=2, max_length=2000)
    interests: list[str] = Field(default_factory=list)
    k: int = Field(5, ge=1, le=20)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(request: Request):
    engine, q = deps(request)
    try:
        with engine.connect() as c:
            c.exec_driver_sql("SELECT 1")
        if not q.ready():
            raise RuntimeError("qdrant not ready")
    except Exception as e:  # noqa: BLE001
        return JSONResponse(status_code=503, content={"status": "not ready", "error": str(e)[:200]})
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/analyse")
def analyse(body: AnalyseRequest, request: Request):
    engine, q = deps(request)
    with _lock:
        return run_analysis(engine, q, body.k)


def _niche_row(r) -> dict:
    d = dict(r._mapping)
    d["updated_at"] = d["updated_at"].isoformat() if d["updated_at"] else None
    return d


@app.get("/niches")
def list_niches(request: Request, trend: str | None = None, limit: int = 50):
    engine, _ = deps(request)
    qy = select(niches).order_by(niches.c.size.desc()).limit(limit)
    if trend:
        qy = qy.where(niches.c.trend == trend)
    with engine.connect() as c:
        return {"niches": [_niche_row(r) for r in c.execute(qy)]}


@app.get("/niches/{niche_id}")
def get_niche(niche_id: str, request: Request):
    engine, _ = deps(request)
    with engine.connect() as c:
        row = c.execute(select(niches).where(niches.c.id == niche_id)).first()
        if not row:
            raise HTTPException(404, "unknown niche")
        series = [dict(r._mapping) for r in c.execute(
            select(niche_stats.c.month, niche_stats.c.launches, niche_stats.c.mentions)
            .where(niche_stats.c.niche_id == niche_id).order_by(niche_stats.c.month))]
        sample = [dict(r._mapping) for r in c.execute(
            select(cards.c.id, cards.c.name, cards.c.summary, cards.c.kind, cards.c.source)
            .where(cards.c.niche_id == niche_id).limit(12))]
        g = [dict(r._mapping) for r in c.execute(select(gaps).where(gaps.c.niche_id == niche_id))]
    return {**_niche_row(row), "monthly": series, "sample_cards": sample, "gaps": [_gap(x) for x in g]}


def _gap(d: dict) -> dict:
    ev = d.get("evidence_ids") or {}
    return {"id": d["id"], "niche_id": d["niche_id"], "title": d["title"], "description": d["description"],
            "score": d["score"], "evidence_ids": ev.get("complaints", []),
            "closest_products": ev.get("closest_products", []),
            "updated_at": d["updated_at"].isoformat() if d.get("updated_at") else None}


@app.get("/gaps")
def list_gaps(request: Request, niche_id: str | None = None, limit: int = 20):
    """The gap list that feeds M8 (ideation) and M9 (validation)."""
    engine, _ = deps(request)
    qy = select(gaps).order_by(gaps.c.score.desc()).limit(limit)
    if niche_id:
        qy = qy.where(gaps.c.niche_id == niche_id)
    with engine.connect() as c:
        return {"gaps": [_gap(dict(r._mapping)) for r in c.execute(qy)]}


@app.post("/niches/match")
def match(body: MatchRequest, request: Request):
    """Niches that fit a text (a profile's interests or an idea): vote over the 50 nearest cards."""
    from kbcore.embed import embed_query

    engine, q = deps(request)
    text = body.text + (" Interests: " + ", ".join(body.interests) if body.interests else "")
    pts = q.query(CARDS, {"query": embed_query(text), "using": "dense", "limit": 50, "with_payload": True})
    score: Counter = Counter()
    ids = [p["payload"]["card_id"] for p in pts]
    with engine.connect() as c:
        owner = dict(c.execute(select(cards.c.id, cards.c.niche_id).where(cards.c.id.in_(ids))).all())
        for p in pts:
            nid = owner.get(p["payload"]["card_id"])
            if nid:
                score[nid] += float(p["score"])
        rows = {r.id: _niche_row(r) for r in c.execute(select(niches).where(niches.c.id.in_(list(score))))}
    total = sum(score.values()) or 1.0
    return {"matches": [{**rows[n], "match": round(s / total, 3)} for n, s in score.most_common(body.k) if n in rows]}
