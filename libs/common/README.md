# libs/common

Shared contracts for every module. Owner: Hussain Ali.

- `common.schemas`: IdeaCard, Profile, EvidenceItem, DimensionScore, Verdict, TraceRecord, plus the M11 request models (Guide section 2).
- `common.config`: loads `config/weights.yaml` and `config/thresholds.yaml` (a ConfigMap on Kubernetes).
- `common.trace`: `Tracer`, writes a trace record to stdout and to M13 for every step.
- `common.llm`: `LLMClient`, the only way agents reach a hosted model (through M5 `/llm`, with budget errors).
- `common.health`: `/health` and `/ready` router.

`python -m common.export_schemas schemas` regenerates the JSON Schema files in `schemas/`.
Install with `pip install -e libs/common`. Images that need it build with the repo root as context.
