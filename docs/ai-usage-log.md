# AI-usage log

Fill this in as you go (Guide §11.2).

| Date | Member | Tool | What you asked for | What you changed | Why |
|---|---|---|---|---|---|
| 2026-11-30 | Ahsan Khalid | Claude Code | Read project PDFs, write implementation plan, scaffold repo | Reviewed plan and work split | Starting point for both members |
| 2026-11-30 | Ahsan Khalid | Claude Code | Platform base: kind + Calico script, infra manifests, NetworkPolicies | Checked that policies render; verified on cluster | Calico needed because kindnet ignores NetworkPolicy |
| 2026-11-30 | Ahsan Khalid | Claude Code | M5 tool layer (allow-list, robots, rate limits, cache, sanitiser, budgets, /llm proxy) | Added GitHub 403-quota retry after a live smoke test failed | Unauthenticated GitHub search limit is 10/min |
| 2026-11-30 | Ahsan Khalid | Claude Code | M4 scouts for HN, GitHub, YC (+Reddit, Product Hunt) | Fixed duplicate complaints across phrases; inserted-row count via RETURNING | Bugs found by tests and live run |
| 2026-11-30 | Ahsan Khalid | Claude Code | M6i ingestion pipeline, 2,603 cards | Added HTML-entity cleanup after sampling cards; vectors-before-rows after an OOM kill lost one batch | Data quality and crash safety |
| 2026-12-01 | Ahsan Khalid | Claude Code | M6 hybrid search + retrieval eval (24 queries) | Relevance labels are AI drafts: we must check them by hand | Guide asks for hand-written labels |
| 2026-12-01 | Ahsan Khalid | Claude Code | M7 niches, trends, gaps | Clustered products only, per-source trends, need-phrase filter, after three runs gave noisy gaps | First versions split by writing style and produced junk gaps |
| 2026-12-01 | Ahsan Khalid | Claude Code | M12 critic | Re-calibrated support gate (cross >= -6 OR cosine >= 0.62) after it rejected true abstract claims live | Threshold from paraphrases was too strict |
| 2026-12-02 | Hussain Ali | Claude Code | Review plan; libs/common schemas; M11 verdict engine with tests; six rubrics | Checked the 70.5 / 69.9 / 73.5 worked example by hand; chose lowest score as the weakest dimension; wrote the edge cases (69.99/70/70.01) myself | Engine must be deterministic and match Desc 5.4 |
| 2026-12-02 | Hussain Ali | Claude Code | M2 profile service: tables, Alembic migration, layered routes/services/repositories, Redis cache with versioned keys | Added profile_version bump only when content changes; same 401 for unknown email and wrong password; owner checks return 404 | Cache must not survive a profile or rule change; do not leak which accounts exist |
| 2026-12-02 | Hussain Ali | Claude Code | M9 validators: facts extraction, features in code, four parallel scorers, M10 client with hosted fallback, behaviour tests | Duplicate product must exist in the KB; a risk blocker counts only if the risk score is <= 1; abstain on invented evidence ids; features lists in rubrics changed to match what code computes | Guide section 12: no invented competitors, no score without evidence |
| 2026-12-02 | Hussain Ali | Claude Code | M8 ideation debate (Ideator, Gap Analyst, Skeptic, critic filter), versioned prompts registry | Rules enforced in code (gap evidence ids, hours, renamed copy, max 3 rounds); critic unreachable = nothing accepted; objections with invented ids discarded | Models must not decide what survives; defeated ideas are logged with the objection |
| 2026-12-02 | Hussain Ali | Claude Code | M13 agentops: trace store, summaries, budgets (common.budget), registry, drift report, dashboard metrics | Path-traversal check on run ids, clipped huge outputs, drift thresholds chosen by me (TV distance 0.2) | Run ids become file names; the volume must not fill |
