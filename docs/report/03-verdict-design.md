# 3. Verdict design

*Draft section for the report (Hussain Ali). Tuning results are added after the evaluation run.*

## 3.1 Who decides

Language models only score six dimensions from 0 to 5, and every score must cite evidence ids from the knowledge base.
The verdict is computed by plain code (M11, `services/verdict/src/engine.py`): no model, no clock, no randomness.
The same scores and configuration always give the same verdict (ADR-003). The engine has 49 unit tests and 100% line
coverage, and CI fails below 95%.

The engine runs these steps in order:

1. Challenge penalties.
2. Gates.
3. Weighted score.
4. Confidence.
5. Thresholds.
6. Sensitivity.
7. What would make it GO.

## 3.2 Gates

The gates run in this order. The first failure decides the verdict, and later gates are shown as skipped.

| Gate | Passes when | If it fails |
|---|---|---|
| Evidence | at least 3 independent sources on at least 2 platforms | INSUFFICIENT EVIDENCE, with what is missing |
| Feasibility | estimated hours ≤ hours/week × weeks × team size | NO-GO, with the hour gap |
| Risk | no named legal, safety or platform blocker | NO-GO, naming the blocker |
| Duplicate | no existing product with the same core features, unless differentiation ≥ 3 | NO-GO, naming the product |

If the effort estimate is missing, the feasibility gate cannot be checked. The verdict is then INSUFFICIENT EVIDENCE
rather than an assumed pass.

## 3.3 Weights and thresholds

The weights depend on the student's goal and sum to 100 (`config/weights.yaml`, version w1).

| Goal | Demand | Competition | Differentiation | Feasibility | Risk | Learning |
|---|---|---|---|---|---|---|
| startup | 25 | 20 | 20 | 15 | 15 | 5 |
| portfolio | 15 | 15 | 15 | 25 | 10 | 20 |
| course project | 10 | 10 | 15 | 35 | 10 | 20 |

Weighted score = Σ weight × score / 5, which gives a value from 0 to 100. The thresholds are in
`config/thresholds.yaml` (version t1):

- **GO:** score ≥ T_go = 70, and none of the first five dimensions is below the floor of 1.5.
- **PIVOT:** score ≥ T_no = 50, or a GO-level score with a floor breach.
- **NO-GO:** score below 50.

Confidence = 0.7 × mean dimension confidence + 0.3 × min(1, sources / 5). A dimension that abstained counts as
confidence 0. Below 0.5 the engine abstains with INSUFFICIENT EVIDENCE instead of guessing.

**Sensitivity:** the verdict is recomputed 14 times. Each of the 6 weights is moved ±20%, with the difference shared
among the others in proportion. The least-confident score is moved ±1. If any run changes the verdict, it is
BORDERLINE; otherwise it is STABLE.

**Challenge:** each objection that the critic accepts lowers its dimension by 0.5 (at most 1.0 per dimension) and
its confidence by 0.1.

## 3.4 Rubrics

There is one versioned file per dimension (`rubrics/<dimension>@v<N>.yaml`). Each has anchors for every score from
0 to 5, the code-computed features the scorer receives, rules and a worked example per level. Every verdict records
the rubric, weights, thresholds and engine versions it used, and the cache key includes them. A rule change therefore
never serves an old answer.

`competition@v2` and `risk@v2` replaced v1 after label drafting showed a flaw. "No competitor found" and "no concern
found" had nothing to cite, so the evidence rule turned the best score into an abstention. v2 asks the scorer to
cite the items it checked (ADR-005).

## 3.5 Worked example

A portfolio student (10 h/week × 12 weeks × 2 people = 240 h). The evidence gate passes (5 sources, 2 platforms),
the effort estimate of 150 h fits, there are no blockers and no duplicate. All six scores have confidence 0.8.

| | Demand | Competition | Differentiation | Feasibility | Risk | Learning |
|---|---|---|---|---|---|---|
| score | 3.5 | 2.0 | 3.0 | 4.0 | 3.5 | 4.5 |
| weight | 15 | 15 | 15 | 25 | 10 | 20 |

- **Score:** (52.5 + 30 + 45 + 100 + 35 + 90) / 5 = **70.5**, which is at least 70 with no floor breach, so **GO**.
- **Confidence:** 0.7 × 0.8 + 0.3 × 1 = **0.86**.
- **Stability:** 4 of the 14 sensitivity runs flip the verdict to PIVOT, so it is **BORDERLINE**:
  - competition weight +20%: 69.42
  - feasibility weight −20%: 69.87
  - learning weight −20%: 69.53
  - demand (the least-confident score) −1: 67.5
- **Weakest dimension:** competition (2.0).
- **What would make it a stable GO:** the engine searches single-dimension increases in 0.5 steps and keeps only
  results that are GO and STABLE. Its proposals are:
  - feasibility 4.0 → 4.5 (73.0)
  - competition 2.0 → 3.0 (73.5)
  - demand 3.5 → 4.5 (73.5)
- **Applying the competition change** creates version 2 at **73.5**, GO and STABLE. Even with the feasibility weight
  −20% it stays at 73.1.

Every number above is checked by the unit tests in `services/verdict/tests/test_engine.py`.

## 3.6 Tuning

*To be completed.* The labelled set has 36 ideas with student profiles, plus 2 prompt-injection texts. Labelling
status:

- **Hussain:** reviewed an AI draft and accepted all 36 labels, as recorded in `eval/verdict/label_methods.json`.
- **Ahsan:** labels blind.

After the disagreements are settled, `jobs/evaluation/run_eval.py` runs every idea through the deployed system.
`tune.py` then searches T_go, T_no and the floor on the stored scores, counting a GO on a human NO-GO as three
errors. This section will show the before and after confusion matrices and the GO-on-NO-GO count separately. The
final values go into the ConfigMap.
