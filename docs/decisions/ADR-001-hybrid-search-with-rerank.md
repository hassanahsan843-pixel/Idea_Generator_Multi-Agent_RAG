# ADR-001: Hybrid search with reranking for the knowledge base

- **Status:** Accepted (2026-12-01)
- **Context:**
  - Scorers and the critic need evidence that matches the idea, not just the topic.
  - Our cards mix very short product taglines (YC, Show HN titles) with long complaint comments.
  - Dense search misses exact product and tool names. BM25 misses paraphrases such as "getting paid" vs "invoicing".
- **Options:**
  1. Dense only (bge-small).
  2. Keyword only (BM25).
  3. Hybrid with RRF fusion.
  4. Hybrid with RRF, then a cross-encoder rerank of the top 30.
- **Decision:** Option 4, as the default mode of `POST /search`. Options 1–3 stay selectable through `mode`.
- **Why:** measured on our 22 scored queries (`eval/results/retrieval.md`):
  - Recall@10: 0.700 (dense), 0.614 (BM25), 0.746 (hybrid), **0.795 (hybrid + rerank)**.
  - MRR@10: 0.750, 0.820, 0.793, **0.868**.
  - nDCG@10: 0.639, 0.591, 0.687, **0.739**.
- **Re-measured on label set q2** (after adding topic-specific complaints): hybrid + rerank is still best on Recall@10 (0.616 vs dense 0.604), MRR@10 (0.829 vs 0.689) and nDCG@10 (0.620 vs 0.576), but dense is ahead on Recall@5 (0.367 vs 0.337) and the Recall@10 margin is now small.
- **Cost:**
  - p50 latency rises from about 58 ms to about 850 ms per query on CPU.
  - About 90 MB more model in the KB image.
  - Results are cached in Redis, and a validation run issues only a handful of searches, so this is acceptable.
  - If latency becomes a problem, the cheaper option is to shrink the rerank pool from 30 to 15.
- **Known bias:** labels were drawn from a pool built by all four modes, so no single mode is favoured. The labels are still a draft until both members have checked them.
- **AI use:**
  - Code and the first draft of the labels were produced with Claude Code.
  - The numbers come from our own run of `eval/retrieval/run_eval.py`.
