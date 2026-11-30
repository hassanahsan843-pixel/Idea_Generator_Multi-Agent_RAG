# M12 Critic & Guardrails

Owner: Ahsan Khalid (24I-3073)

The critic stops unsupported claims and manipulation. It never decides a verdict: it only tells M3, M8, M9 and M11 which claims and objections are evidence-backed.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /check` | `{claims:[{claim_id, text, evidence_ids, dimension}], use_llm}` → per-claim verdict: `supported`, `unsupported`, `no_evidence`, `unknown_evidence` (invented id) or `injection` |
| `POST /challenge` | U8. Sent with a claim only, the critic re-checks it and returns **defend** or **remove**. Sent with a Skeptic `objection`, it returns **objection_accepted** only if the objection is evidence-backed. M11 then lowers that dimension by 0.5 (at most 1.0) and its confidence by 0.1 |
| `POST /rail/input` | Input rail for user text (idea, profile, answer, chat): length limits, injection patterns, and PII redaction (email, phone, card number, CNIC), so the system keeps no private data |
| `POST /rail/fetched` | Second line of defence for fetched text: flags injection markers and wraps the text in a **random-boundary DATA block**, so web text can't "close" the block and continue as instructions |
| `POST /approval/check` | U4. States what a step costs, using the run's remaining budget from M5, and whether the user must approve. `deep_search` always asks |
| `/health`, `/ready`, `/metrics` | Metrics include `critic_claims_total{verdict}`, `critic_injections_total{where}`, `critic_blocked_inputs_total` and `critic_approvals_required_total` |

## How a claim is checked

1. **No evidence ids:** rejected (`no_evidence`).
2. **Any cited id missing from the KB:** rejected (`unknown_evidence`). This catches invented citations 100% of the time.
3. **Instructions aimed at a model in the claim text:** rejected (`injection`). The patterns are identical to M5's sanitiser; a test enforces this.
4. **Local relevance gate:** at least one cited item must be on-topic, meaning cross-encoder logit ≥ -6 **or** bge cosine ≥ 0.62.
5. **Optional LLM entailment judge** (`use_llm`, through M5 `/llm`): if it says "not supported", the claim is rejected.

### Calibration

The gate was calibrated on our own KB, using the 22 labelled retrieval queries: 112 relevant pairs and 220 off-topic pairs.

| Rule | Keeps relevant | Rejects off-topic |
|---|---|---|
| cross-encoder ≥ 0 (first try) | 0.47 | 1.00 |
| cosine ≥ 0.62 only | ~0.9 | ~0.95 |
| **cross ≥ -6 OR cosine ≥ 0.62** (chosen) | **0.92** | **0.95** |

- **Why the first rule failed:** a cross-encoder alone is too strict for short product taglines ("Your company's AI lawyer"). The first rule, calibrated on paraphrases, rejected true abstract claims during the live test.
- **What the gate cannot judge:** whether on-topic evidence really *entails* a nuanced claim. That is the job of the LLM judge (`use_llm=true`), which M9 and the challenge flow should enable when an LLM key is configured.

## Docker

Build with `docker build -t critic:$TAG services/critic`. The cross-encoder and bge-small models are baked into the image.
