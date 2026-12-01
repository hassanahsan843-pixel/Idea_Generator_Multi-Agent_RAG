"""Raw item sinks. `db` inserts into kb.raw_items (created by the M6i migration); `jsonl` writes a file."""

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.dialects import postgresql, sqlite

from .models import RawItem

metadata = MetaData()

# Mirror of the table created by jobs/ingestion migrations (single source of truth is the migration).
raw_items = Table(
    "raw_items", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("source", String(32), nullable=False),
    Column("external_id", String(128), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("url", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("text", Text, nullable=False, default=""),
    Column("published_at", DateTime(timezone=True)),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("metadata", JSON, nullable=False, default=dict),
    Column("processed", Boolean, nullable=False, default=False),
    UniqueConstraint("source", "external_id", name="uq_raw_source_external"),
)


class DbSink:
    def __init__(self, url: str):
        self.engine = create_engine(url, pool_pre_ping=True)

    def write(self, items: list[RawItem]) -> int:
        """Insert, skipping items already stored. Returns the number of new rows."""
        if not items:
            return 0
        now = datetime.now(UTC)
        rows = [{**it.model_dump(), "fetched_at": now, "processed": False} for it in items]
        ins = (postgresql.insert if self.engine.dialect.name == "postgresql" else sqlite.insert)(raw_items)
        stmt = ins.values(rows).on_conflict_do_nothing(index_elements=["source", "external_id"])
        with self.engine.begin() as conn:
            # count RETURNING rows: rowcount is -1 for batched multi-row inserts on Postgres
            return len(conn.execute(stmt.returning(raw_items.c.id)).all())

    def ping(self) -> bool:
        with self.engine.connect() as c:
            c.exec_driver_sql("SELECT 1")
        return True


class JsonlSink:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, items: list[RawItem]) -> int:
        with self.path.open("a", encoding="utf-8") as f:
            for it in items:
                f.write(json.dumps(it.model_dump(mode="json")) + "\n")
        return len(items)

    def ping(self) -> bool:
        return True


def kb_db_url() -> str:
    import os

    if os.getenv("KB_DATABASE_URL"):
        return os.environ["KB_DATABASE_URL"]
    return "postgresql+psycopg://{u}:{p}@{h}:{port}/{db}".format(
        u=os.getenv("POSTGRES_USER", "ideas"), p=os.getenv("POSTGRES_PASSWORD", ""),
        h=os.getenv("POSTGRES_HOST", "localhost"), port=os.getenv("POSTGRES_PORT", "5432"),
        db=os.getenv("KB_DB", "kb"),
    )
