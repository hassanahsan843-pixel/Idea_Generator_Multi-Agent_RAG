# M9 Validation agents

Owner: Hussain Ali (24I-3029)

`POST /validate {idea, profile, run_id, dimensions?, facts?}` returns six `DimensionScore`s plus the gate inputs M11 needs.
It never decides a verdict.

1. **Facts** (hosted model via M5 `/llm`): est. hours, skills needed, risk flags/blockers, suspected duplicate, search queries.
2. **Four scorers in parallel** (`asyncio.gather`, each with its own timeout): demand -> demand_pain; competition -> competition + differentiation;
   feasibility -> feasibility + learning; risk -> risk. Each runs its own KB queries and computes its **features in code** (`src/features.py`).
3. **Scoring backend**: M10 `/score` first (retry once on invalid JSON) -> hosted model -> abstain. Every fallback is traced and counted.
4. **Evidence rule**: ids the model invents are dropped; no real id left means the scorer abstains (confidence 0).
5. **Gate inputs**: sources/platforms from `KB /evidence/stats`; hours from the facts; a risk blocker only if the risk score <= 1;
   a duplicate only if the named product is really in the KB.

Fetched text is wrapped as data by M12 `/rail/fetched` (a local fence if M12 is down). `dimensions` re-runs only the scorers that own them.
Tests use recorded responses: `cd services/validators && python -m pytest -q`.
