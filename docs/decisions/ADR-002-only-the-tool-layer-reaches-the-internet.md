# ADR-002: Only the tool layer reaches the internet, including LLM calls

- **Status:** Accepted (2026-12-01)
- **Context:**
  - The spec requires a NetworkPolicy so that only M5 reaches the internet.
  - Our agents (M8, M9, M12) also need a hosted LLM, which lives on the internet.
  - Fetched pages may contain prompt injections.
  - Budgets (tokens, pages, cost) must be enforced "in the orchestrator and tool layer".
- **Options:**
  1. Allow egress from every agent pod to the LLM provider's IP ranges.
  2. Run a separate LLM gateway pod with its own egress rule.
  3. Route every outbound call (scout fetches **and** LLM calls) through M5: `/fetch` and `/llm`.
- **Decision:** Option 3.
- **Why:**
  - **One egress point:** one allow-list (`services/tools/config/domains.yaml`), one place for API keys, and one per-run budget counter covering pages, tokens and cost. The 402 `budget_exceeded` response gives the orchestrator a single "stop and ask the user" signal.
  - **NetworkPolicy stays simple:** default-deny egress, with only `app=tools` allowed out.
  - **Verified** on kind + Calico with `scripts/netpol_test.sh`: scouts, kb and critic time out, and tools gets HTTP 200.
  - **Caching:** temperature-0 LLM calls are cached in Redis, which saves free-tier quota and makes test reruns cheap.
- **Cost:**
  - M5 is a single point of failure, with one replica because its rate-limit buckets are in-process.
  - About 5–20 ms of extra latency per call.
  - If needed, the fix is to move the buckets into Redis and run two replicas.
- **Also decided:**
  - Embedding and reranker models are **baked into images at build time** (`FASTEMBED_CACHE_PATH=/models`, `HF_HUB_OFFLINE=1`), because pods cannot download them at runtime.
  - Qdrant is called over **REST with httpx** instead of `qdrant-client`. `qdrant-client` pulls in gRPC, whose DLL was blocked by Windows Application Control on our development laptop, and REST also keeps images smaller.
- **AI use:**
  - Drafted with Claude Code.
  - The NetworkPolicy result is from our own test run.
