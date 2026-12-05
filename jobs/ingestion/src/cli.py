"""M6i command line.

    python -m src.cli migrate                      # alembic upgrade head (kb database)
    python -m src.cli run [--source hn] [--limit N]
    python -m src.cli snapshot --out data/snapshots/cards.jsonl.gz
    python -m src.cli load-snapshot --path data/snapshots/cards.jsonl.gz
    python -m src.cli load-raw --path data/raw/items.jsonl   # raw JSONL from the scouts' jsonl sink
    python -m src.cli stats
    python -m src.cli repair                      # re-index cards missing from Qdrant
"""

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql

from kbcore.db import card_sources, cards, chunks, make_engine, raw_items
from kbcore.qdrant import CARDS, CHUNKS, Qdrant

from .pipeline import Ingestor

HERE = Path(__file__).resolve().parent.parent


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(HERE / "alembic.ini"))
    cfg.set_main_option("script_location", str(HERE / "migrations"))
    command.upgrade(cfg, "head")


def stats(engine, q: Qdrant) -> dict:
    with engine.connect() as c:
        by_source = dict(c.execute(select(cards.c.source, func.count()).group_by(cards.c.source)).all())
        by_kind = dict(c.execute(select(cards.c.kind, func.count()).group_by(cards.c.kind)).all())
        q_plat = select(card_sources.c.platform, func.count()).group_by(card_sources.c.platform)
        platforms = dict(c.execute(q_plat).all())
        pending = c.execute(select(func.count()).where(raw_items.c.processed.is_(False))).scalar()
    return {"cards": sum(by_source.values()), "by_source": by_source, "by_kind": by_kind,
            "card_sources_by_platform": platforms, "raw_pending": pending, "chunks_indexed": q.count(CHUNKS)}


def load_raw(engine, path: Path) -> int:
    rows = []
    now = datetime.now(UTC)
    for line in path.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        d["published_at"] = datetime.fromisoformat(d["published_at"]) if d.get("published_at") else None
        rows.append({**d, "fetched_at": now, "processed": False})
    n = 0
    with engine.begin() as conn:
        for i in range(0, len(rows), 500):
            stmt = postgresql.insert(raw_items).values(rows[i:i + 500]).on_conflict_do_nothing(
                index_elements=["source", "external_id"])
            n += len(conn.execute(stmt.returning(raw_items.c.id)).all())
    return n


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    r = sub.add_parser("run")
    r.add_argument("--source")
    r.add_argument("--limit", type=int)
    s = sub.add_parser("snapshot")
    s.add_argument("--out", default="data/snapshots/cards.jsonl.gz")
    ls = sub.add_parser("load-snapshot")
    ls.add_argument("--path", default="data/snapshots/cards.jsonl.gz")
    lr = sub.add_parser("load-raw")
    lr.add_argument("--path", required=True)
    sub.add_parser("stats")
    pr = sub.add_parser("prune", help="delete complaint cards that fail the quality rule")
    pr.add_argument("--keep-from", help="a file whose card ids must be kept (e.g. the retrieval labels)")
    sub.add_parser("repair", help="re-index cards that have no vectors in Qdrant")
    rs = sub.add_parser("reset", help="delete all cards + vectors and mark raw items unprocessed")
    rs.add_argument("--yes", action="store_true", required=True)
    a = p.parse_args(argv)

    if a.cmd == "migrate":
        migrate()
        return 0
    engine = make_engine()
    q = Qdrant(os.getenv("QDRANT_URL", "http://localhost:6333"))
    if a.cmd == "run":
        st = Ingestor(engine, q).run(source=a.source, limit=a.limit)
        print(json.dumps({k: v for k, v in st.__dict__.items() if k != "card_ids"}))
    elif a.cmd == "snapshot":
        print(f"exported {Ingestor(engine, q).export_snapshot(Path(a.out))} cards to {a.out}")
    elif a.cmd == "load-snapshot":
        st = Ingestor(engine, q).import_snapshot(Path(a.path))
        print(f"snapshot: {st.processed} cards read, {st.added} added")
    elif a.cmd == "load-raw":
        print(f"inserted {load_raw(engine, Path(a.path))} raw items")
    elif a.cmd == "repair":
        print(f"repaired {Ingestor(engine, q).repair()} cards")
    elif a.cmd == "prune":
        labelled = Path(a.keep_from).read_text(encoding="utf-8") if a.keep_from else ""
        keep = set(re.findall(r"card_[0-9a-f]{10}", labelled))
        print(f"pruned {Ingestor(engine, q).prune(keep)} generic complaint cards")
    elif a.cmd == "stats":
        print(json.dumps(stats(engine, q), indent=2))
    elif a.cmd == "reset":
        with engine.begin() as c:
            for t in (chunks, card_sources, cards):
                c.execute(t.delete())
            c.execute(raw_items.update().values(processed=False))
        for col in (CHUNKS, CARDS):
            if q.exists(col):
                q.c.delete(f"{q.url}/collections/{col}")
        print("reset done: cards, chunks, card_sources and vectors deleted; raw items kept")
    return 0


if __name__ == "__main__":
    sys.exit(main())
