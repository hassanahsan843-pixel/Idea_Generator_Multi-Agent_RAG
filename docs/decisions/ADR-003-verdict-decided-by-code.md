# ADR-003: The verdict is decided by plain code, not by a language model

- **Status:** Accepted (2026-12-02)
- **Context:**
  - A GO / PIVOT / NO-GO call must be explainable and repeatable: the same scores must always give the same verdict.
  - Model outputs vary between calls and can be pushed around by text in fetched pages (prompt injection).
  - The verdict card must show why: gates, weights, the weakest dimension, sensitivity and what would make it GO.
- **Options:**
  1. Ask a model for the verdict directly.
  2. A model scores, then a model combines the scores into a verdict.
  3. Models only score dimensions with cited evidence; a deterministic engine (M11) applies gates, weights,
     thresholds, confidence and sensitivity.
- **Decision:** Option 3. `services/verdict/src/engine.py` has no model calls, no clock and no randomness.
  Weights and thresholds live in `config/` and reach the pod as a ConfigMap.
- **Why:**
  - 49 unit tests, 100% line coverage of `engine.py` (CI fails below 95%).
  - The worked example is reproduced exactly: 70.5 → GO, BORDERLINE (feasibility weight -20% gives 69.9 → PIVOT);
    with competition at 3.0 the score is 73.5 → GO, STABLE.
  - Thresholds can be tuned on stored scores without new model calls (`jobs/evaluation/tune.py`).
  - Text in a fetched page can change at most a dimension score, never the decision rule.
- **Cost:**
  - Every rule is code we must write and test (gates, 14 sensitivity runs, what-would-make-GO search).
  - Bad scores still produce a bad verdict: the engine is only as good as the scorers' evidence.
- **AI use:** engine, tests and this record drafted with Claude Code. Not yet reviewed by us.
