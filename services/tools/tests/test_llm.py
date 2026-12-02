import httpx

from src.settings import settings

URL = "https://api.groq.com/openai/v1/chat/completions"
MSG = {"messages": [{"role": "user", "content": "hi"}], "run_id": "run_9", "agent": "test"}


def _ok(content="hello", tin=100, tout=20):
    return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": content}}],
                                     "usage": {"prompt_tokens": tin, "completion_tokens": tout}})


def test_llm_not_configured(client):
    r = client.post("/llm", json=MSG)
    assert r.status_code == 503 and r.json()["error"] == "llm_not_configured"


def test_llm_call_counts_tokens_cost_and_caches(client, mock_http, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "k")
    monkeypatch.setattr(settings, "llm_price_in_per_mtok", 1.0)
    monkeypatch.setattr(settings, "llm_price_out_per_mtok", 2.0)
    route = mock_http.post(URL).mock(return_value=_ok())
    a = client.post("/llm", json=MSG).json()
    b = client.post("/llm", json=MSG).json()
    assert a["content"] == "hello" and a["tokens_in"] == 100
    assert abs(a["cost_usd"] - (100 * 1 + 20 * 2) / 1e6) < 1e-12
    assert b["cache_hit"] is True and route.call_count == 1
    status = client.get("/budget/run_9").json()
    assert status["tokens"]["spent"] == 120
    assert route.calls[0].request.headers["Authorization"] == "Bearer k"


def test_llm_token_budget(client, mock_http, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "k")
    big = int(client.app.state.layer.budget.limits.max_tokens)
    mock_http.post(URL).mock(return_value=_ok(tin=big, tout=1))
    assert client.post("/llm", json={**MSG, "temperature": 0.5}).status_code == 200
    r = client.post("/llm", json={**MSG, "temperature": 0.5})
    assert r.status_code == 402 and r.json()["kind"] == "tokens"
