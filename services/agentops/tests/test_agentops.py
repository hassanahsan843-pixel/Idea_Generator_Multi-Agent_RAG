import httpx
import pytest
from fastapi.testclient import TestClient

from src import drift
from src.main import create_app
from src.store import TraceStore, summarise


@pytest.fixture
def store(tmp_path):
    return TraceStore(tmp_path)


@pytest.fixture
def client(store):
    app = create_app(store, httpx.AsyncClient())
    with TestClient(app) as c:
        yield c


def rec(run="run_1", step=1, agent="demand_scorer", **kw):
    return {"run_id": run, "step_id": step, "agent": agent, "kind": "llm_call", "ts": "2026-12-02T10:00:00+00:00", **kw}


def test_trace_records_keep_arrival_order_and_can_be_tailed(client):
    for s in (2, 1, 3):
        assert (
            client.post(
                "/trace", json=rec(step=s, cost_usd=0.001, tokens_in=100, tokens_out=20, latency_ms=300)
            ).status_code
            == 202
        )
    r = client.get("/runs/run_1/trace").json()
    assert [x["seq"] for x in r["records"]] == [1, 2, 3]  # services have their own step ids; seq is the arrival order
    assert [x["seq"] for x in client.get("/runs/run_1/trace", params={"after": 2}).json()["records"]] == [3]
    assert r["summary"]["cost_usd"] == 0.003 and r["summary"]["tokens_in"] == 300 and r["summary"]["steps"] == 3


def test_summary_counts_fallbacks_errors_cache_hits_and_done(client):
    client.post("/trace", json=rec(step=1, tool="fallback"))
    client.post("/trace", json=rec(step=2, error="timeout"))
    client.post("/trace", json=rec(step=3, cache_hit=True))
    client.post("/trace", json=rec(step=4, agent="orchestrator", kind="decision", tool="run_done"))
    s = client.get("/runs/run_1/trace").json()["summary"]
    assert (s["fallbacks"], s["errors"], s["cache_hits"], s["status"]) == (1, 1, 1, "DONE")


def test_missing_run_is_404_and_path_traversal_is_refused(client):
    assert client.get("/runs/run_nope/trace").status_code == 404
    assert client.post("/trace", json=rec(run="../../etc/passwd")).status_code == 422
    assert client.post("/trace", json={"agent": "x"}).status_code == 422  # no run id


def test_huge_fields_are_clipped(store):
    store.append({"run_id": "r", "step_id": 1, "agent": "a", "output": "x" * 150000})
    assert len(store.read("r")[0]["output"]) < 100100


def test_metrics_expose_what_the_dashboard_needs(client):
    client.post("/trace", json=rec(tool="fallback", cost_usd=0.002, latency_ms=400))
    client.post("/trace", json=rec(step=2, tool="approval_granted", kind="decision"))
    client.post("/trace", json=rec(step=3, tool="injection_blocked", kind="decision"))
    client.post("/verdicts/record", json={"run_id": "run_1", "verdict": "GO", "stability": "STABLE"})
    m = client.get("/metrics").text
    for name in (
        "agentops_cost_usd_total",
        "agentops_agent_latency_seconds",
        "agentops_fallbacks_total",
        "agentops_approvals_total",
        "agentops_blocked_injections_total",
        "agentops_verdicts_total",
        "agentops_cache_hits_total",
    ):
        assert name in m


def test_budget_view_and_extension(client):
    client.post("/trace", json=rec(cost_usd=0.01, tokens_in=500))
    b = client.get("/budgets/run_1").json()
    assert b["config"]["max_steps"] == 80 and b["spent"]["cost_usd"] == 0.01
    assert client.post("/budgets/run_1/extend", json={"kind": "cost_usd", "amount": 0.05}).json()["extended"] == {
        "cost_usd": 0.05
    }
    assert client.post("/budgets/run_1/extend", json={"kind": "bogus", "amount": 1}).status_code == 422


def test_registry_lists_prompt_rubric_and_config_versions(client):
    r = client.get("/registry").json()
    assert r["prompts"]["ideator"] == "ideator@v1" and r["rubrics"]["risk"] == "risk@v1"
    assert r["config"]["thresholds"] == "t1" and r["config"]["weights"] == "w1"


# ---------------------------------------------------------------- drift
def test_verdict_shift_detects_a_change_and_ignores_noise():
    stable = ["GO", "PIVOT", "NO-GO", "PIVOT"] * 25
    assert drift.verdict_shift(stable)["status"] == "stable"
    shifted = ["GO"] * 50 + ["NO-GO"] * 50
    r = drift.verdict_shift(shifted)
    assert r["status"] == "shifted" and r["tv_distance"] == 1.0
    assert drift.verdict_shift(["GO"] * 4)["status"] == "not_enough_data"


def test_total_variation_bounds():
    a = {"GO": 1.0}
    assert drift.total_variation(a, a) == 0 and drift.total_variation(a, {"NO-GO": 1.0}) == 1.0


def test_freshness_and_coverage_alerts():
    assert drift.freshness_alerts({"published_last_90d_share": 0.05, "sources": {"hn": {"last_fetched": None}}}) != []
    assert drift.freshness_alerts({"published_last_90d_share": 0.5, "sources": {"hn": {"last_fetched": "x"}}}) == []
    bad = drift.coverage_alerts({"by_source": {"a": 10, "b": 500}, "untagged_share": 0.7})
    assert (
        any("only 10" in a for a in bad)
        and any("Fewer than 3" in a for a in bad)
        and any("niche tag" in a for a in bad)
    )
    assert drift.coverage_alerts({"by_source": {"a": 500, "b": 500, "c": 500}, "untagged_share": 0.1}) == []


def test_drift_report_endpoint_saves_a_report(client, store, monkeypatch):
    def handler(req):
        if req.url.path == "/freshness":
            return httpx.Response(
                200, json={"published_last_90d_share": 0.4, "sources": {"hackernews": {"last_fetched": "x"}}}
            )
        if req.url.path == "/coverage":
            return httpx.Response(
                200,
                json={
                    "cards": 2603,
                    "by_source": {"hackernews": 1085, "yc": 899, "github": 619},
                    "by_kind": {},
                    "by_niche_tag": {"devtools": 10},
                    "untagged_share": 0.2,
                    "multi_platform_cards": 3,
                },
            )
        return httpx.Response(200, json=[{"run_id": "ing_1", "added": 5}])

    client.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    for _ in range(12):
        client.post("/verdicts/record", json={"run_id": "r", "verdict": "GO"})
    r = client.post("/drift/report").json()
    assert r["ok"] and r["coverage"]["cards"] == 2603 and r["last_ingestion"]["run_id"] == "ing_1"
    assert client.get("/drift/latest").json()["coverage"]["cards"] == 2603
    assert (store.root / "drift" / "latest.json").exists()


def test_drift_report_502_when_kb_is_down(client):
    client.app.state.http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("x")))
    )
    assert client.post("/drift/report").status_code == 502


def test_summarise_empty_run():
    assert summarise("r", [])["status"] == "RUNNING"
