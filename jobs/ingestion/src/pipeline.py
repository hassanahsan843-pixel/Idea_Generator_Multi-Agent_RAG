"""M6i: pending raw items -> idea cards -> chunks -> embeddings -> Qdrant + Postgres.

Repeatable without duplicates:
  * raw items are unique on (source, external_id) and marked processed;
  * card ids are deterministic (hash of source + external id); inserts are ON CONFLICT DO NOTHING;
  * Qdrant point ids are uuid5(chunk_id), so re-upserting overwrites instead of adding.
Duplicates:
  * same URL already carded            -> skipped (counted as merged)
  * same product name + similar text   -> merged: one card, another card_sources row (multi-platform evidence)
  * near-identical text, same source   -> dropped
"""

import gzip
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.engine import Engine

from kbcore.db import card_sources, cards, chunks, ingestion_runs, raw_items
from kbcore.qdrant import CARDS, CHUNKS, Qdrant, point_id

from .extract import chunk, is_useful_complaint, to_card

MERGE_SIM = 0.85
DROP_SIM = 0.97
BATCH = 128


@dataclass
class Embedder:
    dense: Callable[[list[str]], list[list[float]]]
    sparse: Callable[[list[str]], list[dict]]


@dataclass
class RunStats:
    run_id: str
    processed: int = 0
    added: int = 0
    merged: int = 0
    dropped: int = 0
    card_ids: list[str] = field(default_factory=list)


def default_embedder() -> Embedder:
    from kbcore.embed import embed_dense, embed_sparse

    return Embedder(embed_dense, embed_sparse)


def _ts(d: datetime | None) -> int | None:
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return int(d.timestamp())


def card_vector_text(c: dict) -> str:
    return f"{c['name']}. {c['summary']}. {c['problem']}".strip()


class Ingestor:
    def __init__(self, engine: Engine, qdrant: Qdrant, embedder: Embedder | None = None):
        self.engine = engine
        self.q = qdrant
        self.emb = embedder or default_embedder()
        self._ins = postgresql.insert if engine.dialect.name == "postgresql" else sqlite.insert

    # ----------------------------------------------------------------- public
    def run(self, source: str | None = None, limit: int | None = None, trigger: str = "cron",
            run_id: str | None = None) -> RunStats:
        self.q.ensure_collections()
        stats = RunStats(run_id=run_id or f"ing_{uuid.uuid4().hex[:12]}")
        with self.engine.begin() as conn:
            conn.execute(insert(ingestion_runs).values(
                run_id=stats.run_id, source=source, trigger=trigger, started_at=datetime.now(UTC)))
        error = None
        try:
            while limit is None or stats.processed < limit:
                n = BATCH if limit is None else min(BATCH, limit - stats.processed)
                with self.engine.connect() as conn:
                    q = select(raw_items).where(raw_items.c.processed.is_(False)).order_by(raw_items.c.id).limit(n)
                    if source:
                        q = q.where(raw_items.c.source == source)
                    rows = [dict(r._mapping) for r in conn.execute(q)]
                if not rows:
                    break
                self._process_batch(rows, stats)
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            raise
        finally:
            with self.engine.begin() as conn:
                conn.execute(update(ingestion_runs).where(ingestion_runs.c.run_id == stats.run_id).values(
                    finished_at=datetime.now(UTC), processed=stats.processed, added=stats.added,
                    merged=stats.merged, dropped=stats.dropped, error=error))
        return stats

    # ---------------------------------------------------------------- batches
    def _process_batch(self, batch: list[dict], stats: RunStats) -> None:
        rows = [r for r in batch if is_useful_complaint(r)]
        stats.dropped += len(batch) - len(rows)
        stats.processed += len(batch) - len(rows)
        if not rows:
            self._mark_processed(batch)
            return
        drafts = [to_card(r) for r in rows]
        vecs = np.asarray(self.emb.dense([card_vector_text(c) for c in drafts]), dtype=np.float32)

        with self.engine.connect() as conn:
            urls = {c["url"] for c in drafts}
            url_owner = dict(conn.execute(select(cards.c.url, cards.c.id).where(cards.c.url.in_(urls))).all())
            names = {c["norm_name"] for c in drafts if len(c["norm_name"]) >= 4}
            name_owner: dict[str, list[str]] = {}
            for nn, cid in conn.execute(select(cards.c.norm_name, cards.c.id).where(
                    cards.c.norm_name.in_(names), cards.c.kind == "product")):
                name_owner.setdefault(nn, []).append(cid)
            src_urls = {u for (u,) in conn.execute(select(card_sources.c.url).where(card_sources.c.url.in_(urls)))}

        # vectors of existing same-name cards (for merge decisions)
        cand_ids = sorted({cid for ids in name_owner.values() for cid in ids})
        cand_vec = {p["payload"]["card_id"]: np.asarray(p["vector"]["dense"], dtype=np.float32)
                    for p in (self.q.retrieve(CARDS, [point_id(c) for c in cand_ids], with_vectors=True)
                              if cand_ids else [])}
        # nearest existing card from the same source (for near-duplicate drops)
        nearest = self.q.query_batch(CARDS, [{
            "query": v.tolist(), "using": "dense", "limit": 1, "with_payload": True,
            "filter": {"must": [{"key": "source", "match": {"value": c["source"]}}]},
        } for c, v in zip(drafts, vecs, strict=True)])

        new_cards, new_sources, merged_ids = [], [], []
        batch_by_name: dict[str, tuple[str, np.ndarray]] = {}
        batch_vecs: list[tuple[str, str, np.ndarray]] = []  # (source, card_id, vec)
        for raw, c, v, near in zip(rows, drafts, vecs, nearest, strict=True):
            src_row = {"platform": c["source"], "url": c["url"], "raw_item_id": raw["id"],
                       "published_at": raw.get("published_at"), "fetched_at": raw["fetched_at"]}
            if c["url"] in url_owner or c["url"] in src_urls:
                stats.merged += 1
                continue
            src_urls.add(c["url"])
            target = None
            if c["kind"] == "product" and len(c["norm_name"]) >= 4:
                for cid in name_owner.get(c["norm_name"], []):
                    if cid in cand_vec and float(cand_vec[cid] @ v) >= MERGE_SIM:
                        target = cid
                        break
                if target is None and c["norm_name"] in batch_by_name:
                    cid, bv = batch_by_name[c["norm_name"]]
                    if float(bv @ v) >= MERGE_SIM:
                        target = cid
            if target:
                new_sources.append({**src_row, "card_id": target})
                merged_ids.append(target)
                stats.merged += 1
                continue
            dup = (near and near[0]["score"] >= DROP_SIM) or any(
                s == c["source"] and float(bv @ v) >= DROP_SIM for s, _, bv in batch_vecs)
            if dup:
                stats.dropped += 1
                continue
            c["fetched_at"] = raw["fetched_at"]
            new_cards.append((c, v))
            new_sources.append({**src_row, "card_id": c["id"]})
            batch_by_name.setdefault(c["norm_name"], (c["id"], v))
            batch_vecs.append((c["source"], c["id"], v))

        self._write(new_cards, new_sources)
        self._mark_processed(batch)
        if merged_ids:
            self._refresh_platforms(sorted(set(merged_ids)))
        stats.processed += len(rows)
        stats.added += len(new_cards)
        stats.card_ids.extend(c["id"] for c, _ in new_cards)

    def _mark_processed(self, rows: list[dict]) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(raw_items).where(raw_items.c.id.in_([r["id"] for r in rows])).values(processed=True))

    def prune(self, keep: set[str]) -> int:
        """Delete complaint cards that fail the current quality rule (cards in `keep` stay). Returns how many."""
        with self.engine.connect() as conn:
            rows = conn.execute(select(cards.c.id, cards.c.source, cards.c.kind, cards.c.text, cards.c.metadata)
                                .where(cards.c.kind == "complaint", cards.c.source != "github")).all()
            topical = {cid for (cid,) in conn.execute(
                select(card_sources.c.card_id).join(raw_items, raw_items.c.id == card_sources.c.raw_item_id)
                .where(raw_items.c.metadata["topic"].as_string().is_not(None)))}
        bad = [r.id for r in rows if r.id not in keep and r.id not in topical
               and not is_useful_complaint({"kind": r.kind, "source": r.source, "text": r.text, "metadata": {}})]
        for i in range(0, len(bad), BATCH):
            part = bad[i:i + BATCH]
            with self.engine.begin() as conn:
                for table in (chunks, card_sources):
                    conn.execute(table.delete().where(table.c.card_id.in_(part)))
                conn.execute(cards.delete().where(cards.c.id.in_(part)))
            self.q.delete_cards(part)
        return len(bad)

    def _write(self, new_cards: list[tuple[dict, np.ndarray]], new_sources: list[dict]) -> None:
        """Vectors first, rows second. Qdrant upserts are idempotent, and a card only counts as ingested once its
        Postgres row exists, so a crash between the two steps is repaired by simply running again.
        (The opposite order lost one batch of vectors when a pod was OOM-killed.)"""
        all_chunks = [ch for c, _ in new_cards for ch in chunk(c)]
        if new_cards:
            self._index(new_cards, all_chunks)
            with self.engine.begin() as conn:
                conn.execute(self._ins(cards).values([c for c, _ in new_cards]).on_conflict_do_nothing())
                conn.execute(self._ins(chunks).values(all_chunks).on_conflict_do_nothing())
        if new_sources:
            with self.engine.begin() as conn:
                conn.execute(self._ins(card_sources).values(new_sources).on_conflict_do_nothing(
                    index_elements=["card_id", "url"]))

    def _index(self, new_cards: list[tuple[dict, np.ndarray]], all_chunks: list[dict]) -> None:
        by_id = {c["id"]: c for c, _ in new_cards}
        texts = [ch["text"] for ch in all_chunks]
        dense, sparse = self.emb.dense(texts), self.emb.sparse(texts)
        self.q.upsert(CHUNKS, [{
            "id": point_id(ch["chunk_id"]),
            "vector": {"dense": d, "bm25": s},
            "payload": self._payload(by_id[ch["card_id"]], ch),
        } for ch, d, s in zip(all_chunks, dense, sparse, strict=True)])
        self.q.upsert(CARDS, [{
            "id": point_id(c["id"]), "vector": {"dense": v.tolist()},
            "payload": {"card_id": c["id"], "source": c["source"], "kind": c["kind"], "name": c["name"],
                        "published_ts": _ts(c.get("published_at"))},
        } for c, v in new_cards])

    def repair(self) -> int:
        """Re-index cards that exist in Postgres but have no vector in Qdrant. Returns how many were fixed."""
        self.q.ensure_collections()
        indexed = {p["payload"]["card_id"] for p in self.q.scroll(CARDS)}
        with self.engine.connect() as conn:
            rows = [dict(r._mapping) for r in conn.execute(select(cards))]
        todo = [r for r in rows if r["id"] not in indexed]
        for i in range(0, len(todo), BATCH):
            part = todo[i:i + BATCH]
            vecs = np.asarray(self.emb.dense([card_vector_text(c) for c in part]), dtype=np.float32)
            self._index(list(zip(part, vecs, strict=True)), [ch for c in part for ch in chunk(c)])
        if todo:
            multi = self._multi_platform_cards()
            if multi:
                self._refresh_platforms(multi)
        return len(todo)

    @staticmethod
    def _payload(c: dict, ch: dict) -> dict[str, Any]:
        return {"chunk_id": ch["chunk_id"], "card_id": c["id"], "text": ch["text"], "name": c["name"],
                "source": c["source"], "platforms": [c["source"]], "kind": c["kind"],
                "niche_tags": c["niche_tags"], "url": c["url"], "published_ts": _ts(c.get("published_at"))}

    def _refresh_platforms(self, card_ids: list[str]) -> None:
        with self.engine.connect() as conn:
            rows = conn.execute(select(card_sources.c.card_id, card_sources.c.platform).where(
                card_sources.c.card_id.in_(card_ids))).all()
        plats: dict[str, set[str]] = {}
        for cid, p in rows:
            plats.setdefault(cid, set()).add(p)
        for cid, ps in plats.items():
            self.q.set_payload(CHUNKS, {"platforms": sorted(ps)}, [cid])

    # --------------------------------------------------------------- snapshot
    def export_snapshot(self, path: Path) -> int:
        path.parent.mkdir(parents=True, exist_ok=True)
        n = 0
        with self.engine.connect() as conn, gzip.open(path, "wt", encoding="utf-8") as f:
            srcs: dict[str, list[dict]] = {}
            for r in conn.execute(select(card_sources).order_by(card_sources.c.id)):
                d = dict(r._mapping)
                srcs.setdefault(d["card_id"], []).append(
                    {"platform": d["platform"], "url": d["url"], "published_at": d["published_at"],
                     "fetched_at": d["fetched_at"]})
            for r in conn.execute(select(cards).order_by(cards.c.id)):
                d = dict(r._mapping)
                d.pop("niche_id", None)
                d["sources"] = srcs.get(d["id"], [])
                f.write(json.dumps(d, default=lambda o: o.isoformat()) + "\n")
                n += 1
        return n

    def import_snapshot(self, path: Path) -> RunStats:
        """Restore cards from a snapshot (no internet needed). Existing cards are kept."""
        self.q.ensure_collections()
        stats = RunStats(run_id=f"snap_{uuid.uuid4().hex[:12]}")
        with self.engine.connect() as conn:
            have = {cid for (cid,) in conn.execute(select(cards.c.id))}
        todo: list[dict] = []
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                stats.processed += 1
                if d["id"] not in have:
                    todo.append(d)
        for i in range(0, len(todo), BATCH):
            part = todo[i:i + BATCH]
            vecs = np.asarray(self.emb.dense([card_vector_text(c) for c in part]), dtype=np.float32)
            new_cards, new_sources = [], []
            for d, v in zip(part, vecs, strict=True):
                sources = d.pop("sources")
                for k in ("published_at", "fetched_at"):
                    d[k] = datetime.fromisoformat(d[k]) if d.get(k) else None
                new_cards.append((d, v))
                for s in sources:
                    new_sources.append({"card_id": d["id"], "platform": s["platform"], "url": s["url"],
                                        "published_at": datetime.fromisoformat(s["published_at"])
                                        if s.get("published_at") else None,
                                        "fetched_at": datetime.fromisoformat(s["fetched_at"])})
            self._write(new_cards, new_sources)
            stats.added += len(new_cards)
        multi = self._multi_platform_cards()
        if multi:
            self._refresh_platforms(multi)
        return stats

    def _multi_platform_cards(self) -> list[str]:
        with self.engine.connect() as conn:
            q = (select(card_sources.c.card_id).group_by(card_sources.c.card_id)
                 .having(func.count(func.distinct(card_sources.c.platform)) > 1))
            return [cid for (cid,) in conn.execute(q)]
