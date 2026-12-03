# M8 Idea Generator agents

Owner: Hussain Ali (24I-3029)

`POST /discover {profile, niche_wish?, n_ideas, max_rounds<=3}` runs the debate of Desc Fig. 2 and returns surviving ideas plus the dropped log.

Per round: **Ideator** (builds ideas from the analyst's gaps) -> **Gap Analyst** (KB complaints -> missing features) -> **Skeptic**
(objections with KB evidence) -> **M12 critic** (`/check`: keeps only evidence-backed objections). Survivors then go to M9/M11 via M3.

Rules enforced in code, not by the models: every idea cites gap evidence ids from the analyst list; est. hours fit the student's available
hours; a title that only renames a KB product is dropped; an idea is dropped by the Skeptic only if the critic *accepts* a `fatal` objection
(with real evidence ids). Non-fatal accepted objections travel with the idea and become challenge penalties in M11. If the critic is
unreachable, nothing is accepted. At most 3 rounds (`config/budgets.yaml`). Prompts: `prompts/*@v1.md`, versions are returned in the response.
