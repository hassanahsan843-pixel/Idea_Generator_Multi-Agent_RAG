"""Load cards + vectors, persist niches / niche_stats / gaps, assign cards.niche_id."""

from datetime import UTC

import numpy as np
from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Engine

from kbcore.db import cards, chunks, gaps, niche_stats, niches
from kbcore.qdrant import CARDS, CHUNKS, Qdrant

from .analysis import Card, Gap, Niche, now


def load_cards(engine: Engine, q: Qdrant) -> tuple[list[Card], dict[str, str]]:
    vecs = {p["payload"]["card_id"]: np.asarray(p["vector"]["dense"], dtype=np.float32)
            for p in q.scroll(CARDS, with_vectors=True)}
    out: list[Card] = []
    with engine.connect() as c:
        for r in c.execute(select(cards.c.id, cards.c.name, cards.c.summary, cards.c.kind, cards.c.source,
                                  cards.c.niche_tags, cards.c.published_at)):
            if r.id in vecs:
                pub = r.published_at
                if pub is not None and pub.tzinfo is None:
                    pub = pub.replace(tzinfo=UTC)
                out.append(Card(r.id, r.name, r.summary or "", r.kind, r.source, r.niche_tags or [], pub, vecs[r.id]))
        chunk_of = {cid: ch for ch, cid in c.execute(
            select(chunks.c.chunk_id, chunks.c.card_id).where(chunks.c.idx == 0))}
    return out, chunk_of


def save(engine: Engine, q: Qdrant | None, ns: list[Niche], gs: list[Gap]) -> None:
    ts = now()
    with engine.begin() as c:
        c.execute(update(cards).values(niche_id=None))
        c.execute(delete(gaps))
        c.execute(delete(niche_stats))
        c.execute(delete(niches))
        c.execute(insert(niches), [{
            "id": n.id, "name": n.name, "keywords": n.keywords, "size": n.size, "trend_slope": n.trend_slope,
            "trend": n.trend, "n_products": n.n_products, "n_complaints": n.n_complaints, "updated_at": ts,
        } for n in ns])
        stats = [{"niche_id": n.id, "month": m, "launches": v["launches"], "mentions": v["mentions"]}
                 for n in ns for m, v in n.series.items()]
        if stats:
            c.execute(insert(niche_stats), stats)
        for n in ns:
            c.execute(update(cards).where(cards.c.id.in_(n.card_ids)).values(niche_id=n.id))
        if gs:
            c.execute(insert(gaps), [{
                "id": g.id, "niche_id": g.niche_id, "title": g.title, "description": g.description,
                "score": g.score,
                "evidence_ids": {"complaints": g.evidence_ids, "closest_products": g.closest_products},
                "updated_at": ts,
            } for g in gs])
    if q is not None:
        for n in ns:  # lets M6 / agents filter chunks by niche
            q.set_payload(CHUNKS, {"niche_id": n.id}, n.card_ids)
