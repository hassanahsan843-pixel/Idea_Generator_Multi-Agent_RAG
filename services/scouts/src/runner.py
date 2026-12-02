"""Runs one source with failure isolation: an error keeps what was fetched so far and is reported."""

import json
import sys
from datetime import UTC, datetime

from prometheus_client import Counter

from .models import ScoutResult
from .sources import SOURCES
from .toolclient import BudgetExceeded, SourceError, ToolClient

ITEMS = Counter("scouts_items_total", "Items fetched", ["source"])
NEW_ITEMS = Counter("scouts_new_items_total", "New items stored", ["source"])
FAILURES = Counter("scouts_source_failures_total", "Source runs that ended with an error", ["source", "reason"])

BATCH = 200


def log(**f) -> None:
    sys.stdout.write(json.dumps({"ts": datetime.now(UTC).isoformat(), "agent": "scout", **f}) + "\n")
    sys.stdout.flush()


async def run_source(source_key: str, tools: ToolClient, sink, limit: int, query: str | None = None) -> ScoutResult:
    if source_key not in SOURCES:
        raise ValueError(f"unknown source {source_key!r}; choose from {sorted(SOURCES)}")
    src = SOURCES[source_key](tools)
    result = ScoutResult(source=src.name, fetched=0, inserted=0)
    buf = []

    def flush():
        if buf:
            result.inserted += sink.write(buf)
            buf.clear()

    try:
        async for item in src.items(limit=limit, query=query):
            buf.append(item)
            result.fetched += 1
            if len(buf) >= BATCH:
                flush()
    except BudgetExceeded as e:
        result.errors.append(f"budget_exceeded: {e.body.get('kind')}")
        FAILURES.labels(src.name, "budget").inc()
    except SourceError as e:
        result.errors.append(str(e))
        FAILURES.labels(src.name, "source_error").inc()
    except Exception as e:  # noqa: BLE001 - a broken parser must not kill the other sources
        result.errors.append(f"{type(e).__name__}: {e}")
        FAILURES.labels(src.name, "unexpected").inc()
    flush()
    if result.fetched == 0 and not result.errors:
        result.errors.append("empty: source returned no items")
        FAILURES.labels(src.name, "empty").inc()
    ITEMS.labels(src.name).inc(result.fetched)
    NEW_ITEMS.labels(src.name).inc(result.inserted)
    log(event="scout_run", **result.model_dump(exclude={"ingest"}))
    return result
