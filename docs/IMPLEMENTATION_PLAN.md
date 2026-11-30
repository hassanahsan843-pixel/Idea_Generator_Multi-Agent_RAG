# Implementation Plan — Idea Generator with Go / No-Go

CS4032 Software Construction and Development — Semester Project

| Member | Roll no. | Short name used below |
|---|---|---|
| Ahsan Khalid | 24I-3073 | **AK** |
| Hussain Ali | 24I-3029 | **HA** |

Repository: https://github.com/hassanahsan843-pixel/Idea_Generator_Multi-Agent_RAG

> Source documents: `Project.pdf` (what to build) and `Project_Guide.pdf` (how). Section numbers below like "Desc §5.3" or "Guide §9.3" point back to them.

---

## 0. The project in one page

We build a web product that helps a student pick a project idea.

- **Discover** — student gives a profile → system proposes ranked ideas (including new ones built from gaps found in the data), each with a verdict.
- **Validate** — student brings an idea → system returns **GO / PIVOT / NO-GO / INSUFFICIENT EVIDENCE** with evidence, gates, six scores, confidence, stability (STABLE / BORDERLINE) and "what would make this GO".

**Golden rule (Desc §5):** LLMs only produce *evidence-backed scores*. A plain, deterministic, unit-tested program (M11 Verdict Engine) decides the verdict. No LLM ever outputs or adjusts the verdict.

### Hard numbers we must hit (graders will check these)

| Requirement | Minimum | Where |
|---|---|---|
| Idea cards in KB | **≥ 1,500** from **≥ 3 sources** | M6i |
| Hand-written retrieval queries | **≥ 20** with relevance labels | M6 |
| Fine-tuning examples | **≥ 300**, **≥ 60 hand-checked** | M10t |
| Model size | 1B–3B, LoRA/QLoRA | M10 |
| Distinct Docker images | **≥ 6** (we will have ~13) | M14 |
| Debate rounds (Discover) | **≤ 3** | M8 |
| Parallel scorers | **4** (Demand, Competition+Differentiation, Feasibility, Risk) → 6 dimensions | M9 |
| Design decision records | **≥ 3** | docs/decisions |
| Report | ≤ 10 pages + screenshots | docs/report |
| Behaviour tests | invalid JSON, tool timeout, empty source, poisoned page | M13 |

---

## 1. Technology choices (decide once, don't revisit)

| Concern | Choice | Why |
|---|---|---|
| Backend language | **Python 3.12 + FastAPI + Pydantic v2** for every service | One stack, Pydantic gives the JSON schemas the guide asks for (Guide §2) |
| Frontend | **React + Vite + TypeScript**, served by nginx; **Vitest + Testing Library** for component tests | Component tests required for M1 |
| Agent orchestration | **LangGraph** state graphs (or a hand-written state machine) inside M3 | "Testable state machines" with retries, timeouts, interrupts for approval |
| Live progress | **Redis pub/sub → gateway SSE** (`GET /runs/{id}/events`) | Simplest live stream |
| App DB | **Postgres 16** + **Alembic** migrations; **SQLAlchemy 2** repositories | Migrations + layered backend (routes → services → repositories) |
| Cache | **Redis 7** | Verdict + retrieval cache with TTL |
| Vector store | **Qdrant** (dense + sparse/BM25 vectors → hybrid) | Hybrid search built-in, runs as one StatefulSet |
| Embeddings | `BAAI/bge-small-en-v1.5` via **fastembed** (ONNX, CPU) | Small, fast, no GPU |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` (fastembed / sentence-transformers) | "Hybrid search with reranking" |
| Clustering (M7) | **BERTopic** or HDBSCAN on card embeddings + LLM-named clusters | Named niches + monthly series |
| Hosted LLM | Provider-agnostic client (`LLM_PROVIDER` env). Free options: **Groq** (Llama 3.x) or **Google Gemini** free tier; Claude/OpenAI if you have credits | Used for agents, label drafting, and as the M10 fallback |
| Fine-tuned model | **Qwen2.5-1.5B-Instruct** (or Llama-3.2-1B/3B) + **QLoRA via Unsloth** on Colab/Kaggle → merged → **GGUF Q4_K_M** → served by **llama-cpp-python** in a FastAPI container | Runs on CPU in K8s |
| Local Kubernetes | **kind** (already installed) with **default CNI disabled + Calico** | Default kind CNI does NOT enforce NetworkPolicy (Guide §9.3) |
| Registry | Local registry `localhost:5001` wired into kind (optionally also GHCR) | Jenkins on laptop can push to it |
| CI | **GitHub Actions** on every PR | Guide §8.1 |
| CD | **Jenkins** in Docker (Docker socket + kubectl), **SCM polling every 2 min** | Webhook can't reach a laptop (Guide §8.2) |
| Monitoring | **Prometheus + Grafana** (kube-prometheus-stack via Helm) reading each service's `/metrics` | Dashboard for M13 |
| Lint/type | **ruff + mypy** (Python), **eslint + tsc** (UI) | Required check |
| Image scan | **Trivy** | Required check |
| Manifest validation | **kubeconform** | Required check |

Your laptop: 32 GB RAM, 12 threads, RTX A2000 — enough for kind + all services if Docker Desktop gets **≥ 12 GB RAM / 6 CPUs** (Docker Desktop → Settings → Resources).

---

## 2. Repository layout (target)

```
README.md                      how to run everything (compose + kind), step by step
.env.example                   every env var name, NO values
docker-compose.yml             local dev only
Jenkinsfile
.github/
  workflows/pr-checks.yml
  pull_request_template.md
  ISSUE_TEMPLATE/task.md
  CODEOWNERS
libs/common/                   shared Pydantic schemas (IdeaCard, Profile, Evidence,
                               DimensionScore, Verdict, TraceRecord), trace client,
                               health/ready helpers, LLM client — pip-installable
services/
  gateway/   (M1 API)          auth, rate limit, validation, SSE proxy, /metrics
  ui/        (M1 web)          React app, runtime API URL (window.__ENV__ from config.js)
  profile/   (M2)              routes/ services/ repositories/ + alembic/
  orchestrator/ (M3)           discover_graph.py, validate_graph.py, budget.py
  scouts/    (M4)              hn.py, github.py, reddit.py, producthunt.py  (CLI: --source)
  tools/     (M5)              /fetch: allow-list, robots, rate limit, cache, sanitiser
  kb/        (M6)              /search hybrid + rerank, filters, coverage/freshness
  analyst/   (M7)              clustering, niche_stats, gaps
  ideation/  (M8)              ideator, gap_analyst, skeptic
  validators/ (M9)             4 scorers + feature computation
  scorer/    (M10)             llama.cpp model server, /score, schema check, fallback
  verdict/   (M11)             pure-Python engine, /verdict, /whatif
  critic/    (M12)             /check claims, injection filter, input rail
  agentops/  (M13)             /trace, /runs/{id}/trace, replay CLI, drift, metrics
jobs/
  ingestion/  (M6i)            dedupe, chunk, embed, index, ingestion_runs
  finetune/   (M10t)           build_dataset.py, label_draft.py, train.ipynb, eval.py, README
  evaluation/                  eval harness (K8s Job + Jenkins nightly)
rubrics/                       demand_pain@v1.yaml … learning@v1.yaml (versioned)
prompts/                       ideator@v1.md, skeptic@v1.md, … (versioned)
config/                        weights.yaml, thresholds.yaml, budgets.yaml
eval/
  retrieval/queries.yaml       ≥20 hand-written queries + relevant card ids, test_retrieval.py
  labelled_ideas.jsonl         human-labelled verdict set (tuning only, never training)
  results/*.json
data/snapshots/                compressed card snapshot (so demo doesn't need the internet)
k8s/                           namespace, deployments, services, statefulsets, cronjobs,
                               jobs, configmaps, secrets.example, hpa, ingress,
                               networkpolicies, kustomization.yaml
scripts/                       push_images.sh, smoke_test.sh, check_eval.sh, kind-up.sh
docs/
  IMPLEMENTATION_PLAN.md (this file)
  decisions/ADR-001…           ≥3 design decision records
  ai-usage-log.md
  contribution.md
  report/                      final PDF + screenshots/
```

---

## 3. Who owns what

Both members must be able to **explain the whole system** (Desc §1.3), so every PR is reviewed by the other person — that review is how you learn the other half.

| Module | Owner | Reviewer |
|---|---|---|
| M14 Platform — repo setup, Docker base pattern, kind + Calico, all `k8s/` manifests, NetworkPolicy, Jenkins, rollout/rollback | **AK** | HA |
| M14 GitHub Actions `pr-checks.yml` | **HA** | AK |
| M5 Tool Layer | **AK** | HA |
| M4 Scout agents (HN, GitHub, Reddit, +Product Hunt) | **AK** | HA |
| M6i Ingestion jobs | **AK** | HA |
| M6 Knowledge Base (RAG) + retrieval eval (20 queries) | **AK** | HA |
| M7 Niche & Trend Analyst | **AK** | HA |
| M12 Critic & Guardrails | **AK** | HA |
| M10 Scoring model **server** container + fallback | **AK** | HA |
| `libs/common` schemas | **HA** | AK |
| M1 Web UI + API Gateway | **HA** | AK |
| M2 Profile, Session & Cache | **HA** | AK |
| M3 Orchestrator | **HA** | AK |
| M8 Idea Generator agents | **HA** | AK |
| M9 Validation agents (4 scorers) + rubrics | **HA** | AK |
| M11 Verdict Engine | **HA** | AK |
| M13 AgenticOps (tracing, budgets, registry, eval harness, drift, dashboard) | **HA** | AK |
| M10t Fine-tuning pipeline (dataset, training, comparison) | **HA** builds dataset & trains; **AK** serves | both |
| **Shared:** hand-check 60 fine-tune labels | 30 each | — |
| **Shared:** labelled verdict set (Guide §10) | both label **independently**, then resolve | — |
| **Shared:** report, ADRs, AI-usage log, contribution table | split by module ownership | — |

Rough load: AK = data + platform side (8 units), HA = reasoning + product side (8 units).

---

## 4. Timeline (6 weeks; shift dates to your real deadline)

Rule from Guide §12: **get a thin version of everything running end-to-end on Kubernetes early**, then deepen. Week 2 ends with a "walking skeleton" on kind.

### Week 0 — Setup (Days 1–3) — *both*

| Task | Owner |
|---|---|
| Push initial scaffold (folders, README stub, `.gitignore`, `.env.example`, `.dockerignore`), `main` branch | AK |
| Add HA as collaborator; protect `main` (see §8) | AK (manual, §8) |
| Create GitHub issues for every task in this plan (one issue per task), labels `M1`…`M14`, a Project board | AK + HA |
| `libs/common` Pydantic schemas exactly matching Guide §2 (IdeaCard, Profile, Evidence, DimensionScore, Verdict, TraceRecord) + JSON Schema export into `schemas/` | HA |
| Get API keys (Reddit, Product Hunt, GitHub PAT, LLM provider) into your local `.env` | both (manual, §8) |
| Install Docker Desktop settings, kind cluster with Calico, local registry (`scripts/kind-up.sh`) | AK |

### Week 1 — Data in, rules done

| AK | HA |
|---|---|
| **M5** Tool Layer: `/fetch` with domain allow-list, per-domain token-bucket rate limit, robots.txt check (`urllib.robotparser`), Redis/disk response cache, clear User-Agent, back-off on 429/5xx, **sanitiser** (strip HTML, script, and lines that look like instructions to models e.g. "ignore previous instructions", "system:", hidden text; wrap as `<<DATA>>`). Unit tests incl. poisoned page | **M11** Verdict Engine (pure Python, no LLM): gates → weighted score → confidence → thresholds → sensitivity (6 weights × ±20% + least-confident score ±1 = 14 runs) → what-would-make-GO search. Rules loaded from `config/*.yaml` (later a ConfigMap). **Unit tests for every gate, every threshold edge (69.99/70/70.01, 49.99/50), floor breach, confidence 0.49/0.5, the worked example in Desc §5.4 (70.5 → GO BORDERLINE; Competition 3.0 → 73.5 STABLE)** |
| **M4** Scouts: HN (Algolia HN Search API: Show HN / Ask HN / "I wish there was" / "Launch HN"), GitHub (REST search: repos by topic, issues with "feature request"), Reddit (official OAuth API: r/SideProject, r/startups, r/SaaS, r/Entrepreneur "I wish…"), Product Hunt (GraphQL, optional 4th). Each calls **only M5**. CLI `--source X --since DATE`. Per-source failure handling | **M2** Profile service: users/profiles/ideas/idea_versions/verdicts/dimension_scores/approvals/conversations/traces_index tables + **Alembic** migrations, layered routes/services/repositories, bcrypt hashing, JWT. Redis cache helper with key = `hash(idea_text, profile_version, rubric_version, weights_version)`; return `cache_hit: true` in responses |
| **M6i** Ingestion: raw → IdeaCard (LLM or rules extract problem/customer/niche), dedupe by normalised URL + near-duplicate title/embedding (cos > 0.95), chunk (keep `card_id` in every chunk, ids `card_x#c0`), embed, upsert to Qdrant (idempotent ids = hash), write `ingestion_runs`. **Run until ≥ 1,500 cards**, save `data/snapshots/cards.jsonl.gz` | **rubrics/** six YAML files with 0–5 anchors + ≥1 example per level (Guide §10 format); **config/** weights (Desc §5.3 presets), thresholds (T_go 70, T_no 50, floor 1.5), budgets |

### Week 2 — Walking skeleton end-to-end on kind

| AK | HA |
|---|---|
| **M6** KB `/search`: dense + sparse (BM25) hybrid in Qdrant → RRF fusion → cross-encoder rerank top-k; filters date/source/niche; returns Evidence items with ids; `/coverage` and `/freshness` | **M3** Orchestrator v1: Validate graph (Intake → Evidence → 4 scorers in parallel → Features → Verdict → Card) with stubs where modules aren't ready. Every step emits a TraceRecord + publishes an event to Redis channel `run:{id}` |
| Dockerfiles for all AK services (multi-stage, non-root, pinned, `.dockerignore`) | **M1** Gateway: `/auth/*`, `/profile`, `/discover`, `/validate`, `/runs/{id}`, `/runs/{id}/events` (SSE), rate limit (slowapi), input validation, `/metrics`. UI skeleton: login, profile form, validate form, live event log |
| `k8s/` base: namespace `idea-validator`, Deployments+Services for every module, StatefulSets for Postgres/Qdrant/Redis with PVCs, ConfigMaps, Secret template, probes, Ingress | Dockerfiles for all HA services; `docker-compose.yml` for local dev |
| **Milestone:** `kubectl get pods -n idea-validator` all Running; a validate request flows UI → gateway → orchestrator → verdict and shows a (stubbed) card | same milestone |

### Week 3 — Real agents + CI

| AK | HA |
|---|---|
| **M7** Analyst: cluster card embeddings → niches named by LLM; `niche_stats` monthly launches/mentions; trend slope (linear regression on last 6–12 months) → rising / flat / saturated; gaps = high complaint mentions with few launched products → `/niches`, `/gaps` | **M9** Validation agents: 4 scorers (Demand&Pain; Competition&Differentiation → 2 dimensions; Feasibility-for-student; Risk) + Learning/Portfolio scored from profile skills vs idea stack. Each: own rubric, own tools (KB search queries), output schema, **computed features in code** (n_sources, n_platforms, complaint_count, trend_growth, competitor_count, est_hours vs available hours…). **No evidence ids → abstain** (confidence 0) |
| **M12** Critic: `/check` — for each claim, fetch cited evidence from KB, check the id exists and the quote supports the claim (embedding similarity + LLM entailment, conservative); input rail on user text (length, prompt-injection patterns); approval gate when estimated cost > budget | **M8** Ideation: Ideator (cites gap evidence), Gap Analyst (complaints + missing features), Skeptic (objections with evidence); debate loop max **3 rounds**; ideas defeated by an evidence-backed objection (accepted by M12) are dropped; survivors → Validate. Renamed-copy check against KB |
| **M14** Jenkins in Docker (Docker socket, kubectl, kubeconfig credential); Jenkinsfile: checkout → build & tag by `GIT_COMMIT[0:7]` → push → `kubectl set image` → `rollout status` → smoke test; nightly cron eval stage | **M14** GitHub Actions `pr-checks.yml`: ruff+mypy, pytest (verdict + all services), Vitest UI tests, **retrieval quality gate** (`eval/retrieval`), docker build matrix for every service, Trivy (fail on CRITICAL), kubeconform |
| **20+ retrieval queries** handwritten in `eval/retrieval/queries.yaml` with relevant card ids; measure Recall@5, MRR, nDCG@10 for vector-only vs hybrid vs hybrid+rerank → baseline JSON (also feeds an ADR) | Make all CI jobs **required status checks** on `main` |

### Week 4 — Fine-tuning + AgenticOps + full UI

| AK | HA |
|---|---|
| **M10** scorer server: llama-cpp-python loading GGUF from a volume (downloaded by an init container / K8s Job from HF Hub or a GitHub Release — **never commit weights**), `/score`, `/health`, `/ready`; validate JSON against schema → retry once → fallback to hosted model + log `fallback` trace + metric. Measure CPU/RAM with `kubectl top` → set requests/limits | **M10t** dataset: `build_dataset.py` samples ≥300 (idea, evidence, dimension) from KB covering all 6 dimensions & all score levels; `label_draft.py` drafts labels with hosted LLM + rubric; **split by idea 80/20**; exclude labelled verdict-set ideas. Train QLoRA on Colab/Kaggle (`train.ipynb`, record rank/lr/epochs/batch/val-loss in `jobs/finetune/README.md`), merge, GGUF export, upload |
| **Hand-check 30 labels** | **Hand-check 30 labels** (mark `checked_by` in the jsonl) |
| NetworkPolicy: default-deny egress; allow DNS; allow intra-namespace; allow internet **only** for `app=tools` (M5). Test with `kubectl exec` curl from scouts pod (fails) vs tools pod (works) | **M13**: trace writer (JSONL on a volume + `traces_index` row), `/runs/{id}/trace`, **replay CLI** (re-run a stored run using recorded tool/LLM outputs), budgets (tokens, pages, steps, cost) enforced in M3 and M5 → over budget = pause + `/approve` |
| HPA on gateway, Ingress, CronJobs for scouts + ingestion + freshness, Job for eval, rolling update `maxUnavailable: 0` | **M1 UI complete**: profile edit, Discover ranked list, live agent panel (agent, tool calls, spend), approval dialog, verdict card (verdict, 4 gates, 6 scores w/ evidence links, weights, confidence, stability, what flips it), "What would make this GO?" → apply → version 2, Challenge button per claim, history + compare-two-ideas table, INSUFFICIENT EVIDENCE explanation |

### Week 5 — Evaluation, tuning, hardening

| AK | HA |
|---|---|
| Model comparison table: base vs fine-tuned vs hosted on the hand-checked test split — MAE, % within 1 point, valid-JSON rate, real-evidence-id rate, latency, cost per score; find **one case where fine-tuning did not help** and explain | **Eval harness** (K8s Job + Jenkins nightly): runs labelled ideas through system → agreement + confusion matrix; behaviour checks (tools used, evidence cited, budget kept, injection resisted); compares to stored baseline → fail if worse |
| Drift report after each ingestion: freshness, niche coverage, verdict-distribution shift | **Behaviour tests** with recorded model responses: invalid JSON from a scorer, tool timeout, empty source, poisoned page |
| Grafana dashboard: cost per verdict, latency per agent, cache hit rate, fallbacks, approvals, blocked injections | **Verdict tuning** (Guide §10): both label ~30–40 ideas independently (clear GO, clear NO-GO, borderline, thin evidence), resolve disagreements, run system, before-matrix → tune T_go/T_no/floor/weights → after-matrix; report "GO on human NO-GO" separately; final values in ConfigMap |
| Demo a bad release + `kubectl rollout undo`; intentionally failing Jenkins run | Re-run-only-what-changed in M3 (what-if reuses cached unaffected scores) |

### Week 6 — Report, screenshots, polish

- README: someone else can start the system with ~5 commands (both test it on a clean clone).
- Report (≤10 pages): AK writes KB, fine-tuning serving, platform, NetworkPolicy, requests/limits measurement; HA writes verdict design, tuning matrices, worked example, agents, AgenticOps; both write summary/limits.
- ≥3 ADRs (suggested: hybrid search + rerank; LangGraph vs hand-rolled state machine; Qwen 1.5B GGUF on CPU vs bigger model; kind+Calico; Redis SSE).
- AI-usage log (fill it **as you go**, not at the end), contribution table signed — must match git history.
- Screenshot list in §9.

---

## 5. Module specs — what "done" means

### M1 Web UI + API Gateway (HA)
- Only entrance (Ingress → gateway; UI → gateway only; browser **never** calls model/scouts directly).
- API base URL injected at **runtime** (`/config.js` generated from env at nginx container start) — no `localhost` baked into images.
- Login (JWT), rate limits (per user + per IP), Pydantic validation on all inputs.
- Public endpoints exactly as Guide §3; `/health`, `/ready`, `/metrics`.
- Component tests (Vitest): verdict card renders gates/scores/stability, INSUFFICIENT EVIDENCE shows "missing" list, approval dialog blocks until clicked.

### M2 Profile, Session & Cache (HA)
- Tables per Guide Fig.1. Alembic migrations run by an init container / K8s Job.
- Layered: `routes/` → `services/` → `repositories/` (like Assignment 1).
- Cache key includes `profile_version` and `rubric_version` (Guide §12 common mistake). Response field `cache_hit`.
- Profile edits bump `profile_version` → later recommendations change (U1).

### M3 Orchestrator (HA)
- Two graphs: Discover (Desc Fig.2) and Validate (Desc Fig.3).
- Parallel scorers (`asyncio.gather`), per-call timeout, retries with back-off (max 2), budget checks before each expensive step → state `WAITING_APPROVAL` → resumes on `/runs/{id}/approve`.
- Clarifying questions (U5): ask **only** if the missing field changes a gate/score (e.g., hours unknown and feasibility gate depends on it).
- Every decision → TraceRecord (`kind: decision`).
- Unit tests of graph transitions with mocked agents.

### M4 Scouts (AK)
- ≥3 sources. CronJob (e.g. every 6 h) + on-demand (`/scout` called by orchestrator for "deep search" — which needs approval, U4).
- All HTTP via M5 `/fetch`. Per-source rate limit config; a failed source doesn't fail the whole run.

### M5 Tool Layer (AK)
- `/fetch {url, purpose, run_id}` → allow-list check → robots.txt → rate limit → cache → fetch → sanitise → return `{text, url, fetched_at, sanitised: n_removed}`.
- Counts pages against the run budget. Only pod with internet egress.

### M6 / M6i Knowledge Base (AK)
- Cards in Postgres (`cards`, `card_sources`, `niches`, `niche_stats`, `ingestion_runs`) + chunks in Qdrant.
- Idempotent ingestion (deterministic ids) → re-running adds 0 duplicates (show this).
- Retrieval eval in CI: fails if below baseline.

### M7 Niche & Trend (AK)
- Named niches, monthly time series, rising/flat/saturated label, gap list consumed by M8 & M9.

### M8 Ideation (HA)
- Every generated idea has `gap_evidence_ids`. Max 3 rounds. Dropped ideas are logged with the defeating objection.

### M9 Validators (HA)
- Output = DimensionScore (Guide §2.2) incl. `features`, `rubric_version`, `model`. Scores are made by **M10** given rubric + evidence; features are computed in code and passed into the prompt.

### M10 Scoring Model (AK serve / HA train)
- `POST /score {rubric, idea, evidence}` → DimensionScore JSON. Schema-validated, retry once, fallback hosted, logged.

### M11 Verdict Engine (HA) — exact algorithm
1. **Gates** (in order): Evidence (≥3 independent sources on ≥2 platforms, else INSUFFICIENT_EVIDENCE with missing list) → Feasibility (est. hours ≤ hours_per_week × weeks × team_size, else NO-GO with hours gap) → Risk (no legal/safety blocker, else NO-GO naming it) → Duplicate (no same-user clone unless Differentiation ≥ 3, else NO-GO naming product).
2. **Score** = Σ(weight × score) / 5 (weights sum to 100 → 0–100).
3. **Confidence** = 0.7 × mean(dim confidence) + 0.3 × min(1, sources/5). < 0.5 → INSUFFICIENT_EVIDENCE.
4. **Thresholds:** score ≥ T_go and no first-five dim < floor → GO; score ≥ T_no (or floor breach) → PIVOT + weakest dimension; else NO-GO.
5. **Challenge adjustments:** each critic-accepted objection −0.5 score (max −1.0 per dim) and −0.1 confidence.
6. **Sensitivity:** each weight ±20% (difference spread proportionally over others) + least-confident score ±1 → if any flips → BORDERLINE + what flips it.
7. **What-would-make-GO:** search the smallest single-dimension increase (steps of 0.5) / weight-independent change that makes it GO and stays GO under sensitivity.
- Config from ConfigMap; records `versions.engine/rubrics/profile_weights`. Same input → same output (test it).

### M12 Critic & Guardrails (AK)
- `/check` claims → supported/unsupported per claim. Challenge (U8) = Skeptic objection → `/check` → defend or remove → M11 recompute.
- Fetched text is data: delimited, never concatenated into system prompts; injection detector counts blocks (metric).

### M13 AgenticOps (HA)
- Trace, replay, budgets, prompt/rubric registry (files in git; each verdict stores versions), eval harness, drift, dashboard.

### M14 Platform (AK + HA)
- See §6 and §7.

---

## 6. CI/CD

**GitHub Actions** (`.github/workflows/pr-checks.yml`, on `pull_request`) — HA:
`lint` (ruff, mypy, eslint, tsc) · `unit` (pytest all services, verdict engine coverage) · `ui` (vitest) · `retrieval-gate` (uses `data/snapshots` + small Qdrant service container) · `docker` (matrix build every service, tag `${{ github.sha }}`, Trivy CRITICAL → fail) · `manifests` (kubeconform on `k8s/`).

**Jenkins** (`Jenkinsfile`) — AK:
Poll SCM every 2 min on `main` → Build all images tagged by short SHA → Push to `localhost:5001` → `kubectl set image` per deployment → `kubectl rollout status` → `scripts/smoke_test.sh` (health of all + one validate run) → (nightly `TimerTrigger`) eval Job + `check_eval.sh` vs baseline. Failure → nothing promoted; `post { failure }` + optional auto `rollout undo`.

---

## 7. Kubernetes design (AK)

- Namespace `idea-validator`; Ingress (nginx ingress controller on kind).
- Deployments + Services: gateway (HPA 1–4 on CPU), ui, orchestrator, tools, kb, analyst, ideation, validators, scorer, verdict (2 replicas), critic, agentops, profile.
- StatefulSets/PVC: postgres, qdrant, redis.
- CronJobs: scout-hn, scout-github, scout-reddit, ingestion, freshness/drift. Jobs: eval, model-import, db-migrate.
- ConfigMaps: weights, thresholds, floors, rubric versions, budgets. Secrets: API keys, DB password (created from `.env` with `kubectl create secret … --from-env-file`, never committed; commit `secrets.example.yaml` only).
- Every pod: liveness `/health`, readiness `/ready`, requests/limits from `kubectl top` measurements (record numbers for the report), non-root, pinned image tag.
- RollingUpdate `maxUnavailable: 0`; demo `kubectl rollout undo`.
- NetworkPolicies: `default-deny-egress`, `allow-dns`, `allow-intra-namespace`, `allow-internet-tools-only` (podSelector `app: tools`), `ui → gateway only`.

---

## 8. Things you must do MANUALLY (and where)

| # | What | Where / how | Who |
|---|---|---|---|
| 1 | Add Hussain as collaborator | github.com/hassanahsan843-pixel/Idea_Generator_Multi-Agent_RAG → **Settings → Collaborators → Add people** → his GitHub username. He accepts the email invite | AK |
| 2 | Protect `main` | Repo **Settings → Branches → Add branch ruleset** (or classic "Branch protection rule") for `main`: require PR, **1 approval**, require status checks (select the CI jobs after they've run once), block force-push, include administrators. *(Claude can do this via `gh api` once CI exists — just ask)* | AK |
| 3 | Start Docker Desktop and give it resources | Docker Desktop → **Settings → Resources**: ≥ 12 GB RAM, ≥ 6 CPUs. (Docker isn't running right now.) | both |
| 4 | LLM API key | Groq: console.groq.com → API Keys. Or Gemini: aistudio.google.com → Get API key. Put in local `.env` as `LLM_API_KEY` | both |
| 5 | Reddit API | reddit.com/prefs/apps → "create another app" → type **script** → copy client id + secret → `.env` | AK |
| 6 | Product Hunt API (optional 4th source) | api.producthunt.com/v2/oauth/applications → create app → Developer Token → `.env` | AK |
| 7 | GitHub token for the GitHub scout (higher rate limit) | github.com → Settings → Developer settings → **Fine-grained tokens** → public repo read-only → `.env` | AK |
| 8 | Hugging Face account (for model weights) | huggingface.co → Settings → Access Tokens (write) — upload GGUF to a private/public model repo | HA |
| 9 | Fine-tuning run on GPU | Colab (colab.research.google.com, Runtime → T4 GPU) or Kaggle Notebooks (Settings → Accelerator → GPU T4×2). Run `jobs/finetune/train.ipynb` | HA |
| 10 | Jenkins first login | After `docker run` of Jenkins: open http://localhost:8080, paste initial admin password (`docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword`), install suggested plugins + "Pipeline", "Git", "Docker Pipeline". **Manage Jenkins → Credentials** → add kubeconfig as "Secret file" (`kubeconfig-kind`). New Item → Pipeline → "Pipeline script from SCM" → repo URL, branch `main`, **Poll SCM `H/2 * * * *`**, and a Build periodically `H 2 * * *` for nightly | AK |
| 11 | Hand-labelling (60 fine-tune labels, ~30–40 verdict labels, 20 retrieval queries) | Files in `eval/` and `jobs/finetune/data/` — this is human work, AI can't do it for you honestly | both |
| 12 | Deliberate merge conflict | Both edit the same lines (e.g. `config/thresholds.yaml`) on two branches, merge one, resolve the other in the PR UI → **screenshot** | both |
| 13 | Screenshots, report PDF, signatures, GCR submission | Google Classroom | both |
| 14 | Each member must commit from their **own** GitHub account | `git config user.name/user.email` on each laptop | both |

**Never commit** `.env`, kubeconfig, API keys, model weights. `.gitignore` will cover them; Trivy/gitleaks can be added to CI.

---

## 9. Git workflow (both)

- One GitHub **issue** per task → branch `feat/m11-duplicate-gate` → PR that says `Closes #12` → other member reviews → squash merge.
- Conventional commits: `feat(verdict): add duplicate gate`, `fix(kb): dedupe by url`, `test(scouts): add source failure case`.
- Small PRs (< ~400 lines). Never push to `main`.
- AI usage: every time AI writes something substantial, add a row to `docs/ai-usage-log.md` (date, tool, what asked, what you changed, why).

---

## 10. Submission checklist

**Repo:** code, Dockerfiles, workflows, Jenkinsfile, `k8s/`, fine-tuning data + scripts, rubrics, eval sets, README.

**Screenshots** (with one-line captions):
- [ ] protected main + a PR with required checks
- [ ] the merge-conflict PR
- [ ] green and failing GitHub Actions run
- [ ] green and failing Jenkins run
- [ ] all pods running
- [ ] a rollout and a rollback
- [ ] NetworkPolicy test (scout pod blocked, tools pod allowed)
- [ ] UI: profile, Discover results, verdict card, challenge, what-if version 2, INSUFFICIENT EVIDENCE
- [ ] a trace, the dashboard, a drift report
- [ ] retrieval result table, fine-tuning comparison table

**Docs:** report PDF (≤10 pages), AI-usage log, ≥3 ADRs, signed contribution table matching git history.

---

## 11. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Laptop can't run everything at once | Small replicas, GGUF Q4 model, Prometheus retention short, stop compose while kind runs |
| LLM free-tier rate limits | Cache aggressively (Redis), record responses for tests/replay, budget caps |
| Source APIs down/slow | Snapshot `data/snapshots/cards.jsonl.gz`; ingestion can load from snapshot |
| Kubernetes left to the end | Walking skeleton on kind by end of Week 2 (hard milestone) |
| Fine-tuned model worse than base | That's fine — report it honestly; the "one case where it did not help" is required anyway |
| Uneven git history | Each member commits own modules from own account weekly |
