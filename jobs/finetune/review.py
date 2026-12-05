"""Hand-check drafted labels, one at a time. Only a person should run this: it records your name on each label.

    python review.py --who hussain      # your half of the 60 (the other member uses --who ahsan)
"""

import argparse
from collections import defaultdict

from common.rubrics import load_rubric
from common_io import LABELLED, read_jsonl, write_jsonl

MEMBERS = ("hussain", "ahsan")


def selection(rows: list[dict], who: str, per_member: int = 30) -> list[dict]:
    """A fixed share of TEST rows per member, taken in turn from every dimension."""
    by_dim = defaultdict(list)
    for r in sorted((r for r in rows if r["split"] == "test"), key=lambda r: r["id"]):
        by_dim[r["dimension"]].append(r)
    mixed = []
    while any(by_dim.values()):
        mixed += [by_dim[d].pop(0) for d in sorted(by_dim) if by_dim[d]]
    # blocks of six (one per dimension) alternate between members
    mine = [r for i, r in enumerate(mixed) if (i // 6) % 2 == MEMBERS.index(who)]
    return mine[:per_member]


def apply(row: dict, answer: str, who: str, ids_answer: str = "") -> bool:
    """'' accepts the draft; a number replaces the score. Returns False if the answer is not usable."""
    label = dict(row["label"])
    if answer:
        try:
            score = float(answer)
        except ValueError:
            return False
        if not 0 <= score <= 5 or score * 2 != int(score * 2):
            return False
        label["score"] = score
    if ids_answer:
        ids = [row["evidence"][int(n) - 1]["evidence_id"] for n in ids_answer.split(",")
               if n.strip().isdigit() and 0 < int(n) <= len(row["evidence"])]
        label["evidence_ids"] = ids
        if not ids:
            label.update(score=0.0, confidence=0.0)
    row["changed"] = label != row["label"]
    row["draft_label"] = row.get("draft_label", row["label"])
    row["label"], row["checked_by"] = label, who
    return True


def show(row: dict) -> None:
    rubric = load_rubric(row["dimension"])
    print("\n" + "=" * 90)
    print(f"IDEA: {row['idea']}\nDIMENSION: {row['dimension']} - {rubric['question']}")
    for k, v in sorted(rubric["anchors"].items(), reverse=True):
        print(f"  {k}: {v}")
    print(f"STUDENT: {row['student']}\nFEATURES: {row['features']}")
    for n, e in enumerate(row["evidence"], 1):
        print(f"  [{n}] ({e['source']}) {e['quote'][:300]}")
    label = row["label"]
    cited = [n for n, e in enumerate(row["evidence"], 1) if e["evidence_id"] in label["evidence_ids"]]
    print(f"\nDRAFT score={label['score']} cites={cited}\nreason: {label['reason']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--who", required=True, choices=MEMBERS)
    a = ap.parse_args()
    rows = read_jsonl(LABELLED)
    todo = [r for r in selection(rows, a.who) if not r["checked_by"]]
    for n, row in enumerate(todo, 1):
        show(row)
        print(f"({n}/{len(todo)})")
        while True:
            answer = input("Enter = agree, or type your score (0-5, halves ok), q = quit: ").strip()
            if answer == "q":
                return
            ids = input("Enter = keep cited evidence, or the numbers that support your score (e.g. 1,3; none = 0): ")
            if apply(row, answer, a.who, ids.strip()):
                break
            print("Not a valid score.")
        write_jsonl(LABELLED, rows)
    print("All your labels are checked. Commit jobs/finetune/data/labelled.jsonl.")


if __name__ == "__main__":
    main()
