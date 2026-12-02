"""Retrieval quality gate (Guide §8.1): fails when the production mode drops below the stored baseline.

Run in CI after loading the KB snapshot into Postgres + Qdrant:
    pytest eval/retrieval -q
Skips (does not pass silently) when no KB is reachable, so a missing service is visible in the output.
"""

import json
import os
from pathlib import Path

import httpx
import pytest

HERE = Path(__file__).resolve().parent
TOLERANCE = 0.02  # allow tiny run-to-run noise (ONNX threading)
GATED = ["recall@10", "ndcg@10"]


def _kb_up() -> bool:
    try:
        return httpx.get(os.getenv("QDRANT_URL", "http://localhost:6333") + "/readyz", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


@pytest.mark.skipif(not _kb_up(), reason="Qdrant with the KB is not reachable")
def test_hybrid_rerank_not_below_baseline():
    from run_eval import evaluate

    baseline = json.loads((HERE / "baseline.json").read_text(encoding="utf-8"))["hybrid_rerank"]
    now = evaluate(["hybrid_rerank"])["modes"]["hybrid_rerank"]["mean"]
    for m in GATED:
        assert now[m] >= baseline[m] - TOLERANCE, f"{m} dropped: {now[m]:.3f} < baseline {baseline[m]:.3f}"


def test_query_set_is_large_enough():
    import yaml

    qs = yaml.safe_load((HERE / "queries.yaml").read_text(encoding="utf-8"))["queries"]
    assert len(qs) >= 20
    assert sum(1 for q in qs if q.get("relevant")) >= 20
