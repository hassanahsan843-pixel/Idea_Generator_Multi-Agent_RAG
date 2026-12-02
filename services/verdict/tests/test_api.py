from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def body(mk):
    return mk(4.5).model_dump(mode="json")


def test_health_ready_metrics(mk):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}
    assert "verdict_total" in client.get("/metrics").text


def test_verdict_endpoint_returns_guide_shape(mk):
    r = client.post("/verdict", json=body(mk))
    assert r.status_code == 200
    v = r.json()
    for k in (
        "verdict",
        "stability",
        "score",
        "confidence",
        "gates",
        "weights",
        "thresholds",
        "scores",
        "weakest_dimension",
        "what_would_make_go",
        "sensitivity",
        "versions",
    ):
        assert k in v
    assert v["thresholds"] == {"T_go": 70.0, "T_no": 50.0, "floor": 1.5}
    assert len(v["scores"]) == 6


def test_verdict_rejects_missing_dimension(mk):
    b = body(mk)
    b["scores"].pop()
    assert client.post("/verdict", json=b).status_code == 422


def test_whatif_endpoint_bumps_version(mk):
    r = client.post("/whatif", json={"base": body(mk), "overrides": {"competition": 3.0}})
    assert r.status_code == 200 and r.json()["version"] == 2


def test_whatif_rejects_out_of_range(mk):
    r = client.post("/whatif", json={"base": body(mk), "overrides": {"competition": 7}})
    assert r.status_code == 422


def test_config_endpoint_shows_values_in_force():
    c = client.get("/config").json()
    assert c["thresholds"]["T_go"] == 70 and c["weights"]["portfolio"]["feasibility"] == 25
