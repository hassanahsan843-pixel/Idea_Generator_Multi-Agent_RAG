# Evaluation harness (M13)

Runs the labelled ideas through the real system and reports agreement, a confusion matrix and behaviour checks
(tools used, evidence cited, budget kept, injection resisted). Owner: Hussain Ali.

| Step | Command (from this folder) |
|---|---|
| 1. Each member labels alone | `python label.py --who hussain` / `--who ahsan` |
| 1b. Or review the AI draft | `python label.py --who hussain --draft` (recorded in `label_methods.json`) |
| 2. Settle disagreements together | `python label.py --resolve` |
| 3. Run against the cluster | `python run_eval.py --api http://localhost:8081/api` |
| 4. Tune thresholds | `python tune.py` |
| 5. Store the baseline | `python run_eval.py --save-baseline` |

In the cluster: `bash scripts/check_verdict_eval.sh` runs step 3 as a Job; the nightly Jenkins build calls it.

- Data: `eval/verdict/ideas.yaml` (36 ideas + 2 injection texts). The ideas were drafted with an AI tool; the
  verdict labels are given by the two members. `labels_ai_draft.json` is an AI draft; a member who used it is
  recorded in `label_methods.json` and the report must say so. At least one member labels blind.
- The run fails on a behaviour-check failure, a run that does not finish, or a result worse than `baseline.json`.
- `tune.py` searches thresholds and the floor, not the weights. A GO on a human NO-GO counts as extra errors.
- **Not run against the cluster yet.** There are no labels, results or baseline so far.
