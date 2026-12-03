# M3 Orchestrator

Owner: Hussain Ali (24I-3029)

Supervisor that runs the **Validate** (Desc Fig. 3) and **Discover** (Desc Fig. 2) workflows as state machines (`src/graph.py`).
Each step is a function `ctx -> next_state`; the whole run is saved in Redis after every step, so `NEEDS_ANSWER` and
`WAITING_APPROVAL` survive a restart and `/answer` or `/approve` just change the state and continue.

```
Validate: INTAKE -> CACHE -> SCORING -> VERDICT -> CARD -> DONE        (CACHE hit -> DONE)
Discover: INTAKE -> [DEEP_SEARCH after approval] -> IDEAS -> VALIDATE_EACH -> RANK -> DONE
```

- Parallel agents: the four scorers run in parallel inside M9; M3 calls them once per idea.
- Retries and timeouts: `config/budgets.yaml` (`retries.max_attempts`, `timeout_s`); 5xx and timeouts are retried with back-off.
- Budgets: steps are counted here, tokens/cost/pages are read from M5; over a cap the run goes to `WAITING_APPROVAL` and asks (U4).
- Questions (U5): only when the answer changes a gate or the idea cannot be scored.
- Re-run only what changed: a what-if re-runs the scorer that owns the changed dimension and reuses the other scores.
- Every decision is a trace record (`transition`, `verdict_input`, `run_done`, ...). The verdict is whatever M11 returns.
- Replay: `python -m src.replay <run_id> --agentops http://agentops:8000 [--verify-engine http://verdict:8000]`.

API (gateway only): `POST /validate`, `POST /discover`, `GET /runs/{id}`, `GET /runs/{id}/events` (SSE),
`POST /runs/{id}/answer`, `POST /runs/{id}/approve`, `POST /ideas/{id}/challenge`, `POST /ideas/{id}/whatif`.
