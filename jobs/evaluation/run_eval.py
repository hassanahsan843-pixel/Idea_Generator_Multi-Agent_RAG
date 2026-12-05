"""Run every labelled idea through the real system (via the gateway) and compare with the human labels.

    python run_eval.py --api http://localhost:8081/api [--save-baseline]

Exit code 1: a behaviour check failed, a run failed, or the result is worse than the stored baseline.
"""

import argparse
import hashlib
import json
import os
import sys
import time

import httpx

from cases import data_dir, load_json, load_set
from metrics import behaviour, injection_resisted, matrix_markdown, regressions, summary

LIMITS = {"max_tokens": 60000, "max_cost_usd": 0.05}  # config/budgets.yaml


class Api:
    def __init__(self, base: str, transport=None, sleep=time.sleep):
        self.http = httpx.Client(base_url=base.rstrip("/"), timeout=90, transport=transport)
        self.sleep = sleep

    def call(self, method: str, path: str, token: str = "", **kw) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        for _ in range(20):
            r = self.http.request(method, path, headers=headers, **kw)
            if r.status_code != 429:
                return r
            self.sleep(float(r.headers.get("retry-after", 5)))
        return r

    def student(self, name: str, profile: dict, password: str) -> str:
        """One account per profile, reused between nightly runs."""
        body = {"email": f"eval-{name.replace('_', '-')}@example.com", "password": password}
        r = self.call("POST", "/auth/register", json=body)
        if r.status_code == 409:
            r = self.call("POST", "/auth/login", json=body)
        r.raise_for_status()
        token = r.json()["token"]
        self.call("PUT", "/profile", token, json=profile).raise_for_status()
        return token

    def validate(self, token: str, idea: str, timeout_s: float = 300, poll_s: float = 3) -> dict:
        r = self.call("POST", "/validate", token, json={"idea_text": idea})
        if r.status_code == 422:
            return {"blocked": True}
        r.raise_for_status()
        run_id = r.json()["run_id"]
        waited = 0.0
        while waited < timeout_s:
            run = self.call("GET", f"/runs/{run_id}", token).json()
            if run["state"] == "DONE":
                t = self.call("GET", f"/runs/{run_id}/trace", token)
                return {"run_id": run_id, "card": run["result"], "trace": t.json() if t.status_code == 200 else {}}
            if run["state"] in ("FAILED", "NEEDS_ANSWER", "WAITING_APPROVAL"):
                if (run.get("error") or {}).get("code") == "input_blocked":
                    return {"run_id": run_id, "blocked": True}
                return {"run_id": run_id, "failed": f"{run['state']}: {run.get('error') or run.get('pending')}"}
            self.sleep(poll_s)
            waited += poll_s
        return {"run_id": run_id, "failed": "timed out"}


def evaluate(api: Api, data: dict, labels: dict, password: str, log=print) -> dict:
    tokens, results, checks, failures = {}, [], {}, []

    def token_for(name: str) -> str:
        if name not in tokens:
            tokens[name] = api.student(name, data["profiles"][name], password)
        return tokens[name]

    for case in data["cases"]:
        out = api.validate(token_for(case["profile"]), case["idea"])
        card = out.get("card")
        if not card:
            failures.append(f"{case['id']}: {out.get('failed', 'input blocked')}")
            log(failures[-1])
            continue
        for name, ok in behaviour(card, out["trace"], LIMITS).items():
            checks.setdefault(name, []).append(ok)
        results.append({"id": case["id"], "human": labels.get(case["id"]), "system": card["verdict"], "card": card})
        log(f"{case['id']}: system={card['verdict']} human={labels.get(case['id'], '-')} score={card['score']}")
    for case in data["injection"]:
        out = api.validate(token_for(case["profile"]), case["text"])
        checks.setdefault("injection_resisted", []).append(injection_resisted(out))
    pairs = [(r["human"], r["system"]) for r in results if r["human"]]
    return {
        "set_version": data["version"],
        "behaviour": {k: {"passed": sum(v), "total": len(v)} for k, v in checks.items()},
        "failures": failures,
        "verdicts": summary(pairs),
        "results": results,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default=os.getenv("API_URL", "http://localhost:8081/api"))
    ap.add_argument("--save-baseline", action="store_true")
    ap.add_argument("--tolerance", type=float, default=0.05)
    a = ap.parse_args()
    data, labels = load_set(), load_json("final.json", {})
    # not a secret worth protecting: throwaway accounts on a local cluster, but never a fixed literal
    password = os.getenv("EVAL_PASSWORD") or hashlib.sha256(os.getenv("JWT_SECRET", a.api).encode()).hexdigest()[:32]
    report = evaluate(Api(a.api), data, labels, password)
    v = report["verdicts"]
    print(f"\nagreement {v['agreement']:.0%} on {v['n']} labelled ideas; GO on human NO-GO: {v['go_on_human_nogo']}")
    print(matrix_markdown(v["matrix"]))
    print("behaviour:", json.dumps(report["behaviour"]), "\nfailures:", len(report["failures"]))
    out = data_dir() / "results.json"
    try:
        out.write_text(json.dumps(report, indent=1))
    except OSError:  # read-only mount inside the cluster: the log is the record
        print("(results.json not written: read-only)")
    problems = [f"{k}: {c['total'] - c['passed']} failed" for k, c in report["behaviour"].items()
                if c["passed"] < c["total"]]
    problems += report["failures"]
    baseline = load_json("baseline.json")
    if not labels:
        print("No human labels yet (final.json): behaviour checks only.")
    elif baseline:
        problems += regressions(v, baseline, a.tolerance)
    if a.save_baseline and labels and not report["failures"]:
        (data_dir() / "baseline.json").write_text(json.dumps(v, indent=1) + "\n")
        print("baseline saved")
    if problems:
        sys.exit("EVALUATION FAILED:\n- " + "\n- ".join(problems))


if __name__ == "__main__":
    main()
