# M1 API Gateway

Owner: Hussain Ali (24I-3029)

The only entrance (Ingress `/api` -> gateway). JWT login (bcrypt in M2), Redis rate limits per IP, per user, per login and
per run, strict Pydantic validation, M12 input rail on all user text (refused if M12 is down), owner checks on runs and ideas,
SSE proxy for live progress. The user id always comes from the token.

Endpoints: `/auth/register`, `/auth/login`, `/profile`, `/discover`, `/validate`, `/runs/{id}` (+ `/events`, `/answer`,
`/approve`, `/trace`), `/ideas` (+ `/versions`, `/verdict`, `/challenge`, `/whatif`), `/compare`, `/health`, `/ready`, `/metrics`.

Needs `JWT_SECRET` (16+ characters) in the `app-secrets` Secret.
