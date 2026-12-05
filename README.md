# Idea Generator with Go / No-Go

CS4032 Software Construction and Development, semester project.

This is a multi-agent system that helps a student choose a project idea:

- **Discover:** the student enters a profile and gets ranked ideas built from gaps found in public data.
- **Validate:** the student brings an idea and gets **GO / PIVOT / NO-GO / INSUFFICIENT EVIDENCE**. Every verdict comes with evidence, gates, six scores, confidence and stability.

Language models only produce scores backed by evidence. The verdict is decided by a deterministic, unit-tested engine (M11).

| Member | Roll no. | Modules |
|---|---|---|
| Ahsan Khalid | 24I-3073 | M4, M5, M6, M6i, M7, M12, M10 (serving), M14 (Kubernetes, Jenkins, NetworkPolicy) |
| Hussain Ali | 24I-3029 | M1, M2, M3, M8, M9, M10t, M11, M13, M14 (GitHub Actions) |

Plan: [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md). Contracts between the two halves: [docs/HANDOFF_FOR_HUSSAIN.md](docs/HANDOFF_FOR_HUSSAIN.md).

## Status

| Module | State |
|---|---|
| M4 Scouts | done: HN, GitHub, YC (Reddit and Product Hunt are ready once keys are added) |
| M5 Tool layer | done: the only internet exit, plus the `/llm` proxy with budgets |
| M6 Knowledge base | done: hybrid search with reranking; Recall@10 0.795 on 22 queries |
| M6i Ingestion | done: 2,603 cards from 3 sources, snapshot committed |
| M7 Analyst | done: 40 niches, trends and 7 evidence-backed gaps |
| M12 Critic | done |
| Kubernetes and NetworkPolicy | done: verified on kind + Calico |
| M11 Verdict engine | done: 49 tests, 100% line coverage |
| M1 UI + gateway, M2, M3, M8, M9, M13 | code and unit tests done; not yet run together on the cluster |
| GitHub Actions | done: lint, types, unit tests, UI tests, retrieval gate, image builds with Trivy, manifests |
| M10t Fine-tuning | pipeline built; labels being drafted; not trained yet |
| Evaluation harness | built; waiting for both members' labels and a cluster run |
| M10 serving, Grafana, Jenkins runs | in progress |

## Run on Kubernetes (kind)

These steps need Docker Desktop (at least 12 GB RAM), kind and kubectl. Run them from Git Bash.

```bash
cp .env.example .env              # set POSTGRES_PASSWORD and JWT_SECRET; API keys optional
./scripts/kind-up.sh              # kind + Calico + local registry + ingress + metrics-server
./scripts/create_secrets.sh       # Secret from .env (never committed)
./scripts/push_images.sh          # build every image, tag = commit SHA, push to localhost:5001
./scripts/deploy.sh               # apply manifests pinned to that tag, wait for rollouts
TAG=$(git rev-parse --short=7 HEAD)
sed "s#ingestion:dev#ingestion:$TAG#" k8s/jobs/kb-load-snapshot.yaml | kubectl apply -f -   # load the 2,603 cards
kubectl -n idea-validator get pods
./scripts/netpol_test.sh          # only the tool layer reaches the internet
```

Rollback: `kubectl -n idea-validator rollout undo deploy/<name>`.

## Local development

```bash
docker compose up -d              # Postgres, Redis, Qdrant
uv venv --python 3.12 .venv && uv pip install -e libs/kbcore -r requirements-dev.txt
bash scripts/test_all.sh          # every service's unit tests
```

## Repository layout

| Path | Contents |
|---|---|
| `services/` | One deployable module per folder, each with its own Dockerfile |
| `jobs/` | Ingestion, fine-tuning and evaluation |
| `libs/kbcore` | Shared KB tables, Qdrant REST client and embeddings |
| `config/` | Weights, thresholds and budgets (become ConfigMaps) |
| `eval/` | Retrieval queries, results and baseline |
| `k8s/` | Manifests (root `kustomization.yaml`) |
| `scripts/` | Cluster, image and deploy scripts |
| `docs/` | Plan, decision records, AI-usage log, contribution table |

## Contributing

- `main` is protected. Every change goes through a PR with green checks and one review from the other member.
- Use conventional commits.
- Never commit keys, kubeconfig or model weights.
