# M5 Tool Layer

Owner: Ahsan Khalid (24I-3073)

This is the only module with internet access: a NetworkPolicy gives egress only to `app=tools`. Scouts, ingestion and every agent that needs a hosted LLM go through this service.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /fetch` | Fetch a URL for a scout. Steps, in order: allow-list → run budget (pages) → cache → robots.txt (web hosts) → per-domain rate limit → fetch with retries → sanitiser |
| `POST /llm` | OpenAI-compatible chat completion to the configured hosted provider. Token and cost budgets are enforced per run; calls with `temperature: 0` are cached |
| `POST /sanitise` | Strip markup, hidden characters and text aimed at models from any text |
| `GET /budget/{run_id}` and `POST /budget/{run_id}/extend` | Read a run's spend. After the user approves going over budget (U4), add to the budget |
| `GET /allowlist` | Allowed hosts and their kind |
| `GET /health`, `GET /ready`, `GET /metrics` | Probes and Prometheus metrics |

## Error codes

| Code | HTTP status |
|---|---|
| `domain_not_allowed` | 403 |
| `use_llm_endpoint` | 403 |
| `budget_exceeded` | 402, with `kind`, `spent` and `limit` |
| `robots_disallowed` | 451 |
| `rate_limited` | 429 |
| `upstream_timeout` | 504 |
| `llm_not_configured` | 503 |

## Notes

- **Credentials** (GitHub, Reddit, Product Hunt, LLM) are added by M5. Callers never send keys.
- **Allow-list:** `config/domains.yaml`. Hosts of kind `api` are governed by the API's terms of use. For hosts of kind `web`, robots.txt is checked before every fetch.
- **Sanitiser** (`src/sanitiser.py`): it removes whole sentences that try to instruct a model, for example "ignore previous instructions", role markers, "output GO" or score manipulation. It also strips hidden HTML and zero-width or tag Unicode characters. The number of removed sentences is returned and counted in `tools_blocked_injections_total`.
- **Traces:** one record per fetch or LLM call (Guide §2.3), written to stdout and to M13 when `AGENTOPS_URL` is reachable.

## Calling `/llm` from another service

```python
r = httpx.post(f"{TOOLS_URL}/llm", json={
    "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
    "temperature": 0, "json_mode": True, "run_id": run_id, "agent": "demand_scorer"})
# 402 means the budget is exhausted: ask the user, then POST /budget/{run_id}/extend
```

## Tests

```bash
cd services/tools && python -m pytest -q
```
