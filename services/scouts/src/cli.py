"""Scheduled scouting (Kubernetes CronJob) and local bulk collection.

    python -m src.cli --source hn --limit 1000
    python -m src.cli --source all --limit 800 --sink jsonl --out ../../data/raw/items.jsonl
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

from .runner import run_source
from .sources import SOURCES
from .store import DbSink, JsonlSink, kb_db_url
from .toolclient import ToolClient

KEYLESS = ["hn", "github", "yc"]


async def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--source", required=True, help=f"one of {sorted(SOURCES)} or 'all' (keyless sources)")
    p.add_argument("--limit", type=int, default=500)
    p.add_argument("--query")
    p.add_argument("--sink", choices=["db", "jsonl"], default="db")
    p.add_argument("--out", default="data/raw/items.jsonl")
    p.add_argument("--tools-url", default=os.getenv("TOOLS_URL", "http://localhost:8000"))
    a = p.parse_args(argv)

    sink = DbSink(kb_db_url()) if a.sink == "db" else JsonlSink(Path(a.out))
    tools = ToolClient(a.tools_url, agent="scout_cron")
    sources = KEYLESS if a.source == "all" else [a.source]
    failed = 0
    for s in sources:
        r = await run_source(s, tools, sink, a.limit, a.query)
        print(f"{s}: fetched={r.fetched} new={r.inserted} errors={r.errors}", file=sys.stderr)
        failed += bool(r.errors) and r.fetched == 0
    return 1 if failed == len(sources) else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
