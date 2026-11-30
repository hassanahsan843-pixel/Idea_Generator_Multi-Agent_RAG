"""Knowledge-base tables (database `kb`). Migrations: jobs/ingestion/migrations."""

import os

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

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
    Column("processed", Boolean, nullable=False, default=False, index=True),
    UniqueConstraint("source", "external_id", name="uq_raw_source_external"),
)

niches = Table(
    "niches", metadata,
    Column("id", String(32), primary_key=True),
    Column("name", Text, nullable=False),
    Column("keywords", JSON, nullable=False, default=list),
    Column("size", Integer, nullable=False, default=0),
    Column("trend_slope", Float, nullable=False, default=0.0),
    Column("trend", String(16), nullable=False, default="flat"),  # rising | flat | saturated
    Column("n_products", Integer, nullable=False, default=0),
    Column("n_complaints", Integer, nullable=False, default=0),
    Column("updated_at", DateTime(timezone=True)),
)

cards = Table(
    "cards", metadata,
    Column("id", String(32), primary_key=True),  # card_<10 hex>
    Column("name", Text, nullable=False),
    Column("summary", Text, nullable=False, default=""),
    Column("problem", Text, nullable=False, default=""),
    Column("customer", Text, nullable=False, default="unknown"),
    Column("niche_tags", JSON, nullable=False, default=list),
    Column("niche_id", String(32), ForeignKey("niches.id", ondelete="SET NULL"), nullable=True, index=True),
    Column("kind", String(16), nullable=False, default="product"),  # product | complaint | discussion
    Column("stage", String(32), nullable=False, default="unknown"),
    Column("funding_usd", BigInteger, nullable=True),
    Column("source", String(32), nullable=False, index=True),  # first source seen
    Column("url", Text, nullable=False, unique=True),
    Column("norm_name", String(128), nullable=False, index=True),
    Column("published_at", DateTime(timezone=True), index=True),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("text", Text, nullable=False, default=""),
    Column("metadata", JSON, nullable=False, default=dict),
)

card_sources = Table(
    "card_sources", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("card_id", String(32), ForeignKey("cards.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("platform", String(32), nullable=False),
    Column("url", Text, nullable=False),
    Column("raw_item_id", Integer, ForeignKey("raw_items.id", ondelete="SET NULL"), nullable=True),
    Column("published_at", DateTime(timezone=True)),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("card_id", "url", name="uq_card_source_url"),
)

chunks = Table(
    "chunks", metadata,
    Column("chunk_id", String(48), primary_key=True),  # card_x#c0 — the evidence id
    Column("card_id", String(32), ForeignKey("cards.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("idx", Integer, nullable=False),
    Column("text", Text, nullable=False),
)

niche_stats = Table(
    "niche_stats", metadata,
    Column("niche_id", String(32), ForeignKey("niches.id", ondelete="CASCADE"), primary_key=True),
    Column("month", String(7), primary_key=True),  # YYYY-MM
    Column("launches", Integer, nullable=False, default=0),
    Column("mentions", Integer, nullable=False, default=0),
)

gaps = Table(
    "gaps", metadata,
    Column("id", String(32), primary_key=True),
    Column("niche_id", String(32), ForeignKey("niches.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("title", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("score", Float, nullable=False),
    Column("evidence_ids", JSON, nullable=False, default=list),
    Column("updated_at", DateTime(timezone=True)),
)

ingestion_runs = Table(
    "ingestion_runs", metadata,
    Column("run_id", String(40), primary_key=True),
    Column("source", String(32), nullable=True),
    Column("trigger", String(16), nullable=False, default="cron"),  # cron | on_demand | snapshot
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("processed", Integer, nullable=False, default=0),
    Column("added", Integer, nullable=False, default=0),
    Column("merged", Integer, nullable=False, default=0),
    Column("dropped", Integer, nullable=False, default=0),
    Column("error", Text),
)


def kb_db_url() -> str:
    if os.getenv("KB_DATABASE_URL"):
        return os.environ["KB_DATABASE_URL"]
    return "postgresql+psycopg://{u}:{p}@{h}:{port}/{db}".format(
        u=os.getenv("POSTGRES_USER", "ideas"), p=os.getenv("POSTGRES_PASSWORD", ""),
        h=os.getenv("POSTGRES_HOST", "localhost"), port=os.getenv("POSTGRES_PORT", "5432"),
        db=os.getenv("KB_DB", "kb"),
    )


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or kb_db_url(), pool_pre_ping=True)
