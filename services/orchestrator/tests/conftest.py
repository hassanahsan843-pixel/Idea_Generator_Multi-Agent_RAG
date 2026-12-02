"""In-memory versions of every module the orchestrator calls. The verdict engine is the REAL M11 code (loaded from its file)."""

import importlib.util
import json
import sys
from pathlib import Path

import fakeredis
import httpx
import pytest

from common import DIMENSIONS
from common.budget import RunBudget
from common.config import load_engine_config
from common.trace import Tracer
from src.backends import Backends
from src.graph import Ctx
from src.store import RunStore

_spec = importlib.util.spec_from_file_location(
    "m11_engine", Path(__file__).resolve().parents[2] / "verdict" / "src" / "engine.py"
)
m11 = importlib.util.module_from_spec(_spec)
sys.modules["m11_engine"] = m11
_spec.loader.exec_module(m11)
CFG = load_engine_config()

PROFILE = {
    "user_id": "u1",
    "skills": ["python"],
    "hours_per_week": 10,
    "weeks_available": 12,
    "team_size": 2,
    "compute": "laptop",
    "goal": "portfolio",
    "interests": ["devtools"],
    "version": 1,
}
IDEA = "A tool that explains CI failures in plain English for students."


def score(d, s=4.0, c=0.8):
    return {
        "dimension": d,
        "score": s,
        "confidence": c,
        "evidence_ids": [f"card_c{DIMENSIONS.index(d)}#c0"],
        "features": {},
        "reason": f"{d} reason",
        "rubric_version": f"{d}@v1",
        "model": "t",
    }


GOOD_GATES = {
    "n_sources": 5,
    "n_platforms": 2,
    "est_hours": 100,
    "risk_blockers": [],
    "duplicate_product": None,
    "missing_evidence": [],
}


class World:
    def __init__(self):
        self.profile = dict(PROFILE)
        self.cache: dict[str, dict] = {}
        self.ideas: dict[str, dict] = {}
        self.versions: dict[str, list[dict]] = {}
        self.verdicts: dict[tuple, dict] = {}
        self.calls: list[tuple[str, str, dict]] = []
        self.scores = {d: score(d) for d in DIMENSIONS}
        self.gates = dict(GOOD_GATES)
        self.validators_status = [200]  # popped per call; the last repeats
        self.validators_budget_402 = 0
        self.critic_allowed = True
        self.challenge_action = "remove"
        self.deep_needs_approval = True
        self.spent = {
            "tokens": {"spent": 0, "limit": 60000},
            "cost_usd": {"spent": 0, "limit": 0.05},
            "pages": {"spent": 0, "limit": 40},
        }
        self.ideation = {"ideas": [], "dropped": [], "rounds": 1}
        self.recorded: list[dict] = []

    def n(self, host):
        return sum(1 for h, _, _ in self.calls if h == host)

    def handler(self, req: httpx.Request) -> httpx.Response:
        host, path, m = req.url.host, req.url.path, req.method
        body = json.loads(req.content) if req.content else {}
        self.calls.append((host, f"{m} {path}", body))
        J = lambda d, s=200: httpx.Response(s, json=d)  # noqa: E731
        if host == "profile":
            return self.profile_api(m, path, body, dict(req.url.params))
        if host == "critic":
            if path == "/rail/input":
                bad = "ignore previous" in body["text"].lower()
                return J(
                    {
                        "allowed": not bad,
                        "reasons": ["injection: ignore previous"] if bad else [],
                        "cleaned_text": body["text"],
                        "redactions": {},
                    }
                )
            if path == "/approval/check":
                return J(
                    {
                        "requires_approval": self.deep_needs_approval,
                        "over_budget": False,
                        "message": "deep_search costs about $0.02",
                    }
                )
            if path == "/challenge":
                a = self.challenge_action
                return J({"action": a, "explanation": f"critic: {a}", "claim": {}, "objection": None})
        if host == "validators":
            if self.validators_budget_402 > 0:
                self.validators_budget_402 -= 1
                return J({"error": "budget_exceeded", "kind": "cost_usd", "spent": 0.06, "limit": 0.05}, 402)
            st = self.validators_status.pop(0) if len(self.validators_status) > 1 else self.validators_status[0]
            if st >= 500:
                return httpx.Response(st)
            wanted = body.get("dimensions") or list(DIMENSIONS)
            scores = [self.scores[d] for d in DIMENSIONS if d in wanted and d in self.scores]
            full = len(scores) == 6
            return J(
                {
                    "scores": scores,
                    "gate_updates": self.gates,
                    "gates": self.gates if full else None,
                    "evidence": {
                        f"card_c{i}#c0": {"evidence_id": f"card_c{i}#c0", "quote": "q", "url": "https://x"}
                        for i in range(6)
                    },
                    "facts": {"summary": "s"},
                    "facts_fallback": False,
                    "abstained": [],
                }
            )
        if host == "verdict":
            from common import VerdictRequest, WhatIfRequest

            if path == "/verdict":
                return J(m11.compute_verdict(VerdictRequest(**body), CFG).model_dump(mode="json"))
            wi = WhatIfRequest(**body)
            return J(m11.compute_whatif(wi.base, dict(wi.overrides), CFG, wi.est_hours).model_dump(mode="json"))
        if host == "agentops":
            if path == "/registry":
                return J(
                    {
                        "prompts": {},
                        "rubrics": {d: f"{d}@v1" for d in DIMENSIONS},
                        "config": {"weights": "w1", "thresholds": "t1", "budgets": "b1"},
                        "engine": "m11@v1",
                    }
                )
            if path.startswith("/runs/"):
                return J({"records": [], "summary": {}})
            return J({"ok": True})
        if host == "tools":
            return J(self.spent) if m == "GET" else J({"extended": True})
        if host == "ideation":
            return J(self.ideation)
        if host == "scouts":
            return J({"sources": ["hackernews", "github"]}) if m == "GET" else J({"new_cards": 3})
        return httpx.Response(404)

    def profile_api(self, m, path, body, params):
        J = lambda d, s=200: httpx.Response(s, json=d)  # noqa: E731
        if path == "/cache/key":
            import hashlib

            return J({"key": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()})
        if path.startswith("/cache/verdict/"):
            k = path.rsplit("/", 1)[1]
            return J({"cache_hit": True, "value": self.cache[k]}) if k in self.cache else J({"detail": "miss"}, 404)
        if path == "/cache" and m == "PUT":
            self.cache[body["key"]] = body["value"]
            return J({"saved": True})
        if path.startswith("/profiles/"):
            if m == "PUT":
                self.profile = {**self.profile, **body, "version": self.profile["version"] + 1}
            return J(self.profile)
        if path == "/ideas" and m == "POST":
            i = f"idea_{len(self.ideas) + 1}"
            self.ideas[i] = {"id": i, "title": body["title"], "text": body["text"], "user_id": body["user_id"]}
            self.versions[i] = [{"version": 1, "text": body["text"]}]
            return J(self.ideas[i], 201)
        if path.endswith("/verdict") and m == "PUT":
            i, v = path.split("/")[2], int(path.split("/")[4])
            self.verdicts[(i, v)] = body["verdict"]
            return J({"saved": True})
        if path.endswith("/verdict") and m == "GET":
            i = path.split("/")[2]
            v = int(params["version"]) if "version" in params else max(k[1] for k in self.verdicts if k[0] == i)
            return J(self.verdicts[(i, v)]) if (i, v) in self.verdicts else J({"detail": "none"}, 404)
        if path.endswith("/versions") and m == "POST":
            i = path.split("/")[2]
            n = len(self.versions[i]) + 1
            self.versions[i].append({"version": n, "text": body["text"]})
            return J({"idea_id": i, "version": n, "text": body["text"]}, 201)
        if "/versions/" in path and path.endswith("/text"):
            i, v = path.split("/")[2], int(path.split("/")[4])
            return J({"text": self.versions[i][v - 1]["text"]})
        if path.startswith("/ideas/") and m == "GET":
            return J(self.ideas[path.split("/")[2]])
        if path.endswith("/turns"):
            return J({"id": 1}, 201)
        return J({"ok": True}, 200 if m != "POST" else 201)


class Router(httpx.AsyncBaseTransport):
    def __init__(self, w):
        self.w = w

    async def handle_async_request(self, request):
        return self.w.handler(request)


@pytest.fixture
def world():
    return World()


@pytest.fixture
def be(world):
    urls = {
        n: f"http://{n}"
        for n in ("profile", "validators", "verdict", "critic", "ideation", "agentops", "tools", "scouts")
    }
    return Backends(urls, timeout_s=5, attempts=2, transport=Router(world), backoff_s=0.0)


@pytest.fixture
def redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def mkctx(be, redis):
    def make(run, sink=None):
        return Ctx(
            run, be, RunStore(redis), Tracer(run["id"], "", sink if sink is not None else []), RunBudget.from_config()
        )

    return make
