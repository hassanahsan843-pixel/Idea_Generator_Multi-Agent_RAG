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

Measured on 24 queries, 22 of them scored, at card level (`eval/retrieval`), label set **q2** (165 relevant cards):

| Mode | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | p50 latency |
|---|---|---|---|---|---|
| dense | 0.367 | 0.604 | 0.689 | 0.576 | 56 ms |
| sparse (BM25) | 0.293 | 0.491 | 0.764 | 0.501 | 54 ms |
| hybrid (RRF) | 0.338 | 0.576 | 0.760 | 0.570 | 56 ms |
| **hybrid + rerank** (default) | 0.337 | **0.616** | **0.829** | **0.620** | 723 ms |

- **Not comparable with q1** (hybrid + rerank Recall@10 0.795): the snapshot gained topic-specific complaints and the labels went from 108 to 165, so queries with many relevant cards cannot fit them all into 10 results.
- **Gate:** `eval/retrieval/test_retrieval.py` fails CI if hybrid+rerank drops more than 0.02 below `baseline.json`.
- **Labels are drafts:** both sets were drafted with an AI tool from pooled candidates and must be checked by both members (`checked_by` in `queries.yaml`). Unlabelled relevant cards may still exist.
- **Coverage gaps:** carbon tracking and smart home have no labelled cards.

## Docker

Build from the repo root: `docker build -f services/kb/Dockerfile -t kb:$TAG .`
