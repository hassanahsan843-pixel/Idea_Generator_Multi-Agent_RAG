from pathlib import Path

import yaml

from common import DIMENSIONS

RUBRICS = Path(__file__).resolve().parents[3] / "rubrics"


def test_every_dimension_has_a_versioned_rubric_with_all_anchors_and_examples():
    for d in DIMENSIONS:
        doc = yaml.safe_load((RUBRICS / f"{d}@v1.yaml").read_text())
        assert doc["dimension"] == d and doc["version"] == 1
        assert sorted(doc["anchors"]) == [0, 1, 2, 3, 4, 5]
        assert sorted(e["score"] for e in doc["examples"]) == [0, 1, 2, 3, 4, 5]  # one worked example per level
        assert doc["output_schema"] == ["score", "confidence", "evidence_ids", "reason"]
