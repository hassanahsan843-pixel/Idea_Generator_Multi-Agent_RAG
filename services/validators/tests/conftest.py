"""Fakes for KB, critic, M5 /llm and M10 so the agent logic runs fast, free and without any model (Guide section 7)."""

import json
import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from common import Profile
from common.llm import LLMClient
from src.clients import CriticClient, KBClient, ScoringBackend
from src.runner import Deps
from src.settings import Settings

NOW = datetime.now(UTC)


def item(
    i: int,
    kind: str,
    source: str = "hackernews",
    name: str | None = None,
    days_ago: int = 30,
    quote: str | None = None,
    score: float = 5.0,
) -> dict:
    return {
        "evidence_id": f"card_{kind[:1]}{i}#c0",
        "card_id": f"card_{kind[:1]}{i}",
        "quote": quote or f"{kind} {i} says logs are unreadable",
        "source": source,
        "url": f"https://example.com/{kind}/{i}",
        "retrieved_at": NOW.isoformat(),
        "name": name or f"{kind}-{i}",
        "kind": kind,
        "platforms": [source],
        "niche_tags": [],
        "published_at": (NOW - timedelta(days=days_ago)).isoformat(),
        "score": score,
    }


DATA = {
    "complaint": [
        item(1, "complaint", "hackernews"),
        item(2, "complaint", "github", days_ago=20),
        item(3, "complaint", "hackernews", days_ago=10),
        item(4, "complaint", "github", days_ago=5),
    ],
    "discussion": [item(5, "discussion", "yc", days_ago=40)],
    "product": [
        item(6, "product", "github", name="LogLens", score=7.0),
        item(7, "product", "yc", name="BuildBuddy", score=3.0),
    ],
}

FACTS = {
    "summary": "CI log explainer",
    "target_user": "students",
    "core_features": ["explain logs"],
    "skills_needed": ["python", "react"],
    "est_hours": 120,
    "needs_gpu": False,
    "handles_personal_data": False,
    "regulated_domain": False,
    "risk_flags": ["third-party API"],
    "risk_blockers": [],
    "suspected_duplicate": None,
    "queries": {
        "demand": ["ci logs unreadable"],
        "competition": ["ci log explainer"],
        "differentiation": ["ci logs complaint"],
        "feasibility": ["log parser project"],
        "risk": ["ci logs privacy"],
    },
}


class Fakes:
    """Everything the validators talk to, with switches to make each thing fail."""

    def __init__(self):
        self.facts = dict(FACTS)
        self.data = {k: list(v) for k, v in DATA.items()}
        self.kb_down = False
        self.kb_hang = False
        self.score_replies: dict[str, list[str]] = {}  # dimension -> queue of raw replies (else a good one)
        self.llm_calls: list[dict] = []
        self.m10_calls = 0
        self.m10_mode = "off"  # off | ok | invalid | down
        self.critic_down = False
        self.prompts: list[str] = []
        self.llm_delay: dict[str, float] = {}  # agent -> seconds (awaited, so the event loop stays free)

    # ---- KB
    def kb(self, req: httpx.Request) -> httpx.Response:
        if self.kb_down:
            return httpx.Response(503, json={"detail": "down"})
        if req.url.path == "/search":
            body = json.loads(req.content)
            kinds = body["filters"]["kinds"]
            items = [i for k in kinds for i in self.data.get(k, [])]
            return httpx.Response(
                200,
                json={
                    "query": body["query"],
                    "mode": "hybrid_rerank",
                    "items": items,
                    "latency_ms": 5,
                    "index_version": "t",
                },
            )
        if req.url.path == "/evidence/stats":
            ids = json.loads(req.content)["ids"]
            allitems = {i["evidence_id"]: i for v in self.data.values() for i in v}
            hit = [allitems[i] for i in ids if i in allitems]
            return httpx.Response(
                200,
                json={
                    "n_evidence": len(hit),
                    "n_cards": len({h["card_id"] for h in hit}),
                    "n_sources": len({h["card_id"] for h in hit}),
                    "n_platforms": len({p for h in hit for p in h["platforms"]}),
                    "platforms": sorted({p for h in hit for p in h["platforms"]}),
                    "n_products": 0,
                    "n_complaints": 0,
                    "missing_ids": [],
                    "newest": None,
                    "oldest": None,
                },
            )
        return httpx.Response(404)

    # ---- critic
    def critic(self, req: httpx.Request) -> httpx.Response:
        if self.critic_down:
            return httpx.Response(500)
        text = json.loads(req.content)["text"]
        flags = ["injection:ignore_previous"] if "ignore previous" in text.lower() else []
        return httpx.Response(200, json={"wrapped": f"<<DATA abc>>\n{text}\n<<END DATA abc>>", "flags": flags})

    # ---- M5 /llm
    def llm(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        agent = body["agent"]
        self.llm_calls.append(body)
        if agent == "facts_extractor":
            return httpx.Response(200, json=self._ok(json.dumps(self.facts)))
        dim = agent.removesuffix("_scorer")
        user = body["messages"][-1]["content"]
        self.prompts.append(user)
        queue = self.score_replies.get(dim)
        if queue:
            return httpx.Response(200, json=self._ok(queue.pop(0)))
        return httpx.Response(200, json=self._ok(self.good_score(" ".join(m["content"] for m in body["messages"]))))

    @staticmethod
    def good_score(prompt: str, score: float = 4.0) -> str:
        ids = re.findall(r"\[(card_[A-Za-z0-9]+#c\d+)\]", prompt)
        return json.dumps({"score": score, "confidence": 0.8, "evidence_ids": ids[:3], "reason": f"Based on {ids[:3]}"})

    @staticmethod
    def _ok(content: str) -> dict:
        return {
            "content": content,
            "model": "hosted-test",
            "tokens_in": 100,
            "tokens_out": 30,
            "cost_usd": 0.0001,
            "latency_ms": 20,
            "cache_hit": False,
        }

    # ---- M10
    def m10(self, req: httpx.Request) -> httpx.Response:
        self.m10_calls += 1
        if self.m10_mode == "down":
            return httpx.Response(503)
        if self.m10_mode == "invalid":
            return httpx.Response(200, json={"oops": True})
        body = json.loads(req.content)
        ids = [e["evidence_id"] for e in body["evidence"]][:2]
        return httpx.Response(
            200, json={"model": "scorer-lora@v1", "score": 3.0, "confidence": 0.7, "evidence_ids": ids, "reason": "m10"}
        )


class Router(httpx.AsyncBaseTransport):
    def __init__(self, fakes: Fakes):
        self.f = fakes

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "kb":
            if self.f.kb_hang:
                import asyncio

                await asyncio.sleep(60)
            return self.f.kb(request)
        if host == "critic":
            return self.f.critic(request)
        if host == "tools":
            import asyncio

            agent = json.loads(request.content).get("agent", "")
            if self.f.llm_delay.get(agent):
                await asyncio.sleep(self.f.llm_delay[agent])
            return self.f.llm(request)
        if host == "scorer":
            return self.f.m10(request)
        return httpx.Response(404)


@pytest.fixture
def fakes():
    return Fakes()


@pytest.fixture
def make_deps(fakes):
    def build(scorer_url: str = "", timeout_s: float = 5) -> Deps:
        t = Router(fakes)
        s = Settings(
            kb_url="http://kb",
            tools_url="http://tools",
            critic_url="http://critic",
            scorer_url=scorer_url,
            agentops_url="",
            timeout_s=timeout_s,
            max_attempts=2,
        )
        llm = LLMClient("http://tools", transport=t)
        critic = CriticClient("http://critic", transport=t)
        return Deps(
            s,
            llm,
            KBClient("http://kb", transport=t),
            critic,
            ScoringBackend(llm, scorer_url, critic, timeout_s, transport=t),
        )

    return build


@pytest.fixture
def profile():
    return Profile(
        skills=["python", "react"],
        hours_per_week=10,
        weeks_available=12,
        team_size=2,
        goal="portfolio",
        interests=["devtools"],
    )
