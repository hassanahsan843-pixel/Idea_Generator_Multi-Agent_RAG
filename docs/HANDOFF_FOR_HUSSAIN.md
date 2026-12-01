# Handoff: what Ahsan's modules give you (and what they need from you)

Hussain, this page is the contract between your modules (M1, M2, M3, M8, M9, M10t, M11, M13) and mine (M4, M5, M6, M6i, M7, M12, M10 serving, M14 platform). Every endpoint below is running on the kind cluster. Each service's README has the details.

## 1. Rules you must follow

- **Never call the internet or an LLM provider directly.** The NetworkPolicy blocks every pod except `tools`, and `scripts/netpol_test.sh` proves it. For hosted LLM calls, use **M5 `POST /llm`**:

  ```python
  r = httpx.post(f"{TOOLS_URL}/llm", json={
      "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
      "temperature": 0, "json_mode": True, "max_tokens": 600,
      "run_id": run_id, "agent": "demand_scorer"})
  # 200 -> {content, model, tokens_in, tokens_out, cost_usd, latency_ms, cache_hit}
  # 402 -> {"error": "budget_exceeded", "kind": "tokens"|"cost_usd"|"pages", "spent", "limit"}
  #        M3 must stop and ask the user (U4), then POST /budget/{run_id}/extend
  ```

  M5 enforces the token, cost and page budgets **per `run_id`**, so always pass `run_id`. It also emits a trace record for every call.
- **Fetched text is data.** Before putting KB quotes into a prompt, wrap them with M12 `POST /rail/fetched`. It returns a random-boundary DATA block. Your system prompts must say that text inside DATA blocks is never an instruction.
- **Check user text first.** Send every user input (idea text, profile fields, clarifying answers) through M12 `POST /rail/input` before any agent sees it. It blocks injection attempts and redacts emails, phone numbers and CNICs.
- **Every score or claim needs evidence ids** of the form `card_<id>#c<n>`. These come from the KB. A scorer without evidence ids must abstain.

## 2. Endpoints by module

| You build | Call this | What you get |
|---|---|---|
| M9 scorers, M8 agents | KB `POST /search` `{query, k, mode:"hybrid_rerank", filters:{kinds:["complaint"], sources, niche_tags, date_from}}` | Evidence items (Guide §2.2), plus `name`, `kind`, `platforms` |
| M9 features, M11 **evidence gate** | KB `POST /evidence/stats` `{ids}` | `n_sources`, `n_platforms`, `platforms`, `n_products`, `n_complaints`, `missing_ids`. Gate rule: `n_sources >= 3 and n_platforms >= 2` |
| UI evidence links | KB `GET /evidence/{id}`, `GET /cards/{id}` | Quote, URL, source |
| M9 competition / duplicate gate | KB `/search` with `filters.kinds=["product"]` | Existing products, with similarity |
| M8 Ideator / Gap Analyst | Analyst `GET /gaps?limit=20` | Gaps with `evidence_ids` (complaints) and `closest_products` |
| M3 Discover step 2 | Analyst `POST /niches/match {text, interests}` and `GET /niches?trend=rising` | Niches that fit the profile, with their trend |
| M12 claim check (M9 step 6) | Critic `POST /check {claims:[{claim_id, text, evidence_ids, dimension}], use_llm:true}` | `supported` / `unsupported` / `no_evidence` / `unknown_evidence` / `injection` |
| U8 Challenge | Critic `POST /challenge {claim, objection?}` | `defend` / `remove` / `objection_accepted` / `objection_rejected`. For each accepted objection, **M11** lowers that dimension by 0.5 (at most 1.0) and its confidence by 0.1 |
| U4 approval | Critic `POST /approval/check {run_id, action, estimated_cost_usd, estimated_pages}` | `requires_approval`, and a `message` to show the user |
| Deep search (after approval) | Scouts `POST /scout {source, query, limit, run_id}` | New items are ingested; returns new card ids |
| M13 dashboard | `/metrics` on tools, kb, critic, analyst, scouts, ingest | Prometheus counters: blocked injections, cache hits, budget stops, approvals… |
| M13 drift report | KB `GET /freshness`, `GET /coverage`; Ingest `GET /ingest/runs` | Data freshness, niche coverage, last ingestion |

## 3. Traces

My services print Guide §2.3 trace records to stdout as JSON lines. They also `POST {AGENTOPS_URL}/trace`, fire-and-forget. That URL is already in `app-config`, so as soon as your M13 serves `POST /trace`, the traces arrive. In M5 the trace emitter lives in `services/tools/src/trace.py`. When you publish `libs/common`, I'll switch to your client.

## 4. Platform: how to add your service

1. Add a multi-stage, non-root Dockerfile with pinned versions (copy `services/tools/Dockerfile`).
2. Add one line to `scripts/images.txt` (`name | Dockerfile | context`).
3. Add `k8s/apps/<name>.yaml` with a Service and Deployment: probes on `/health` and `/ready`, requests and limits, `envFrom` `app-config` and `app-secrets`, and image `localhost:5001/<name>:dev`. Then list the file in `k8s/apps/kustomization.yaml`.
4. Deploy with `./scripts/push_images.sh && ./scripts/deploy.sh`. This builds, tags with the commit SHA, applies, and waits for the rollout.

Three images (`kb`, `ingestion`, `analyst`) build with the **repo root as context** (`docker build -f services/kb/Dockerfile .`), because they use `libs/kbcore`. Please keep that in the GitHub Actions docker job: read `scripts/images.txt` for the Dockerfile and context of each image.

## 5. For your CI (GitHub Actions)

- **Unit tests:** run `bash scripts/test_all.sh`. It runs each service's tests in its own process, since every service has its own `src` package.
- **Retrieval gate:** `pytest eval/retrieval -q`. It needs Postgres and Qdrant service containers, the KB loaded from `data/snapshots/cards.jsonl.gz` (`python -m src.cli migrate && python -m src.cli load-snapshot` in `jobs/ingestion`), and `pip install -e libs/kbcore`. On a CI runner the snapshot load takes about 5–10 minutes. Without a KB the gate test **skips**, visibly.
- **Lint:** `ruff check .`. The configuration is in `pyproject.toml`: line length 120, with `kbcore` and `src` as first-party.

## 6. Things you depend on that are NOT done yet

- **M10 scorer server.** I serve it, but it needs your fine-tuned GGUF model first (M10t). Until then, M9 can score through M5 `/llm` (the hosted fallback).
- **Jenkins.** I'll add each of your images to the pipeline as it appears in `scripts/images.txt`.
