"""Compare base, fine-tuned and hosted models on the hand-checked test examples (Guide 6.3).

Base and fine-tuned replies come from train.ipynb (data/predictions_<name>.jsonl). Hosted replies:
    python eval.py --run-hosted
Then (and any later time) `python eval.py` prints the table and writes data/results.md.
"""

import argparse

from pydantic import ValidationError

from common.llm import parse_json
from common.scoring import ScoreOutput, resolve_ids
from common_io import DATA, read_jsonl, write_jsonl
from hosted import Chat, setting
from label_draft import hosted_system


def metrics(test: list[dict], preds: list[dict], price_in: float = 0.0, price_out: float = 0.0) -> dict:
    by_id = {p["id"]: p for p in preds}
    missing = [r["id"] for r in test if r["id"] not in by_id]
    if missing:
        raise ValueError(f"{len(missing)} test examples have no prediction, e.g. {missing[0]}")
    errors, cited, real, valid = [], 0, 0, 0
    latency, cost = 0.0, 0.0
    for row in test:
        p = by_id[row["id"]]
        latency += p.get("latency_ms", 0)
        cost += (p.get("tokens_in", 0) * price_in + p.get("tokens_out", 0) * price_out) / 1e6
        try:
            out = ScoreOutput.model_validate(parse_json(p["content"]))
        except (ValueError, ValidationError):
            continue
        valid += 1
        errors.append(abs(out.score - row["label"]["score"]))
        allowed = {e["evidence_id"] for e in row["evidence"]}
        cited += len(out.evidence_ids)
        real += sum(bool(resolve_ids([i], allowed)) for i in out.evidence_ids)
    n = len(test)
    return {
        "n": n,
        "valid_json": valid / n,
        "mae": sum(errors) / len(errors) if errors else None,
        "within_1": sum(e <= 1 for e in errors) / len(errors) if errors else None,
        "real_ids": real / cited if cited else None,
        "latency_ms": latency / n,
        "cost_usd": cost / n,
    }


def table(results: dict[str, dict]) -> str:
    def f(v, pct=False):
        return "-" if v is None else (f"{v:.0%}" if pct else f"{v:.2f}")

    out = ["| Model | n | MAE | Within 1 point | Valid JSON | Real evidence ids | Latency (ms) | Cost/score (USD) |",
           "|---|---|---|---|---|---|---|---|"]
    for name, m in results.items():
        out.append(f"| {name} | {m['n']} | {f(m['mae'])} | {f(m['within_1'], True)} | {f(m['valid_json'], True)} | "
                   f"{f(m['real_ids'], True)} | {m['latency_ms']:.0f} | {m['cost_usd']:.6f} |")
    return "\n".join(out)


def worse_cases(test: list[dict], base: list[dict], tuned: list[dict], top: int = 5) -> list[str]:
    """Candidates for the required 'fine-tuning did not help' example."""
    def err(preds, row):
        try:
            return abs(ScoreOutput.model_validate(parse_json(preds[row["id"]]["content"])).score
                       - row["label"]["score"])
        except (ValueError, ValidationError, KeyError):
            return 5.0

    b, t = {p["id"]: p for p in base}, {p["id"]: p for p in tuned}
    gaps = sorted(((err(t, r) - err(b, r), r["id"]) for r in test), reverse=True)
    return [f"{i}: fine-tuned error is {d:.1f} points worse than base" for d, i in gaps[:top] if d > 0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-hosted", action="store_true")
    a = ap.parse_args()
    test = read_jsonl(DATA / "test.jsonl")
    if not test:
        raise SystemExit("data/test.jsonl is empty: hand-check labels (review.py), then run export.py")
    if a.run_hosted:
        chat = Chat()
        preds = [{"id": r["id"], **chat(hosted_system(r), r["user"])} for r in test]
        write_jsonl(DATA / "predictions_hosted.jsonl", preds)
    price = float(setting("LLM_PRICE_IN_PER_MTOK", "0")), float(setting("LLM_PRICE_OUT_PER_MTOK", "0"))
    preds = {n: read_jsonl(DATA / f"predictions_{n}.jsonl") for n in ("base", "finetuned", "hosted")}
    results = {n: metrics(test, p, *(price if n == "hosted" else (0.0, 0.0))) for n, p in preds.items() if p}
    text = table(results)
    if preds["base"] and preds["finetuned"]:
        text += "\n\nCases where fine-tuning did not help:\n" + "\n".join(
            f"- {c}" for c in worse_cases(test, preds["base"], preds["finetuned"]) or ["none found against base"])
    (DATA / "results.md").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
