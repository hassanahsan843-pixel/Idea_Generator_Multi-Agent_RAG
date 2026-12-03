from src.schemas import CacheKeyIn
from src.services.cache import make_key

VERDICT = {
    "run_id": "run_1",
    "verdict": "GO",
    "stability": "BORDERLINE",
    "score": 70.5,
    "confidence": 0.74,
    "scores": [
        {
            "dimension": d,
            "score": 3.0,
            "confidence": 0.7,
            "evidence_ids": ["card_a#c0"],
            "reason": "r",
            "rubric_version": f"{d}@v1",
        }
        for d in ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning")
    ],
}
IDEA = "A tool that explains CI failures in plain English for students."


def new_idea(client, user, title="CI explainer"):
    return client.post("/ideas", json={"user_id": user["id"], "title": title, "text": IDEA}).json()


# ---------------------------------------------------------------- auth (U1)
def test_register_login_and_default_profile(client):
    r = client.post("/users", json={"email": "A@Example.com", "password": "longenough1"})
    assert r.status_code == 201 and r.json()["email"] == "a@example.com"
    assert client.post("/users/verify", json={"email": "a@example.com", "password": "longenough1"}).status_code == 200
    p = client.get(f"/profiles/{r.json()['id']}").json()
    assert p["version"] == 1 and p["goal"] == "portfolio"


def test_password_is_hashed_not_stored(client):
    from sqlalchemy import text

    client.post("/users", json={"email": "x@example.com", "password": "supersecret1"})
    h = client.app.state.engine.connect().execute(text("select hash from users")).scalar()
    assert h.startswith("$2") and "supersecret1" not in h


def test_duplicate_email_and_wrong_password(client, user):
    assert client.post("/users", json={"email": "ali@example.com", "password": "another one 1"}).status_code == 409
    wrong = client.post("/users/verify", json={"email": "ali@example.com", "password": "wrong password"})
    unknown = client.post("/users/verify", json={"email": "nobody@example.com", "password": "wrong password"})
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()


def test_short_password_and_bad_email_rejected(client):
    assert client.post("/users", json={"email": "a@example.com", "password": "short"}).status_code == 422
    assert client.post("/users", json={"email": "not-an-email", "password": "longenough1"}).status_code == 422


# ---------------------------------------------------------------- profile versions
def test_profile_version_bumps_only_when_it_changes(client, user):
    uid = user["id"]
    body = {
        "skills": ["python"],
        "hours_per_week": 10,
        "weeks_available": 12,
        "team_size": 2,
        "compute": "laptop",
        "goal": "startup",
        "interests": ["education"],
    }
    assert client.put(f"/profiles/{uid}", json=body).json()["version"] == 2
    assert client.put(f"/profiles/{uid}", json=body).json()["version"] == 2  # same content, same version
    assert client.put(f"/profiles/{uid}", json={**body, "hours_per_week": 20}).json()["version"] == 3


def test_profile_validation(client, user):
    assert client.put(f"/profiles/{user['id']}", json={"hours_per_week": -1}).status_code == 422
    assert client.put(f"/profiles/{user['id']}", json={"goal": "lottery"}).status_code == 422
    assert client.put("/profiles/u_nobody", json={}).status_code == 404


# ---------------------------------------------------------------- ideas, versions, verdicts (U9)
def test_idea_versions_and_history(client, user):
    uid = user["id"]
    idea = new_idea(client, user)
    assert idea["latest_version"] == 1 and idea["latest_verdict"] is None
    v2 = client.post(
        f"/ideas/{idea['id']}/versions",
        params={"user_id": uid},
        json={"text": IDEA + " Narrowed to Python projects.", "change_note": "Narrow segment"},
    ).json()
    assert v2["version"] == 2
    vs = client.get(f"/ideas/{idea['id']}/versions", params={"user_id": uid}).json()
    assert [v["version"] for v in vs] == [1, 2] and vs[1]["change_note"] == "Narrow segment"


def test_verdict_saved_with_dimension_scores_and_listed(client, user):
    uid = user["id"]
    idea = new_idea(client, user)
    r = client.put(f"/ideas/{idea['id']}/versions/1/verdict", params={"user_id": uid}, json={"verdict": VERDICT})
    assert r.status_code == 200
    got = client.get(f"/ideas/{idea['id']}/verdict", params={"user_id": uid}).json()
    assert got["verdict"] == "GO" and len(got["scores"]) == 6
    listed = client.get("/ideas", params={"user_id": uid}).json()
    assert listed[0]["latest_verdict"] == "GO" and listed[0]["latest_stability"] == "BORDERLINE"
    # re-running the same version replaces its verdict instead of failing
    again = client.put(
        f"/ideas/{idea['id']}/versions/1/verdict",
        params={"user_id": uid},
        json={"verdict": {**VERDICT, "verdict": "PIVOT", "score": 60}},
    )
    assert again.status_code == 200
    assert client.get(f"/ideas/{idea['id']}/verdict", params={"user_id": uid}).json()["verdict"] == "PIVOT"


def test_compare_two_ideas_on_all_six_dimensions(client, user):
    uid = user["id"]
    ids = []
    for t in ("One", "Two"):
        i = new_idea(client, user, t)
        client.put(f"/ideas/{i['id']}/versions/1/verdict", params={"user_id": uid}, json={"verdict": VERDICT})
        ids.append(i["id"])
    rows = client.get("/compare", params={"user_id": uid, "ids": ",".join(ids)}).json()
    assert len(rows) == 2 and all(len(r["dimensions"]) == 6 for r in rows)
    assert client.get("/compare", params={"user_id": uid, "ids": ids[0]}).status_code == 422


def test_other_users_cannot_see_my_ideas(client, user):
    idea = new_idea(client, user)
    other = client.post("/users", json={"email": "bob@example.com", "password": "bobs password"}).json()
    assert client.get(f"/ideas/{idea['id']}", params={"user_id": other["id"]}).status_code == 404
    assert client.get("/ideas", params={"user_id": other["id"]}).json() == []


def test_conversation_turns(client, user):
    idea = new_idea(client, user)
    p = {"user_id": user["id"]}
    client.post(f"/ideas/{idea['id']}/turns", params=p, json={"role": "system", "text": "How many hours do you have?"})
    client.post(f"/ideas/{idea['id']}/turns", params=p, json={"role": "user", "text": "About 10 per week"})
    assert [t["role"] for t in client.get(f"/ideas/{idea['id']}/turns", params=p).json()] == ["system", "user"]


# ---------------------------------------------------------------- runs, approvals, traces
def test_run_lifecycle_and_approval(client, user):
    assert client.post("/runs", json={"id": "run_1", "user_id": user["id"], "kind": "validate"}).status_code == 201
    assert client.post("/runs", json={"id": "run_1", "user_id": user["id"], "kind": "validate"}).status_code == 409
    assert client.patch("/runs/run_1", json={"status": "WAITING_APPROVAL"}).json()["status"] == "WAITING_APPROVAL"
    a = client.post("/approvals", json={"run_id": "run_1", "action": "deep_search", "estimated_cost_usd": 0.03}).json()
    assert a["decision"] == "pending"
    assert client.post(f"/approvals/{a['id']}/decision", json={"decision": "approved"}).json()["decision"] == "approved"
    assert client.post(f"/approvals/{a['id']}/decision", json={"decision": "declined"}).status_code == 409


def test_trace_index_upsert(client):
    client.put(
        "/traces-index", json={"run_id": "run_9", "cost_usd": 0.01, "latency_ms": 900, "status": "DONE", "steps": 12}
    )
    client.put(
        "/traces-index", json={"run_id": "run_9", "cost_usd": 0.02, "latency_ms": 950, "status": "DONE", "steps": 14}
    )
    assert client.get("/traces-index/run_9").json()["cost_usd"] == 0.02


# ---------------------------------------------------------------- cache (Guide section 12)
KEY = dict(
    idea_text="Idea A",
    profile_version=1,
    rubric_version="r1",
    weights_version="w1",
    thresholds_version="t1",
    engine_version="m11@v1",
)


def test_cache_key_changes_with_every_version():
    base = make_key(CacheKeyIn(**KEY))
    assert make_key(CacheKeyIn(**KEY)) == base
    assert make_key(CacheKeyIn(**{**KEY, "idea_text": "  idea   a "})) == base  # whitespace and case do not matter
    for field, new in [
        ("idea_text", "Idea B"),
        ("profile_version", 2),
        ("rubric_version", "r2"),
        ("weights_version", "w2"),
        ("thresholds_version", "t2"),
        ("engine_version", "m11@v2"),
    ]:
        assert make_key(CacheKeyIn(**{**KEY, field: new})) != base, field


def test_cache_miss_then_hit_is_visible(client):
    key = client.post("/cache/key", json=KEY).json()["key"]
    assert client.get(f"/cache/verdict/{key}").status_code == 404
    client.put("/cache", json={"key": key, "value": {"verdict": "GO"}})
    hit = client.get(f"/cache/verdict/{key}").json()
    assert hit == {"cache_hit": True, "value": {"verdict": "GO"}}
    assert "cache_hits_total" in client.get("/metrics").text


def test_profile_change_makes_old_cache_entry_unreachable(client, user):
    uid = user["id"]
    v1 = client.get(f"/profiles/{uid}").json()["version"]
    k1 = client.post("/cache/key", json={**KEY, "profile_version": v1}).json()["key"]
    client.put("/cache", json={"key": k1, "value": {"verdict": "GO"}})
    client.put(f"/profiles/{uid}", json={"goal": "startup", "skills": ["go"]})
    v2 = client.get(f"/profiles/{uid}").json()["version"]
    k2 = client.post("/cache/key", json={**KEY, "profile_version": v2}).json()["key"]
    assert k1 != k2 and client.get(f"/cache/verdict/{k2}").status_code == 404


def test_health_ready_metrics(client):
    assert client.get("/health").status_code == 200
    assert client.get("/ready").json() == {"status": "ready"}
