import json

import httpx
import pytest
from pydantic import ValidationError

from common import DIMENSIONS, DimensionScore, Profile, VerdictRequest
from common.config import load_engine_config
from common.llm import BudgetExceeded, InvalidModelOutput, LLMClient, parse_json


def score(dim: str, s: float = 3, c: float = 0.8):
    return DimensionScore(dimension=dim, score=s, confidence=c, evidence_ids=["card_ab12#c0"])


def test_score_range_is_enforced():
    with pytest.raises(ValidationError):
        DimensionScore(dimension="risk", score=5.5, confidence=0.5)
    with pytest.raises(ValidationError):
        DimensionScore(dimension="risk", score=3, confidence=1.2)


def test_evidence_ids_must_look_real():
    with pytest.raises(ValidationError):
        DimensionScore(dimension="risk", score=3, confidence=0.5, evidence_ids=["made-up"])


def test_no_evidence_means_abstained():
    s = DimensionScore.abstain("risk", "nothing found")
    assert s.abstained and s.confidence == 0


def test_request_needs_all_six_dimensions():
    with pytest.raises(ValidationError):
        VerdictRequest(profile=Profile(), scores=[score(d) for d in DIMENSIONS[:5]])
    VerdictRequest(profile=Profile(), scores=[score(d) for d in DIMENSIONS])


def test_available_hours():
    assert Profile(hours_per_week=10, weeks_available=12, team_size=2).available_hours == 240


def test_config_weights_sum_to_100():
    cfg = load_engine_config()
    assert cfg.t_go == 70 and cfg.t_no == 50 and cfg.floor == 1.5
    assert all(abs(sum(w.values()) - 100) < 1e-9 for w in cfg.weights.values())


def test_parse_json_handles_fences_and_chatter():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! {"a": 2} hope that helps') == {"a": 2}


def mock(handler):
    return LLMClient("http://tools", transport=httpx.MockTransport(handler))


async def test_llm_budget_402_raises():
    c = mock(
        lambda r: httpx.Response(
            402, json={"error": "budget_exceeded", "kind": "cost_usd", "spent": 0.06, "limit": 0.05}
        )
    )
    with pytest.raises(BudgetExceeded) as e:
        await c.chat([{"role": "user", "content": "x"}], run_id="r", agent="a")
    assert e.value.kind == "cost_usd"


async def test_chat_json_retries_once_then_fails():
    calls = []

    def handler(req):
        calls.append(json.loads(req.content))
        return httpx.Response(200, json={"content": "not json", "model": "m"})

    with pytest.raises(InvalidModelOutput):
        await mock(handler).chat_json([{"role": "user", "content": "x"}], DimensionScore, run_id="r", agent="a")
    assert len(calls) == 2  # first try + exactly one retry


def test_ready_accepts_sync_checks_that_return_values_and_reports_failures():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from common.health import health_router

    def broken():
        raise RuntimeError("db down")

    app = FastAPI()
    app.include_router(health_router({"redis": lambda: True}))
    assert TestClient(app).get("/ready").json() == {"status": "ready"}
    app2 = FastAPI()
    app2.include_router(health_router({"postgres": broken}))
    r = TestClient(app2).get("/ready")
    assert r.status_code == 503 and "db down" in r.json()["failed"]["postgres"]


def test_scoring_contract_enforces_the_evidence_rule():
    from common.scoring import EvidenceLine, ScoreOutput, ScoreRequest, to_dimension_score, user_prompt

    req = ScoreRequest(
        dimension="demand_pain",
        rubric_version="demand_pain@v1",
        idea="CI log explainer",
        evidence=[EvidenceLine(evidence_id="card_a#c0", quote="logs are unreadable")],
    )
    ok = to_dimension_score(ScoreOutput(score=4, confidence=0.8, evidence_ids=["card_a#c0"], reason="r"), req, "m")
    assert ok.evidence_ids == ["card_a#c0"] and ok.confidence == 0.8
    invented = to_dimension_score(
        ScoreOutput(score=4, confidence=0.8, evidence_ids=["card_zzz#c9"], reason="r"), req, "m"
    )
    assert invented.abstained and invented.confidence == 0
    mixed = to_dimension_score(
        ScoreOutput(score=4, confidence=0.8, evidence_ids=["card_a#c0", "card_zzz#c9"]), req, "m"
    )
    assert mixed.evidence_ids == ["card_a#c0"] and mixed.confidence == pytest.approx(0.64)
    none = to_dimension_score(ScoreOutput(score=3, confidence=0.9), req, "m")
    assert none.abstained
    assert "<<DATA" in user_prompt("idea", req.evidence, {"n_sources": 1})


def test_load_rubric_latest_and_pinned():
    from common.rubrics import load_rubric

    assert load_rubric("risk")["rubric_version"] == "risk@v1"
    assert load_rubric("risk", 1)["anchors"][0]
