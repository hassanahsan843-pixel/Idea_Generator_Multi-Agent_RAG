import asyncio
import time

import fakeredis
import pytest
from fastapi.testclient import TestClient

from src import replay as rp
from src.graph import advance, new_run
from src.main import create_app
from tests.conftest import IDEA, m11


@pytest.fixture
def client(be, world):
    app = create_app(fakeredis.FakeRedis(decode_responses=True), be)
    with TestClient(app) as c:
        c.world = world
        yield c


def wait_for(client, run_id, states, timeout=5):
    t = time.time()
    while time.time() - t < timeout:
        r = client.get(f"/runs/{run_id}").json()
        if r["state"] in states:
            return r
        time.sleep(0.02)
    raise AssertionError(f"run stuck: {r}")


def test_validate_returns_a_run_id_then_a_card(client):
    r = client.post("/validate", json={"user_id": "u1", "idea_text": IDEA})
    assert r.status_code == 202
    run = wait_for(client, r.json()["run_id"], {"DONE", "FAILED"})
    assert run["state"] == "DONE" and run["result"]["verdict"] == "GO"


def test_unknown_run_is_404_and_bad_input_is_422(client):
    assert client.get("/runs/run_nope").status_code == 404
    assert client.post("/validate", json={"user_id": "u1", "idea_text": "x"}).status_code == 422
    assert client.post("/discover", json={"user_id": "u1", "n_ideas": 9}).status_code == 422


def test_question_answer_over_http(client):
    client.world.profile.update(hours_per_week=0, weeks_available=0)
    rid = client.post("/validate", json={"user_id": "u1", "idea_text": IDEA}).json()["run_id"]
    run = wait_for(client, rid, {"NEEDS_ANSWER"})
    assert run["pending"]["id"] == "hours"
    assert client.post(f"/runs/{rid}/answer", json={"question_id": "hours", "answer": "lots"}).status_code == 422
    assert (
        client.post(f"/runs/{rid}/answer", json={"question_id": "hours", "answer": "10 hours for 12 weeks"}).status_code
        == 202
    )
    assert wait_for(client, rid, {"DONE"})["result"]["verdict"] == "GO"


def test_approval_over_http(client):
    client.world.validators_budget_402 = 1
    rid = client.post("/validate", json={"user_id": "u1", "idea_text": IDEA}).json()["run_id"]
    wait_for(client, rid, {"WAITING_APPROVAL"})
    assert client.post(f"/runs/{rid}/approve", json={"decision": "approved"}).status_code == 202
    assert wait_for(client, rid, {"DONE", "FAILED"})["state"] == "DONE"
    assert client.post(f"/runs/{rid}/approve", json={"decision": "approved"}).status_code == 409


def test_events_stream_carries_states_and_the_result(client):
    rid = client.post("/validate", json={"user_id": "u1", "idea_text": IDEA}).json()["run_id"]
    wait_for(client, rid, {"DONE"})
    text = client.get(f"/runs/{rid}/events").text
    assert "event: state" in text and "event: result" in text and "event: end" in text


def test_challenge_and_whatif_over_http(client):
    rid = client.post("/validate", json={"user_id": "u1", "idea_text": IDEA}).json()["run_id"]
    card = wait_for(client, rid, {"DONE"})["result"]
    iid = card["idea_id"]
    ch = client.post(f"/ideas/{iid}/challenge", json={"user_id": "u1", "dimension": "demand_pain"}).json()
    assert ch["action"] == "remove" and ch["verdict"]["version"] == 2
    d = next(s for s in ch["verdict"]["scores"] if s["dimension"] == "demand_pain")
    assert ch["verdict"]["adjustments"] and d["score"] == 3.5  # 4.0 - 0.5, computed by M11
    prev = client.post(
        f"/ideas/{iid}/whatif",
        json={
            "user_id": "u1",
            "version": 1,
            "dimension": "competition",
            "change": "narrow",
            "to_score": 5,
            "preview": True,
        },
    ).json()
    assert prev["preview"] and prev["verdict"]["version"] == 2
    ap = client.post(
        f"/ideas/{iid}/whatif",
        json={"user_id": "u1", "version": 1, "dimension": "competition", "change": "Narrow to Python"},
    )
    run = wait_for(client, ap.json()["run_id"], {"DONE", "FAILED"})
    assert run["state"] == "DONE" and ap.json()["version"] == 2


def test_health_ready_metrics(client):
    assert client.get("/health").status_code == 200 and client.get("/ready").json() == {"status": "ready"}
    assert "orchestrator_runs_total" in client.get("/metrics").text


# ---------------------------------------------------------------- replay
async def test_replay_reproduces_the_run_from_recorded_tool_results(world, mkctx):
    sink: list[dict] = []
    run = new_run("validate", "u1", idea_text=IDEA)
    sink.append(
        {
            "run_id": run["id"],
            "kind": "decision",
            "tool": "run_request",
            "agent": "orchestrator",
            "input": {"kind": "validate", "user_id": "u1", "fields": {"idea_text": IDEA}},
        }
    )
    out = await advance(mkctx(run, sink))
    n_before = sum(len(world.calls) for _ in [0])
    report = await rp.replay(sink)
    assert report["same_outcome"] and report["replayed"] == {"state": "DONE", "verdict": out["result"]["verdict"]}
    assert report["unused_recordings"] == 0 and report["calls_replayed"] > 5
    assert len(world.calls) == n_before  # replay touched no live service


async def test_replay_fails_loudly_if_a_recording_is_missing(world, mkctx):
    sink: list[dict] = []
    run = new_run("validate", "u1", idea_text=IDEA)
    sink.append(
        {
            "run_id": run["id"],
            "kind": "decision",
            "tool": "run_request",
            "agent": "orchestrator",
            "input": {"kind": "validate", "user_id": "u1", "fields": {"idea_text": IDEA}},
        }
    )
    await advance(mkctx(run, sink))
    broken = [r for r in sink if not (r.get("tool") or "").startswith("validators:")]
    out = await rp.replay(broken)
    assert out["replayed"]["state"] == "FAILED" and not out["same_outcome"]


async def test_replay_of_the_engine_is_deterministic(world, mkctx):
    """The recorded verdict input, run through M11 again, gives the same verdict and score."""
    sink: list[dict] = []
    await advance(mkctx(new_run("validate", "u1", idea_text=IDEA), sink))
    vin = next(r for r in sink if r["tool"] == "verdict_input")
    from common import VerdictRequest
    from tests.conftest import CFG

    again = m11.compute_verdict(VerdictRequest(**vin["input"]), CFG)
    assert (again.verdict, again.score) == (vin["output"]["verdict"], vin["output"]["score"])


def test_asyncio_import_used():
    assert asyncio.iscoroutinefunction(rp.replay)
