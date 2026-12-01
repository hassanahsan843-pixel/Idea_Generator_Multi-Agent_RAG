"""Retrieval quality for M6: Recall@5, Recall@10, MRR@10, nDCG@10 per retrieval mode, at card level.

    python eval/retrieval/run_eval.py                    # all modes -> eval/results/retrieval.json + .md
    python eval/retrieval/run_eval.py --save-baseline    # also store eval/retrieval/baseline.json

Needs Postgres + Qdrant with the KB loaded (e.g. `python -m src.cli load-snapshot` in jobs/ingestion).
"""

import argparse
import json
import math
import os
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "services" / "kb"))

MODES = ["dense", "sparse", "hybrid", "hybrid_rerank"]
K = 10


def metrics_for(ranked: list[str], relevant: set[str]) -> dict[str, float]:
    hits = [1 if c in relevant else 0 for c in ranked[:K]]
    rr = next((1 / (i + 1) for i, h in enumerate(hits) if h), 0.0)
    dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits))
    idcg = sum(1 / math.log2(i + 2) for i in range(min(len(relevant), K)))
    return {
        "recall@5": sum(hits[:5]) / len(relevant),
        "recall@10": sum(hits) / len(relevant),
        "mrr@10": rr,
        "ndcg@10": dcg / idcg if idcg else 0.0,
    }


def evaluate(modes: list[str]) -> dict:
    from kbcore.qdrant import Qdrant
    from src.models import SearchRequest
    from src.search import Searcher

    qs = yaml.safe_load((HERE / "queries.yaml").read_text(encoding="utf-8"))
    scored = [q for q in qs["queries"] if q.get("relevant")]
    s = Searcher(Qdrant(os.getenv("QDRANT_URL", "http://localhost:6333")))
    s.search(SearchRequest(query="warm up the models", k=1, mode="hybrid_rerank"))  # exclude model load time
    out: dict = {"generated_at": datetime.now(UTC).isoformat(), "queries_version": qs["version"],
                 "n_queries": len(qs["queries"]), "n_scored": len(scored), "k": K, "modes": {}}
    for mode in modes:
        per_q, lat = {}, []
        for q in scored:
            t0 = time.perf_counter()
            items = s.search(SearchRequest(query=q["text"], k=K, mode=mode, max_per_card=1))
            lat.append((time.perf_counter() - t0) * 1000)
            per_q[q["id"]] = metrics_for([e.card_id for e in items], set(q["relevant"]))
        avg = {m: round(statistics.mean(v[m] for v in per_q.values()), 4) for m in next(iter(per_q.values()))}
        avg["latency_p50_ms"] = round(statistics.median(lat), 1)
        out["modes"][mode] = {"mean": avg, "per_query": per_q}
    return out


def to_markdown(r: dict) -> str:
    lines = [f"# Retrieval results ({r['n_scored']} scored queries of {r['n_queries']}, card level, k={r['k']})", "",
             "| Mode | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | p50 latency (ms) |", "|---|---|---|---|---|---|"]
    for mode, v in r["modes"].items():
        m = v["mean"]
        lines.append(f"| {mode} | {m['recall@5']:.3f} | {m['recall@10']:.3f} | {m['mrr@10']:.3f} | "
                     f"{m['ndcg@10']:.3f} | {m['latency_p50_ms']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--modes", nargs="*", default=MODES)
    p.add_argument("--save-baseline", action="store_true")
    a = p.parse_args()
    r = evaluate(a.modes)
    res = ROOT / "eval" / "results"
    res.mkdir(parents=True, exist_ok=True)
    (res / "retrieval.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
    (res / "retrieval.md").write_text(to_markdown(r), encoding="utf-8")
    print(to_markdown(r))
    if a.save_baseline:
        base = {mode: v["mean"] for mode, v in r["modes"].items()}
        (HERE / "baseline.json").write_text(json.dumps(base, indent=2), encoding="utf-8")
        print(f"baseline saved to {HERE / 'baseline.json'}")


if __name__ == "__main__":
    main()
