"""Draft a label for every example with the hosted model and the rubric anchors. Resumable: rerun to continue.

Drafts are NOT ground truth. review.py is where a person checks them.
"""

import argparse
import sys

from pydantic import ValidationError

from common.llm import parse_json
from common.rubrics import load_rubric
from common.scoring import ScoreOutput, resolve_ids, system_prompt
from common_io import LABELLED, RAW, read_jsonl, write_jsonl
from hosted import Chat, Quota


def clean(content: str, row: dict) -> dict | None:
    """Same evidence rule as at run time: invented ids are removed; nothing left means abstain."""
    try:
        out = ScoreOutput.model_validate(parse_json(content))
    except (ValueError, ValidationError):
        return None
    ids = resolve_ids(out.evidence_ids, {e["evidence_id"] for e in row["evidence"]})
    if not ids:
        return {"score": 0.0, "confidence": 0.0, "evidence_ids": [], "reason": out.reason or "No supporting evidence."}
    return {"score": round(out.score * 2) / 2, "confidence": round(out.confidence, 2), "evidence_ids": ids,
            "reason": out.reason}


def hosted_system(row: dict) -> str:
    rubric = load_rubric(row["dimension"], int(row["rubric_version"].split("@v")[1]))
    return system_prompt(row["dimension"], row["rubric_version"], rubric["anchors"])


def draft(rows: list[dict], done: list[dict], chat, save, limit: int | None = None) -> list[dict]:
    have = {r["id"] for r in done}
    todo = [r for r in rows if r["id"] not in have]
    # test rows first: they are the ones that must be hand-checked
    todo.sort(key=lambda r: r["split"] != "test")
    for n, row in enumerate(todo[:limit], 1):
        label, raw = None, ""
        for _ in range(2):
            raw = chat(hosted_system(row), row["user"])["content"]
            label = clean(raw, row)
            if label:
                break
        if not label:
            print(f"skipped {row['id']}: no valid JSON", file=sys.stderr)
            continue
        done.append({**row, "label": label, "raw": raw[:2000], "drafted_by": chat.model, "checked_by": None})
        save(done)
        print(f"{n}/{len(todo)} {row['id']} -> {label['score']}", flush=True)
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--model", default="")
    a = ap.parse_args()
    chat = Chat(model=a.model)
    if not chat.key:
        sys.exit("LLM_API_KEY is not set (put it in .env)")
    rows = read_jsonl(RAW)
    try:
        done = draft(rows, read_jsonl(LABELLED), chat, lambda d: write_jsonl(LABELLED, d), a.limit)
    except Quota as e:
        sys.exit(f"stopped: {e}. Progress is saved; run the same command again later.")
    print(f"{len(done)}/{len(rows)} labelled")


if __name__ == "__main__":
    main()
