"""Human labelling. Only a person should run this.

    python label.py --who hussain      # label on your own; do not look at the other member's file
    python label.py --who hussain --draft   # review the AI draft instead (recorded as such in label_methods.json)
    python label.py --resolve          # afterwards, together: settle disagreements -> final.json
"""

import argparse

from cases import LABELS, MEMBERS, load_json, load_set, save_json

KEYS = {"g": "GO", "p": "PIVOT", "n": "NO-GO", "i": "INSUFFICIENT_EVIDENCE"}


def ask(prompt: str, read=input, default: str | None = None) -> str | None:
    while True:
        answer = read(f"{prompt} [g]o [p]ivot [n]o-go [i]nsufficient evidence, [q]uit: ").strip().lower()
        if answer == "q":
            return None
        if answer == "" and default:
            return default
        if answer in KEYS:
            return KEYS[answer]


def record_method(previous: dict | None, from_draft: bool) -> dict:
    """How a member labelled. Once any label came from the AI draft, that stays on record."""
    method = "reviewed AI draft" if from_draft or (previous or {}).get("method") == "reviewed AI draft" else "blind"
    return {**(previous or {}), "method": method}


def merge(a: dict, b: dict) -> tuple[dict, list[str]]:
    """Agreements become final; disagreements are returned for discussion."""
    agreed = {k: a[k] for k in a if a.get(k) == b.get(k)}
    return agreed, sorted(k for k in a if k in b and a[k] != b[k])


def show(case: dict, profiles: dict) -> None:
    print("\n" + "-" * 80 + f"\n{case['id']}: {case['idea']}\nSTUDENT: {profiles[case['profile']]}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--who", choices=MEMBERS)
    group.add_argument("--resolve", action="store_true")
    ap.add_argument("--draft", action="store_true", help="review labels_ai_draft.json instead of labelling blind")
    a = ap.parse_args()
    data = load_set()
    by_id = {c["id"]: c for c in data["cases"]}
    if a.who:
        name = f"labels_{a.who}.json"
        labels = load_json(name, {})
        draft = load_json("labels_ai_draft.json", {}).get("labels", {}) if a.draft else {}
        methods = load_json("label_methods.json", {})
        methods[a.who] = record_method(methods.get(a.who), a.draft)
        todo = [c for c in data["cases"] if c["id"] not in labels]
        for n, case in enumerate(todo, 1):
            show(case, data["profiles"])
            suggestion = draft.get(case["id"])
            if suggestion:
                print(f"AI draft: {suggestion['label']} ({suggestion['why']})")
            label = ask(f"({n}/{len(todo)}) your verdict" + (", Enter = accept draft" if suggestion else ""),
                        default=suggestion["label"] if suggestion else None)
            if label is None:
                return
            labels[case["id"]] = label
            if suggestion and label != suggestion["label"]:
                methods[a.who]["changed"] = sorted({*methods[a.who].get("changed", []), case["id"]})
            save_json(name, labels)
            save_json("label_methods.json", methods)
        print(f"Done. Commit eval/verdict/{name}.")
        return
    first, second = (load_json(f"labels_{m}.json", {}) for m in MEMBERS)
    missing = [i for i in by_id if i not in first or i not in second]
    if missing:
        raise SystemExit(f"both members must label everything first; missing: {', '.join(missing)}")
    final, differ = merge(first, second)
    previous = load_json("final.json", {})
    for case_id in differ:
        if case_id in previous:
            final[case_id] = previous[case_id]
            continue
        show(by_id[case_id], data["profiles"])
        print(f"{MEMBERS[0]}: {first[case_id]}   {MEMBERS[1]}: {second[case_id]}")
        label = ask("agreed verdict")
        if label is None:
            break
        final[case_id] = label
        save_json("final.json", final)
    save_json("final.json", final)
    print(f"{len(final)}/{len(by_id)} final; you agreed independently on {len(by_id) - len(differ)}")


assert set(KEYS.values()) == set(LABELS)

if __name__ == "__main__":
    main()
