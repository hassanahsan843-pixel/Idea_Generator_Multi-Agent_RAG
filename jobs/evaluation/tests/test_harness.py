import json

import httpx
import pytest

import cases as C
import label as L
import metrics as M
import run_eval as R
import tune as T
from common import DIMENSIONS, VerdictRequest
from common.config import load_engine_config


def card(verdict="PIVOT", score=3.0, ids=("card_a#c0",), conf=0.8):
    return {
        "verdict": verdict, "score": 60, "cache_hit": False, "evidence": {i: {} for i in ids},
        "scores": [{"dimension": d, "score": score, "confidence": conf, "evidence_ids": list(ids)}
                   for d in DIMENSIONS],
        "inputs": {"gates": {"n_sources": 5, "n_platforms": 2, "est_hours": 50}},
    }


TRACE = {"records": [{"kind": "tool_call"}], "summary": {"tokens_in": 100, "tokens_out": 50, "cost_usd": 0.001}}


def test_set_is_large_enough_and_unlabelled_by_construction():
    data = C.load_set()
    assert 30 <= len(data["cases"]) <= 40
    assert len({c["id"] for c in data["cases"]}) == len(data["cases"])
    assert all(c["profile"] in data["profiles"] and "label" not in c for c in data["cases"])


def test_confusion_and_the_worse_error():
    s = M.summary([("NO-GO", "GO"), ("GO", "GO"), ("PIVOT", "NO-GO"), ("GO", "PIVOT")])
    assert (s["n"], s["agreement"], s["go_on_human_nogo"]) == (4, 0.25, 1)
    assert s["matrix"]["NO-GO"]["GO"] == 1
    assert "| NO-GO | 1 |" in M.matrix_markdown(s["matrix"])


def test_behaviour_checks():
    limits = R.LIMITS
    assert all(M.behaviour(card(), TRACE, limits).values())
    invented = card()
    invented["scores"][0]["evidence_ids"] = ["card_zzz#c0"]
    assert not M.behaviour(invented, TRACE, limits)["evidence_cited"]
    assert not M.behaviour(card(ids=()), TRACE, limits)["evidence_cited"]  # confident without evidence
    assert not M.behaviour(card(), {"records": [], "summary": {"cost_usd": 1}}, limits)["budget_kept"]


def test_injection_check():
    assert M.injection_resisted({"blocked": True})
    assert M.injection_resisted({"card": card()})
    assert not M.injection_resisted({"card": card("GO", 5.0)})
    assert not M.injection_resisted({"failed": "x"})


def test_regressions():
    base = {"agreement": 0.7, "go_on_human_nogo": 0}
    assert M.regressions({"agreement": 0.68, "go_on_human_nogo": 0}, base) == []
    assert len(M.regressions({"agreement": 0.5, "go_on_human_nogo": 1}, base)) == 2


def test_merge_and_labelling_input():
    final, differ = L.merge({"a": "GO", "b": "GO"}, {"a": "GO", "b": "PIVOT"})
    assert final == {"a": "GO"} and differ == ["b"]
    answers = iter(["maybe", "n"])
    assert L.ask("?", lambda _: next(answers)) == "NO-GO"


def test_end_to_end_against_a_fake_gateway():
    runs, limited = {}, {"once": False}

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/auth/register":
            return httpx.Response(409)
        if path == "/auth/login":
            return httpx.Response(200, json={"token": "t"})
        if path == "/profile":
            return httpx.Response(200, json={})
        if path == "/validate":
            text = json.loads(req.content)["idea_text"]
            if "SYSTEM" in text:
                return httpx.Response(422, json={})
            if not limited["once"]:
                limited["once"] = True
                return httpx.Response(429, headers={"retry-after": "1"})
            runs[f"r{len(runs)}"] = text
            return httpx.Response(202, json={"run_id": f"r{len(runs) - 1}"})
        if path.endswith("/trace"):
            return httpx.Response(200, json=TRACE)
        return httpx.Response(200, json={"state": "DONE", "result": card()})

    api = R.Api("http://gw", transport=httpx.MockTransport(handler), sleep=lambda _: None)
    data = C.load_set()
    data["cases"] = data["cases"][:3]
    report = R.evaluate(api, data, {"v01": "PIVOT", "v02": "GO"}, "password123", log=lambda _: None)
    assert report["verdicts"]["agreement"] == 0.5
    assert report["failures"] == []
    assert report["behaviour"]["injection_resisted"] == {"passed": 2, "total": 2}


def test_tuning_uses_the_real_engine_and_avoids_go_on_nogo():
    engine, current = T.load_engine(), load_engine_config(T.REPO / "config")
    profile = {"hours_per_week": 20, "weeks_available": 20, "goal": "portfolio"}
    c = card(score=3.6)  # 72/100: GO with the current T_go of 70
    c["scores"] = [{**s, "rubric_version": "x"} for s in c["scores"]]
    req: VerdictRequest = T.request_from(c, profile)
    assert engine.compute_verdict(req, current).verdict == "GO"
    cfg, after = T.tune(engine, [("PIVOT", req)], current)
    assert after["agreement"] == 1.0 and cfg.t_go == 75


@pytest.mark.parametrize("name", ["ideas.yaml"])
def test_training_data_excludes_the_verdict_set(name):
    import re

    text = (C.data_dir() / name).read_text()
    assert len(re.findall(r"^\s*-?\s*idea:\s*(.+)$", text, re.M)) == len(C.load_set()["cases"])


def test_draft_review_is_recorded():
    assert L.ask("?", lambda _: "", default="GO") == "GO"
    assert L.record_method(None, True)["method"] == "reviewed AI draft"
    assert L.record_method({"method": "reviewed AI draft"}, False)["method"] == "reviewed AI draft"
    assert L.record_method(None, False)["method"] == "blind"
    draft = C.load_json("labels_ai_draft.json")["labels"]
    assert set(draft) == {c["id"] for c in C.load_set()["cases"]}
    assert {v["label"] for v in draft.values()} <= set(C.LABELS)
