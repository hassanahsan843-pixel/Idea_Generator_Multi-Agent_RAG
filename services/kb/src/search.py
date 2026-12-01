"""Hybrid retrieval: dense (bge-small) + sparse (BM25) fused with RRF in Qdrant, then cross-encoder rerank."""

import time
from datetime import UTC, datetime
from datetime import time as dtime
from typing import Any

from kbcore import embed
from kbcore.qdrant import CHUNKS, Qdrant

from .models import Evidence, Filters, SearchRequest

PREFETCH = 40
RERANK_POOL = 30


def qdrant_filter(f: Filters) -> dict | None:
    must: list[dict] = []
    must_not: list[dict] = []
    if f.sources:
        must.append({"key": "source", "match": {"any": f.sources}})
    if f.niche_tags:
        must.append({"key": "niche_tags", "match": {"any": f.niche_tags}})
    if f.kinds:
        must.append({"key": "kind", "match": {"any": list(f.kinds)}})
    rng: dict[str, int] = {}
    if f.date_from:
        rng["gte"] = int(datetime.combine(f.date_from, dtime.min, UTC).timestamp())
    if f.date_to:
        rng["lte"] = int(datetime.combine(f.date_to, dtime.max, UTC).timestamp())
    if rng:
        must.append({"key": "published_ts", "range": rng})
    if f.exclude_card_ids:
        must_not.append({"key": "card_id", "match": {"any": f.exclude_card_ids}})
    if not must and not must_not:
        return None
    out: dict[str, Any] = {}
    if must:
        out["must"] = must
    if must_not:
        out["must_not"] = must_not
    return out


class Searcher:
    def __init__(self, qdrant: Qdrant, embedder=embed):
        self.q = qdrant
        self.e = embedder

    def _body(self, req: SearchRequest, limit: int) -> dict:
        flt = qdrant_filter(req.filters)
        dense = {"query": self.e.embed_query(req.query), "using": "dense"}
        sparse = {"query": self.e.embed_sparse_query(req.query), "using": "bm25"}
        if req.mode == "dense":
            body = {**dense, "limit": limit}
        elif req.mode == "sparse":
            body = {**sparse, "limit": limit}
        else:
            pre = [{**dense, "limit": PREFETCH}, {**sparse, "limit": PREFETCH}]
            if flt:
                for p in pre:
                    p["filter"] = flt
            body = {"prefetch": pre, "query": {"fusion": "rrf"}, "limit": limit}
        if flt:
            body["filter"] = flt
        body["with_payload"] = True
        return body

    def search(self, req: SearchRequest) -> list[Evidence]:
        pool = RERANK_POOL if req.mode == "hybrid_rerank" else req.k * req.max_per_card + 10
        points = self.q.query(CHUNKS, self._body(req, pool))
        if req.mode == "hybrid_rerank" and points:
            scores = self.e.rerank(req.query, [p["payload"]["text"] for p in points])
            for p, s in zip(points, scores, strict=True):
                p["score"] = s
            points.sort(key=lambda p: -p["score"])
        now = datetime.now(UTC).isoformat()
        out: list[Evidence] = []
        per_card: dict[str, int] = {}
        for p in points:
            pl = p["payload"]
            if per_card.get(pl["card_id"], 0) >= req.max_per_card:
                continue
            per_card[pl["card_id"]] = per_card.get(pl["card_id"], 0) + 1
            ts = pl.get("published_ts")
            out.append(Evidence(
                evidence_id=pl["chunk_id"], card_id=pl["card_id"], quote=pl["text"][:600], source=pl["source"],
                url=pl["url"], retrieved_at=now, name=pl["name"], kind=pl["kind"],
                platforms=pl.get("platforms") or [pl["source"]], niche_tags=pl.get("niche_tags") or [],
                published_at=datetime.fromtimestamp(ts, UTC).date().isoformat() if ts else None,
                score=round(float(p["score"]), 5),
            ))
            if len(out) >= req.k:
                break
        return out


def timed(fn, *a):
    t0 = time.perf_counter()
    r = fn(*a)
    return r, int((time.perf_counter() - t0) * 1000)
