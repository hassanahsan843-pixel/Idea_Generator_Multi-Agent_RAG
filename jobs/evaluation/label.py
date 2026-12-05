"""Human labelling. Only a person should run this.

    python label.py --who hussain      # label on your own; do not look at the other member's file
    python label.py --resolve          # afterwards, together: settle disagreements -> final.json
"""

import argparse

from cases import LABELS, MEMBERS, load_json, load_set, save_json

KEYS = {"g": "GO", "p": "PIVOT", "n": "NO-GO", "i": "INSUFFICIENT_EVIDENCE"}


def ask(prompt: str, read=input) -> str | None:
    while True:
        answer = read(f"{prompt} [g]o [p]ivot [n]o-go [i]nsufficient evidence, [q]uit: ").strip().lower()
        if answer == "q":
            return None
        if answer in KEYS:
            return KEYS[answer]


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
    a = ap.parse_args()
    data = load_set()
    by_id = {c["id"]: c for c in data["cases"]}
    if a.who:
        name = f"labels_{a.who}.json"
        labels = load_json(name, {})
        todo = [c for c in data["cases"] if c["id"] not in labels]
        for n, case in enumerate(todo, 1):
            show(case, data["profiles"])
            label = ask(f"({n}/{len(todo)}) your verdict")
            if label is None:
                return
            labels[case["id"]] = label
            save_json(name, labels)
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
