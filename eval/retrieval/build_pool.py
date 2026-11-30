"""Pool candidates for labelling: union of the top-10 cards from every retrieval mode, per query.

    python eval/retrieval/build_pool.py   (needs Postgres + Qdrant with the KB loaded)

Writes eval/retrieval/pool.md, a readable list to judge relevance by hand. Pooling across modes
avoids biasing the labels toward one method.
"""

import os
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "services" / "kb"))

from kbcore.db import make_engine  # noqa: E402
from kbcore.qdrant import Qdrant  # noqa: E402
from src.models import SearchRequest  # noqa: E402
from src.repo import KBRepo  # noqa: E402
from src.search import Searcher  # noqa: E402

MODES = ["dense", "sparse", "hybrid", "hybrid_rerank"]


def main() -> None:
    qs = yaml.safe_load((HERE / "queries.yaml").read_text(encoding="utf-8"))["queries"]
    s = Searcher(Qdrant(os.getenv("QDRANT_URL", "http://localhost:6333")))
    repo = KBRepo(make_engine())
    lines = ["# Candidate pool for relevance labelling", ""]
    for q in qs:
        seen: dict[str, set[str]] = {}
        for m in MODES:
            for ev in s.search(SearchRequest(query=q["text"], k=10, mode=m, max_per_card=1)):
                seen.setdefault(ev.card_id, set()).add(m)
        lines += [f"## {q['id']}: {q['text']}", ""]
        for cid, modes in seen.items():
            c = repo.card(cid)
            lines.append(f"- `{cid}` [{c['source']}/{c['kind']}] **{c['name'][:60]}**: {c['summary'][:140]}"
                         f" _(found by {len(modes)} modes)_")
        lines.append("")
    (HERE / "pool.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {HERE / 'pool.md'}")


if __name__ == "__main__":
    main()
