"""Write JSON Schema files for the shared models into schemas/ (Guide section 2: keep schema files in the repo)."""

import json
import sys
from pathlib import Path

from pydantic import BaseModel

from .schemas import DimensionScore, EvidenceItem, IdeaCard, Profile, TraceRecord, Verdict, VerdictRequest

MODELS: dict[str, type[BaseModel]] = {
    "idea_card": IdeaCard,
    "profile": Profile,
    "evidence_item": EvidenceItem,
    "dimension_score": DimensionScore,
    "verdict_request": VerdictRequest,
    "verdict": Verdict,
    "trace_record": TraceRecord,
}


def main(out: str = "schemas") -> None:
    d = Path(out)
    d.mkdir(parents=True, exist_ok=True)
    for name, model in MODELS.items():
        (d / f"{name}.schema.json").write_text(json.dumps(model.model_json_schema(), indent=2) + "\n")
    print(f"wrote {len(MODELS)} schemas to {d}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
