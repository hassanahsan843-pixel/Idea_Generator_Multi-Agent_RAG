# M6 Knowledge Base (RAG)

Owner: Ahsan Khalid (24I-3073)

The KB is the searchable memory of ideas and the **source of every piece of evidence**. Every evidence id has the form `card_<id>#c<n>`, and the id always points back to a card and its source URLs.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /search` | `{query, k, mode, filters:{sources, niche_tags, kinds, date_from, date_to, exclude_card_ids}, max_per_card}`. Returns ranked evidence items (Guide §2.2) |
| `GET /evidence/{id}`, `POST /evidence/batch` | Look up evidence by id, for the critic (M12) and the UI evidence links |
| `POST /evidence/stats` | Independent sources, platforms, products, complaints and missing ids behind a set of evidence ids. These are the inputs to the M11 **evidence gate** (at least 3 sources on at least 2 platforms) |
| `GET /cards/{id}` | Full card, with its sources and evidence ids |
| `GET /coverage` | Cards per source, kind, niche tag and month, plus the number of multi-platform cards |
| `GET /freshness` | Newest item per source, share of cards published in the last 30, 90 and 365 days, and the last ingestion run |
| `/health`, `/ready`, `/metrics` | Probes and Prometheus metrics |

## Retrieval

1. **Dense:** `BAAI/bge-small-en-v1.5`, with the query instruction prefix.
2. **Sparse:** BM25 (`Qdrant/bm25`), with an IDF modifier in Qdrant.
3. **Fusion:** Reciprocal Rank Fusion inside Qdrant, with the filters applied in each prefetch.
4. **Rerank:** the top 30 results are reranked with the cross-encoder `ms-marco-MiniLM-L-6-v2`.
5. **Diversity:** at most `max_per_card` chunks per card.

**Cache:** results are cached in Redis. The key includes the request and the **index version** (card count plus the last ingestion time), so a new ingestion invalidates old entries. Responses carry `cache_hit`.

## Retrieval quality

Measured on 24 queries, 22 of them scored, at card level (`eval/retrieval`):

| Mode | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | p50 latency |
|---|---|---|---|---|---|
| dense | 0.461 | 0.700 | 0.750 | 0.639 | 56 ms |
| sparse (BM25) | 0.465 | 0.614 | 0.820 | 0.591 | 55 ms |
| hybrid (RRF) | 0.482 | 0.746 | 0.793 | 0.687 | 58 ms |
| **hybrid + rerank** (default) | **0.530** | **0.795** | **0.868** | **0.739** | 847 ms |

- **Gate:** `eval/retrieval/test_retrieval.py` fails CI if hybrid+rerank drops more than 0.02 below `baseline.json`.
- **Labels are drafts:** relevance labels were drafted from pooled candidates (`pool.md`) and must be checked by both members (`checked_by` in `queries.yaml`).
- **Coverage gaps:** two queries, carbon tracking and smart home, have no relevant cards. They are kept as known coverage gaps.

## Docker

Build from the repo root: `docker build -f services/kb/Dockerfile -t kb:$TAG .`
