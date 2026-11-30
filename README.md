# Idea Generator with Go / No-Go

CS4032 Software Construction and Development, semester project.

This is a multi-agent system that helps a student choose a project idea:

- **Discover:** the student enters a profile and gets ranked ideas built from gaps found in public data.
- **Validate:** the student brings an idea and gets **GO / PIVOT / NO-GO / INSUFFICIENT EVIDENCE**. Every verdict comes with evidence, gates, six scores, confidence and stability.

Language models only produce scores backed by evidence. The verdict is decided by a deterministic, unit-tested engine (M11).

| Member | Roll no. |
|---|---|
| Ahsan Khalid | 24I-3073 |
| Hussain Ali | 24I-3029 |

The full plan, the module ownership and the timeline are in [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md).

## Repository layout

| Path | Contents |
|---|---|
| `services/` | One deployable module per folder (M1–M13), each with its own Dockerfile |
| `libs/common/` | Shared Pydantic schemas, the trace client and the LLM client |
| `jobs/` | Ingestion (M6i), fine-tuning (M10t) and the evaluation harness |
| `rubrics/`, `prompts/` | Versioned scoring rubrics and agent prompts |
| `config/` | Weights, thresholds and budgets (mounted as ConfigMaps on Kubernetes) |
| `eval/` | Retrieval queries, the labelled verdict set and results |
| `k8s/` | Kubernetes manifests for the `idea-validator` namespace |
| `.github/workflows/` | Pull request checks (GitHub Actions) |
| `Jenkinsfile` | Delivery pipeline and nightly evaluation |
| `docs/` | Plan, decision records, AI-usage log, contribution table, report |

## Quick start

> These steps will work once the services exist. This section is filled in as modules land.

```bash
cp .env.example .env          # fill in your own keys; never commit .env
docker compose up --build     # local development
```

Kubernetes (kind + Calico):

```bash
./scripts/kind-up.sh          # cluster + local registry + Calico
kubectl apply -k k8s/
kubectl get pods -n idea-validator
```

## Contributing

- `main` is protected. Every change goes through a pull request with green checks and one review from the other member.
- Open one issue per task and link it to its PR. Use conventional commits, for example `feat(verdict): add duplicate gate`.
- Never commit keys, passwords, kubeconfig or model weights.
- Log substantial AI help in [docs/ai-usage-log.md](docs/ai-usage-log.md).
