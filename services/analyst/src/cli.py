"""python -m src.cli analyse [--k 30] [--report out.md]   (CronJob after ingestion)"""

import argparse
import json
import os
import sys
from pathlib import Path

from kbcore.db import make_engine
from kbcore.qdrant import Qdrant

from .analysis import build_niches, find_gaps
from .store import load_cards, save


def report(ns, gs) -> str:
    lines = ["# Niches and gaps", "", "| Niche | Size | Products | Complaints | Growth | Trend |",
             "|---|---|---|---|---|---|"]
    for n in sorted(ns, key=lambda n: -n.size):
        lines.append(f"| {n.name} | {n.size} | {n.n_products} | {n.n_complaints} | {n.growth:+.2f} | {n.trend} |")
    lines += ["", "## Top gaps", ""]
    for g in gs[:10]:
        lines.append(f"- **{g.title}** (score {g.score}): {g.description[:240]}  \n  evidence: "
                     f"{', '.join(g.evidence_ids)}; closest products: "
                     f"{', '.join(p['name'] + ' (' + str(p['similarity']) + ')' for p in g.closest_products)}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    a_ = sub.add_parser("analyse")
    a_.add_argument("--k", type=int)
    a_.add_argument("--report")
    a = p.parse_args(argv)
    engine, q = make_engine(), Qdrant(os.getenv("QDRANT_URL", "http://localhost:6333"))
    cs, chunk_of = load_cards(engine, q)
    ns = build_niches(cs, k=a.k)
    gs = find_gaps(cs, ns, chunk_of)
    save(engine, q, ns, gs)
    print(json.dumps({"cards": len(cs), "niches": len(ns), "gaps": len(gs),
                      "trends": {t: sum(n.trend == t for n in ns) for t in ("rising", "flat", "saturated")}}))
    if a.report:
        Path(a.report).write_text(report(ns, gs), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
