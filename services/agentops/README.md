# M13 AgenticOps

Owner: Hussain Ali (24I-3029)

| Capability | Where |
|---|---|
| Tracing | `POST /trace` (Guide 2.3 record) -> `traces/<run_id>.jsonl` on a PVC; `GET /runs/{id}/trace` returns records + summary (cost, tokens, latency per agent, fallbacks, errors) |
| Budgets | `common.budget.RunBudget` (steps, tokens, pages, cost from `config/budgets.yaml`) enforced in M3; M5 enforces tokens/cost/pages for LLM and fetch calls; `GET /budgets/{run_id}` |
| Prompt and rubric registry | `GET /registry`: prompt, rubric, weights, thresholds and engine versions (files in git); each verdict stores the versions it used |
| Drift | `POST /drift/report` (CronJob `drift-report`): KB freshness and coverage, last ingestion run, verdict-distribution shift (total variation distance, alert above 0.2) |
| Dashboard | `/metrics`: cost per verdict, latency per agent, cache hits, fallbacks, approvals, blocked injections. Grafana: `monitoring/` |
| Replay | `python -m src.replay <run_id>` in `services/orchestrator` (re-runs the run from recorded outputs and re-checks the verdict) |
