from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class RawItem(BaseModel):
    """One public item fetched by a scout. Ingestion (M6i) turns raw items into idea cards.

    Only what an idea card needs is kept: no authors, no user names, no private data (Guide §5).
    """

    source: str  # hackernews | github | yc | reddit | producthunt
    external_id: str
    kind: Literal["product", "complaint", "discussion"] = "product"
    url: str  # public link that credits the source
    title: str
    text: str = ""
    published_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ScoutRequest(BaseModel):
    source: str
    query: str | None = None
    limit: int = Field(50, ge=1, le=500)
    run_id: str | None = None
    ingest: bool = True


class ScoutResult(BaseModel):
    source: str
    fetched: int
    inserted: int
    errors: list[str] = Field(default_factory=list)
    ingest: dict[str, Any] | None = None
