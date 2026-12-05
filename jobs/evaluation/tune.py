"""Tune T_go, T_no and floor on the stored scores of the last run_eval.py (no model calls: M11 is deterministic).

    python tune.py        # prints before/after matrices and the proposed values; it changes no config file
"""

import dataclasses
import importlib.util
import sys

from cases import HERE, load_json
from common import VerdictRequest
from common.config import load_engine_config
from metrics import matrix_markdown, summary

REPO = HERE.parents[1]
GO_ON_NOGO_COST = 3  # extra errors this mistake counts for (Guide 10.3)


def load_engine():
    spec = importlib.util.spec_from_file_location("m11_engine", REPO / "services/verdict/src/engine.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["m11_engine"] = mod
    spec.loader.exec_module(mod)
    return mod


def request_from(card: dict, profile: dict) -> VerdictRequest:
    return VerdictRequest(profile=profile, scores=card["scores"], gates=card["inputs"]["gates"])


def evaluate(engine, items: list[tuple[str, VerdictRequest]], cfg) -> dict:
    return summary([(human, engine.compute_verdict(req, cfg).verdict) for human, req in items])


def cost(s: dict) -> float:
    return round(s["n"] * (1 - s["agreement"])) + GO_ON_NOGO_COST * s["go_on_human_nogo"]


def tune(engine, items, current) -> tuple[object, dict]:
    """Coarse grid. Among equally good settings the one closest to the current values wins (limits overfitting)."""
    best = None
    for t_go in range(60, 81, 5):
        for t_no in range(40, 61, 5):
            for floor in (1.0, 1.5, 2.0):
                if t_no >= t_go:
                    continue
                cfg = dataclasses.replace(current, t_go=float(t_go), t_no=float(t_no), floor=floor)
                s = evaluate(engine, items, cfg)
                distance = abs(t_go - current.t_go) + abs(t_no - current.t_no) + 10 * abs(floor - current.floor)
                key = (cost(s), distance)
                if best is None or key < best[0]:
                    best = (key, cfg, s)
    return best[1], best[2]


def main() -> None:
    report, labels = load_json("results.json"), load_json("final.json", {})
    if not report or not labels:
        raise SystemExit("need results.json (run_eval.py) and final.json (label.py --resolve)")
    from cases import load_set

    data = load_set()
    profile_of = {c["id"]: data["profiles"][c["profile"]] for c in data["cases"]}
    items = [(labels[r["id"]], request_from(r["card"], profile_of[r["id"]]))
             for r in report["results"] if r["id"] in labels]
    engine, current = load_engine(), load_engine_config(REPO / "config")
    before = evaluate(engine, items, current)
    cfg, after = tune(engine, items, current)
    for title, s, c in (("Before", before, current), ("After", after, cfg)):
        print(f"\n## {title}: T_go={c.t_go:g} T_no={c.t_no:g} floor={c.floor:g}")
        print(f"agreement {s['agreement']:.0%}, GO on human NO-GO {s['go_on_human_nogo']}\n")
        print(matrix_markdown(s["matrix"]))
    print("\nTo adopt: edit config/thresholds.yaml, raise its version, and re-run run_eval.py --save-baseline.")


if __name__ == "__main__":
    main()
