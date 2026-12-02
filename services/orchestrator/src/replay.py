"""Replay: re-run a stored run using the recorded tool results (Guide section 7).

    python -m src.replay run_abc123 [--agentops http://agentops:8000] [--verify-engine http://verdict:8000]

The orchestrator is run again with a transport that answers every call from the trace (same order), so the state machine
takes the same steps without touching a model, the KB or the network. The new result is compared with the recorded one.
`--verify-engine` also sends the recorded verdict input to a live M11 to prove the engine still gives the same verdict.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import defaultdict, deque
from typing import Any

import httpx
from fakeredis import FakeRedis

from common.budget import RunBudget
from common.trace import Tracer

from .backends import NAMES, Backends
from .graph import Ctx, advance, new_run
from .store import RunStore


class MissingRecording(Exception):
    pass


class RecordedTransport(httpx.AsyncBaseTransport):
    """Serves the Nth call to `name:METHOD /path` with the Nth recorded output of that call."""

    def __init__(self, records: list[dict[str, Any]]):
        self.q: dict[str, deque] = defaultdict(deque)
        for r in records:
            tool = r.get("tool") or ""
            if r.get("kind") == "tool_call" and ":" in tool and tool.split(":")[0] in NAMES:
                err = r.get("error") or ""
                status = int(err[5:8]) if err.startswith("HTTP ") else (None if err else 200)
                if (
                    status
                ):  # transport errors and retried failures are not replayed: only answers the service really gave
                    self.q[tool].append((status, r.get("output")))
        self.used: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        name = request.url.host
        key = f"{name}:{request.method} {request.url.path}"
        if not self.q[key] and request.headers.get("x-bookkeeping"):
            return httpx.Response(200, json={})  # bookkeeping calls (run status, counters, spend sync) are not recorded
        if not self.q[key]:
            raise MissingRecording(f"nothing recorded for {key}")
        status, body = self.q[key].popleft()
        self.used.append(key)
        return httpx.Response(status, json=body)


def request_of(records: list[dict[str, Any]]) -> dict[str, Any]:
    rec = next((r for r in records if r.get("tool") == "run_request"), None)
    if rec is None:
        raise SystemExit("this trace has no run_request record (it was written before replay existed)")
    return rec["input"]


def recorded_outcome(records: list[dict[str, Any]]) -> dict[str, Any]:
    done = next((r for r in reversed(records) if r.get("tool") == "run_done"), None)
    return (done or {}).get("output") or {}


async def replay(records: list[dict[str, Any]], verify_engine: str | None = None) -> dict[str, Any]:
    req = request_of(records)
    run_id = records[0]["run_id"]
    run = new_run(req["kind"], req["user_id"], **req.get("fields", {}))
    run["id"] = run_id
    transport = RecordedTransport(records)
    be = Backends({n: f"http://{n}" for n in NAMES}, transport=transport, attempts=1, backoff_s=0)
    sink: list[dict] = []
    ctx = Ctx(run, be, RunStore(FakeRedis(decode_responses=True)), Tracer(run_id, "", sink), RunBudget.from_config())
    out = await advance(ctx)
    before = recorded_outcome(records)
    after = {"state": out["state"], "verdict": (out.get("result") or {}).get("verdict")}
    report: dict[str, Any] = {
        "run_id": run_id,
        "recorded": before,
        "replayed": after,
        "same_outcome": before == after,
        "calls_replayed": len(transport.used),
        "unused_recordings": sum(len(q) for q in transport.q.values()),
    }
    if verify_engine:
        vin = next((r for r in records if r.get("tool") == "verdict_input"), None)
        if vin:
            async with httpx.AsyncClient(timeout=20) as c:
                live = (await c.post(f"{verify_engine.rstrip('/')}/verdict", json=vin["input"])).json()
            report["engine_same_verdict"] = (
                live["verdict"] == vin["output"]["verdict"] and live["score"] == vin["output"]["score"]
            )
    return report


async def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_id")
    ap.add_argument("--agentops", default="http://agentops:8000")
    ap.add_argument("--verify-engine")
    ap.add_argument("--file", help="read the trace from a JSON file instead of M13")
    a = ap.parse_args(argv)
    if a.file:
        records = json.load(open(a.file))["records"]
    else:
        records = httpx.get(f"{a.agentops.rstrip('/')}/runs/{a.run_id}/trace", timeout=20).json()["records"]
    rep = await replay(records, a.verify_engine)
    print(json.dumps(rep, indent=2))
    return 0 if rep["same_outcome"] and rep.get("engine_same_verdict", True) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
