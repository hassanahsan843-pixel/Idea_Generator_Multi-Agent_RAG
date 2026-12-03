# M1 Web UI

Owner: Hussain Ali (24I-3029)

React + Vite + TypeScript served by unprivileged nginx. The browser talks only to the gateway.

- API address is set at **run time**: `API_BASE_URL` env -> `/config.js` (default `/api`, routed by the Ingress).
- Screens: sign in, profile, validate, discover, live agent panel (agent, tool, spend), question and approval dialogs,
  verdict card (verdict, gates, six scores with evidence, weights, confidence, stability, what flips it), challenge,
  what-if (new version), history and two-idea comparison, INSUFFICIENT EVIDENCE explanation.
- `npm ci && npm test -- --run` component tests; `npm run dev` proxies `/api` to a gateway on localhost:8000.
