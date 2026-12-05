"""Small file helpers and the dataset's fixed paths."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA = HERE / "data"
RAW = DATA / "examples.jsonl"  # unlabelled (idea, evidence, dimension)
LABELLED = DATA / "labelled.jsonl"  # drafts, then hand-checked in place


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)  # a crash never leaves half a file of hand-checked labels
