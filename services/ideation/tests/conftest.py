"""Recorded responses for analyst, KB, critic and the M5 /llm proxy, so the debate runs without any model."""

import json

import httpx
import pytest

from common import Profile
from common.llm import LLMClient
from src.clients import Services

GAPS = [
    {
        "id": "gap_1",
        "niche_id": "n1",
        "title": "CI logs are unreadable",
        "description": "Many complaints, few products",
        "score": 0.9,
        "evidence_ids": ["card_c1#c0", "card_c2#c0"],
        "closest_products": [{"name": "LogLens"}],
    },
    {
        "id": "gap_2",
        "niche_id": "n2",
        "title": "Thesis deadline tracking",
        "description": "Students complain boards ignore deadlines",
        "score": 0.7,
        "evidence_ids": ["card_c3#c0"],
        "closest_products": [{"name": "Trello"}],
    },
]


def ev(eid: str, kind: str, name: str = "x", source: str = "hackernews") -> dict:
    return {
        "evidence_id": eid,
        "card_id": eid.split("#")[0],
        "quote": f"{kind} text for {eid}",
        "source": source,
        "url": "https://e.com",
        "retrieved_at": "t",
        "name": name,
        "kind": kind,
        "platforms": [source],
        "niche_tags": [],
        "published_at": None,
        "score": 5,
    }


KB = {
    "product": [ev("card_p1#c0", "product", "LogLens"), ev("card_p2#c0", "product", "Trello")],
    "complaint": [ev("card_c1#c0", "complaint"), ev("card_c2#c0", "complaint"), ev("card_c3#c0", "complaint")],
}


def idea(
    title="CI Explainer",
    ids=("card_c1#c0",),
    hours=100,
    text="A tool that explains CI failures in plain English for students.",
):
    return {"title": title, "text": text, "niche": "devtools", "gap_evidence_ids": list(ids), "est_hours": hours}


class Fakes:
    def __init__(self):
        self.ideator: list[dict] = [{"ideas": [idea()]}]  # one reply per round; the last one repeats
        self.analyst = {"missing_features": [{"feature": "plain English summaries", "evidence_ids": ["card_c1#c0"]}]}
        self.skeptic: list[dict] = [{"objections": []}]
        self.accept = True  # what the critic says about objections
        self.critic_down = False
        self.analyst_down = False
        self.calls: list[tuple[str, dict]] = []
        self.raw: dict[str, str] = {}  # agent -> raw (possibly invalid) reply

    def respond(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if host == "analyst":
            if self.analyst_down:
                return httpx.Response(503)
            if path == "/gaps":
                return httpx.Response(200, json={"gaps": GAPS})
            return httpx.Response(200, json={"matches": [{"id": "n1", "name": "devtools"}]})
        if host == "kb":
            body = json.loads(req.content)
            if path == "/search":
                kinds = body["filters"]["kinds"]
                return httpx.Response(200, json={"items": [i for k in kinds for i in KB[k]]})
            return httpx.Response(404)
        if host == "critic":
            if self.critic_down:
                return httpx.Response(500)
            claims = json.loads(req.content)["claims"]
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "claim_id": c["claim_id"],
                            "supported": self.accept,
                            "verdict": "supported" if self.accept else "unsupported",
                        }
                        for c in claims
                    ]
                },
            )
        if host == "tools":
            body = json.loads(req.content)
            agent = body["agent"]
            self.calls.append((agent, body))
            if agent in self.raw:
                return httpx.Response(200, json=self._ok(self.raw[agent]))
            q = {"ideator": self.ideator, "skeptic": self.skeptic}.get(agent)
            if q is not None:
                out = q.pop(0) if len(q) > 1 else q[0]
            else:
                out = self.analyst
            return httpx.Response(200, json=self._ok(json.dumps(out)))
        return httpx.Response(404)

    @staticmethod
    def _ok(content: str) -> dict:
        return {
            "content": content,
            "model": "hosted-test",
            "tokens_in": 50,
            "tokens_out": 20,
            "cost_usd": 0.0001,
            "latency_ms": 10,
            "cache_hit": False,
        }

    def count(self, agent: str) -> int:
        return sum(1 for a, _ in self.calls if a == agent)


class Router(httpx.AsyncBaseTransport):
    def __init__(self, f: Fakes):
        self.f = f

    async def handle_async_request(self, request):
        return self.f.respond(request)


@pytest.fixture
def fakes():
    return Fakes()


@pytest.fixture
def deps(fakes):
    t = Router(fakes)
    return LLMClient("http://tools", transport=t), Services("http://analyst", "http://kb", "http://critic", transport=t)


@pytest.fixture
def profile():
    return Profile(
        skills=["python"], hours_per_week=10, weeks_available=12, team_size=1, interests=["devtools"], goal="portfolio"
    )
