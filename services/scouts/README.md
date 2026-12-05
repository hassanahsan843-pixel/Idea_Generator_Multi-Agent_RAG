# M4 Scout agents

Owner: Ahsan Khalid (24I-3073)

Scouts bring in new public items from at least 3 sources. Every request goes through **M5** (`TOOLS_URL`); scouts have no internet egress of their own.

| Source key | Platform | Products | Complaints | Keys |
|---|---|---|---|---|
| `hn` | Hacker News (official Algolia API) | Show HN / Launch HN with at least 5 points | Passages where a complaint meets a topic (`--source hn-complaints`) | none |
| `github` | GitHub REST API | Repositories found by topic | Issues labelled `feature request` | optional `GITHUB_TOKEN` (3× faster) |
| `yc` | YC directory (open yc-oss export) | Companies, newest batch first | — | none |
| `reddit` | Reddit official API | Top posts in startup subreddits | "I wish there was…" search | `REDDIT_CLIENT_ID/SECRET` |
| `producthunt` | Product Hunt API v2 | Top posts | — | `PRODUCTHUNT_TOKEN` |

Raw items go into `kb.raw_items`, unique on `(source, external_id)`. Re-running a source never creates duplicates. Ingestion (M6i) turns raw items into idea cards. Authors and user names are never stored.

## Running

- **Scheduled:** Kubernetes CronJobs (`k8s/apps/scouts.yaml`), for example `python -m src.cli --source hn --limit 300`.
- **On demand:** `POST /scout {source, query, limit, run_id}`. The orchestrator calls it for a deep search after the user approves the cost (U4). The run's page budget is enforced by M5, and new items are passed to ingestion.
- **Local bulk collection:**

  ```bash
  python -m src.cli --source all --limit 800 --sink jsonl --out ../../data/raw/items.jsonl --tools-url http://localhost:8100
  ```

## Failure handling

Each source runs on its own. An error keeps what was already fetched and is reported in `errors`, and `scouts_source_failures_total{reason}` is incremented. The reason can be `budget`, `source_error`, `unexpected` or `empty`.
