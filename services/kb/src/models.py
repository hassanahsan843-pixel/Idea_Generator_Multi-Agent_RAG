from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Mode = Literal["dense", "sparse", "hybrid", "hybrid_rerank"]


class Filters(BaseModel):
    sources: list[str] | None = None  # hackernews | github | yc | reddit | producthunt
    niche_tags: list[str] | None = None
    kinds: list[Literal["product", "complaint", "discussion"]] | None = None
    date_from: date | None = None
    date_to: date | None = None
    exclude_card_ids: list[str] | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    k: int = Field(8, ge=1, le=50)
    filters: Filters = Field(default_factory=Filters)
    mode: Mode = "hybrid_rerank"
    max_per_card: int = Field(2, ge=1, le=10)
    run_id: str | None = None


class Evidence(BaseModel):
    """Guide §2.2 evidence item, plus fields the scorers and the UI need."""

    evidence_id: str  # card_x#c0
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: str
    name: str
    kind: str
    platforms: list[str]
    niche_tags: list[str]
    published_at: str | None = None
    score: float


class SearchResponse(BaseModel):
    query: str
    mode: Mode
    items: list[Evidence]
    latency_ms: int
    cache_hit: bool = False
    index_version: str


class EvidenceBatch(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)


class EvidenceStats(BaseModel):
    n_evidence: int
    n_cards: int
    n_sources: int  # independent sources = distinct card source URLs
    n_platforms: int
    platforms: list[str]
    n_products: int
    n_complaints: int
    missing_ids: list[str]
    newest: str | None
    oldest: str | None
