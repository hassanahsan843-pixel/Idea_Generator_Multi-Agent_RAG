"""labelled.jsonl -> train.jsonl / val.jsonl (chat format, Guide 6.1) and test.jsonl (hand-checked test rows only)."""

import json
import random

from common_io import DATA, LABELLED, read_jsonl, write_jsonl


def chat_row(r: dict) -> dict:
    return {"messages": [
        {"role": "system", "content": r["system"]},
        {"role": "user", "content": r["user"]},
        {"role": "assistant", "content": json.dumps(r["label"], ensure_ascii=False)},
    ]}


def export(rows: list[dict], val_share: float = 0.1, seed: int = 7) -> dict[str, list[dict]]:
    train_ideas = sorted({r["idea_id"] for r in rows if r["split"] == "train"})
    random.Random(seed).shuffle(train_ideas)
    val = set(train_ideas[: max(1, round(len(train_ideas) * val_share))])  # validation is split by idea too
    return {
        "train": [chat_row(r) for r in rows if r["split"] == "train" and r["idea_id"] not in val],
        "val": [chat_row(r) for r in rows if r["idea_id"] in val],
        "test": [r for r in rows if r["split"] == "test" and r["checked_by"]],
    }


def main() -> None:
    parts = export(read_jsonl(LABELLED))
    for name, rows in parts.items():
        write_jsonl(DATA / f"{name}.jsonl", rows)
        print(f"{name}: {len(rows)}")
    if len(parts["test"]) < 60:
        print("WARNING: fewer than 60 hand-checked test labels; run review.py before training and evaluating")


if __name__ == "__main__":
    main()
