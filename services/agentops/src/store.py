"""Trace store: one JSON-lines file per run on a volume (traces/<run_id>.jsonl) plus a summary computed from it."""

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

SAFE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
MAX_FIELD = 100000  # characters kept per input/output, so one huge page cannot fill the volume


class TraceStore:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(str(root) if root else os.getenv("TRACE_DIR", "/data/traces"))
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, run_id: str) -> Path:
        if not SAFE.match(run_id):  # run ids become file names: refuse anything like ../
            raise ValueError("bad run id")
        return self.root / f"{run_id}.jsonl"

    @staticmethod
    def clip(rec: dict[str, Any]) -> dict[str, Any]:
        for k in ("input", "output"):
            v = rec.get(k)
            s = v if isinstance(v, str) else json.dumps(v, default=str)
            if v is not None and len(s) > MAX_FIELD:
                rec[k] = s[:MAX_FIELD] + "...[clipped]"
        return rec

    def append(self, rec: dict[str, Any]) -> int:
        """Store one record and give it `seq`, its arrival number. Several services write to one run, each with its own
        step ids, so `seq` is what orders (and lets the live view tail) the run."""
        with self._lock:
            p = self._path(rec["run_id"])
            seq = (sum(1 for _ in p.open()) if p.exists() else 0) + 1
            rec = {**self.clip(rec), "seq": seq}
            with p.open("a") as f:
                f.write(json.dumps(rec, default=str) + "\n")
        return seq

    def read(self, run_id: str) -> list[dict[str, Any]]:
        p = self._path(run_id)
        if not p.exists():
            return []
        return sorted(
            (json.loads(line) for line in p.read_text().splitlines() if line.strip()),
            key=lambda r: r.get("seq") or 0,
        )

    def runs(self, limit: int = 20) -> list[str]:
        files = sorted(self.root.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [p.stem for p in files if p.stem != "verdicts"][:limit]

    # ---- verdict log for the drift report
    def record_verdict(self, rec: dict[str, Any]) -> None:
        with self._lock, (self.root / "verdicts.log").open("a") as f:
            f.write(json.dumps(rec) + "\n")

    def verdicts(self) -> list[dict[str, Any]]:
        p = self.root / "verdicts.log"
        return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def summarise(run_id: str, recs: list[dict[str, Any]]) -> dict[str, Any]:
    agents: dict[str, dict[str, float]] = {}
    for r in recs:
        a = agents.setdefault(r["agent"], {"calls": 0, "cost_usd": 0.0, "latency_ms": 0, "tokens": 0})
        a["calls"] += 1
        a["cost_usd"] += r.get("cost_usd") or 0.0
        a["latency_ms"] += r.get("latency_ms") or 0
        a["tokens"] += (r.get("tokens_in") or 0) + (r.get("tokens_out") or 0)
    done = next((r for r in reversed(recs) if r.get("tool") == "run_done"), None)
    return {
        "run_id": run_id,
        "steps": len(recs),
        "tokens_in": sum(r.get("tokens_in") or 0 for r in recs),
        "tokens_out": sum(r.get("tokens_out") or 0 for r in recs),
        "cost_usd": round(sum(r.get("cost_usd") or 0.0 for r in recs), 6),
        "latency_ms": sum(r.get("latency_ms") or 0 for r in recs if r.get("kind") != "decision"),
        "errors": sum(1 for r in recs if r.get("error")),
        "fallbacks": sum(1 for r in recs if r.get("tool") == "fallback"),
        "cache_hits": sum(1 for r in recs if r.get("cache_hit")),
        "agents": agents,
        "status": "DONE" if done else "RUNNING",
        "started": recs[0]["ts"] if recs else None,
        "ended": done["ts"] if done else None,
    }
