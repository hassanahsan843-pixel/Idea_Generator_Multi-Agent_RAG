# M2 Profile, Session and Cache

Owner: Hussain Ali (24I-3029)

Postgres (users, profiles, ideas, idea_versions, verdicts, dimension_scores, runs, approvals, conversations, traces_index) and a Redis cache.
Layers: `routes/` -> `services/` -> `repositories/`. Migrations: `alembic upgrade head` (run by the init container).

- Called only by the gateway (M1), orchestrator (M3) and agentops (M13); not exposed by the Ingress.
- Passwords: bcrypt. The gateway issues the JWT.
- `profile.version` goes up only when the profile content changes. The cache key is
  `sha256(idea_text, profile_version, rubric_version, weights_version, thresholds_version, engine_version)`,
  so a changed profile or rule can never be answered from an old verdict. `GET /cache/verdict/{key}` returns `cache_hit: true`.
- `GET /ideas/{id}?user_id=` returns 404 for other users' ideas.

Run the tests: `cd services/profile && python -m pytest -q` (SQLite and fakeredis; no services needed).
