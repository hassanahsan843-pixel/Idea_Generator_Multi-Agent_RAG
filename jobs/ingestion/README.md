# M6i Ingestion jobs

Owner: Ahsan Khalid (24I-3073)

Ingestion turns raw scout items (`kb.raw_items`) into **idea cards**. Each card is cleaned, chunked, embedded and indexed:

- **Postgres** (`kb` database) stores `cards`, `card_sources`, `chunks` and `ingestion_runs`.
- **Qdrant** stores `chunks` (dense `bge-small` vectors plus sparse BM25, used for hybrid search) and `cards` (one vector per card, used for clustering and dedupe).

The table definitions live in `libs/kbcore/kbcore/db.py`. Migrations are in `migrations/`.

## Current data

These counts are from the committed snapshot `data/snapshots/cards.jsonl.gz`:

| | Count |
|---|---|
| Cards | **2,744** (minimum required: 1,500) |
| Hacker News | 1,226 |
| YC | 899 |
| GitHub | 619 |
| Products | 2,059 |
| Complaints | 685 |

**Complaint quality:** Hacker News complaints are collected per topic (`services/scouts/src/sources/passage.py`) and only the passage that asks or complains is stored. A complaint without topic must have one sentence that both asks and concerns software, or it is dropped. `python -m src.cli prune --keep-from ../../eval/retrieval/queries.yaml` applies the rule to existing cards. On 12 sample ideas, the share of the top 5 complaints that pass the critic's relevance gate rose from 78% to 98%. This is a proxy measured with our own models, not a human judgement, and some off-topic or weak complaints remain.

## Repeatable without duplicates

- Raw items are unique on `(source, external_id)` and are marked `processed` once handled.
- A card id is `card_` + sha1(source:external_id), and inserts use `ON CONFLICT DO NOTHING`.
- A Qdrant point id is uuid5 of the chunk id, so upserting again overwrites the point.
- Verified on real data: running ingestion a second time adds 0 cards.

## Dedupe rules

| Case | Result |
|---|---|
| Same URL as an existing card | skipped |
| Same product name and card vector cosine ≥ 0.85 | **merged**: one card with another `card_sources` row, which gives multi-platform evidence |
| Same source and cosine ≥ 0.97 | **dropped** as a near-duplicate |

## Commands

```bash
python -m src.cli migrate
python -m src.cli run [--source hackernews] [--limit N]
python -m src.cli stats
python -m src.cli prune --keep-from ../../eval/retrieval/queries.yaml
python -m src.cli snapshot --out data/snapshots/cards.jsonl.gz
python -m src.cli load-snapshot --path data/snapshots/cards.jsonl.gz   # fresh cluster, no internet
python -m src.cli reset --yes        # dev only: delete cards and vectors, keep raw items
```

The HTTP API (`src/api.py`) exposes `POST /ingest/run`, which the scouts call after an on-demand deep search, and `GET /ingest/runs`.

## Docker

Build from the **repo root**, because the image needs `libs/kbcore` and the snapshot:

```bash
docker build -f jobs/ingestion/Dockerfile -t ingestion:$TAG .
```

The embedding models are downloaded at build time into `/models`, because pods have no internet egress at runtime.
