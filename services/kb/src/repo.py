"""Read side of the KB in Postgres: evidence lookup, evidence statistics, coverage and freshness."""

from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from kbcore.db import card_sources, cards, chunks, ingestion_runs

from .models import EvidenceStats


def _iso(d):
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d.isoformat()


class KBRepo:
    def __init__(self, engine: Engine):
        self.engine = engine

    def ping(self) -> None:
        with self.engine.connect() as c:
            c.exec_driver_sql("SELECT 1")

    def index_version(self) -> str:
        """Changes whenever an ingestion run finishes -> retrieval cache keys change with it."""
        with self.engine.connect() as c:
            last = c.execute(select(func.max(ingestion_runs.c.finished_at))).scalar()
            n = c.execute(select(func.count()).select_from(cards)).scalar()
        return f"{n}@{_iso(last) or 'none'}"

    def evidence(self, ids: list[str]) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(
                select(chunks.c.chunk_id, chunks.c.card_id, chunks.c.text, cards.c.name, cards.c.source,
                       cards.c.url, cards.c.kind, cards.c.published_at, cards.c.niche_tags)
                .join(cards, cards.c.id == chunks.c.card_id).where(chunks.c.chunk_id.in_(ids))).all()
            plats: dict[str, set[str]] = {}
            card_ids = list({r.card_id for r in rows})
            for cid, p in c.execute(select(card_sources.c.card_id, card_sources.c.platform)
                                    .where(card_sources.c.card_id.in_(card_ids))):
                plats.setdefault(cid, set()).add(p)
        now = datetime.now(UTC).isoformat()
        return [{
            "evidence_id": r.chunk_id, "card_id": r.card_id, "quote": r.text, "source": r.source, "url": r.url,
            "retrieved_at": now, "name": r.name, "kind": r.kind, "niche_tags": r.niche_tags,
            "platforms": sorted(plats.get(r.card_id, {r.source})), "published_at": _iso(r.published_at),
        } for r in rows]

    def card(self, card_id: str) -> dict | None:
        with self.engine.connect() as c:
            row = c.execute(select(cards).where(cards.c.id == card_id)).first()
            if not row:
                return None
            srcs = c.execute(select(card_sources.c.platform, card_sources.c.url, card_sources.c.published_at)
                             .where(card_sources.c.card_id == card_id)).all()
            ch = c.execute(select(chunks.c.chunk_id).where(chunks.c.card_id == card_id).order_by(chunks.c.idx)).all()
        d = dict(row._mapping)
        d.pop("norm_name", None)
        d["published_at"], d["fetched_at"] = _iso(d["published_at"]), _iso(d["fetched_at"])
        d["sources"] = [{"platform": p, "url": u, "published_at": _iso(pa)} for p, u, pa in srcs]
        d["evidence_ids"] = [x for (x,) in ch]
        return d

    def evidence_stats(self, ids: list[str]) -> EvidenceStats:
        """Inputs for the M11 evidence gate: independent sources and platforms behind a set of evidence ids."""
        ev = self.evidence(ids)
        found = {e["evidence_id"] for e in ev}
        card_ids = sorted({e["card_id"] for e in ev})
        with self.engine.connect() as c:
            srcs = c.execute(select(card_sources.c.platform, card_sources.c.url)
                             .where(card_sources.c.card_id.in_(card_ids))).all() if card_ids else []
        kinds = Counter(e["kind"] for e in {e["card_id"]: e for e in ev}.values())
        dates = sorted(e["published_at"] for e in ev if e["published_at"])
        return EvidenceStats(
            n_evidence=len(found), n_cards=len(card_ids), n_sources=len({u for _, u in srcs}),
            n_platforms=len({p for p, _ in srcs}), platforms=sorted({p for p, _ in srcs}),
            n_products=kinds.get("product", 0), n_complaints=kinds.get("complaint", 0),
            missing_ids=[i for i in ids if i not in found],
            newest=dates[-1] if dates else None, oldest=dates[0] if dates else None,
        )

    def coverage(self) -> dict:
        with self.engine.connect() as c:
            by_source = dict(c.execute(select(cards.c.source, func.count()).group_by(cards.c.source)).all())
            by_kind = dict(c.execute(select(cards.c.kind, func.count()).group_by(cards.c.kind)).all())
            tags: Counter = Counter()
            for (t,) in c.execute(select(cards.c.niche_tags)):
                tags.update(t or [])
            months: Counter = Counter()
            for (p,) in c.execute(select(cards.c.published_at).where(cards.c.published_at.is_not(None))):
                months[p.strftime("%Y-%m")] += 1
            multi = c.execute(select(func.count()).select_from(
                select(card_sources.c.card_id).group_by(card_sources.c.card_id)
                .having(func.count(func.distinct(card_sources.c.platform)) > 1).subquery())).scalar()
        total = sum(by_source.values())
        return {
            "cards": total, "by_source": by_source, "by_kind": by_kind,
            "by_niche_tag": dict(tags.most_common()), "multi_platform_cards": multi,
            "untagged_share": round(tags.get("other", 0) / total, 3) if total else 0.0,
            "by_month": dict(sorted(months.items())[-24:]),
        }

    def freshness(self) -> dict:
        now = datetime.now(UTC)
        out: dict = {"generated_at": now.isoformat(), "sources": {}}
        with self.engine.connect() as c:
            for src, newest_pub, newest_fetch, n in c.execute(
                    select(cards.c.source, func.max(cards.c.published_at), func.max(cards.c.fetched_at), func.count())
                    .group_by(cards.c.source)):
                out["sources"][src] = {"cards": n, "newest_published": _iso(newest_pub),
                                       "last_fetched": _iso(newest_fetch)}
            total = c.execute(select(func.count()).select_from(cards)).scalar() or 0
            for days in (30, 90, 365):
                n = c.execute(select(func.count()).where(cards.c.published_at >= now - timedelta(days=days))).scalar()
                out[f"published_last_{days}d_share"] = round(n / total, 3) if total else 0.0
            last = c.execute(select(ingestion_runs).order_by(ingestion_runs.c.started_at.desc()).limit(1)).first()
        out["last_ingestion"] = {k: _iso(v) if isinstance(v, datetime) else v
                                 for k, v in dict(last._mapping).items()} if last else None
        return out
