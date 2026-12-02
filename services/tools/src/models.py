from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl


class FetchRequest(BaseModel):
    url: HttpUrl
    method: Literal["GET", "POST"] = "GET"
    params: dict[str, str | int | float] = Field(default_factory=dict)
    json_body: dict[str, Any] | None = None
    run_id: str | None = None
    agent: str | None = None
    purpose: str = "scout"
    no_cache: bool = False


class FetchResponse(BaseModel):
    url: str
    domain: str
    status: int
    content_type: str
    data: Any | None = None  # parsed JSON (sanitised) when the response is JSON
    text: str | None = None  # sanitised text otherwise
    fetched_at: str
    cache_hit: bool = False
    removed: int = 0
    flags: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    retries: int = 0


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    model: str | None = None
    temperature: float = Field(0.0, ge=0, le=2)
    max_tokens: int = Field(800, ge=1, le=8192)
    json_mode: bool = False
    run_id: str | None = None
    agent: str | None = None


class LLMResponse(BaseModel):
    content: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    cache_hit: bool = False


class BudgetExtend(BaseModel):
    pages: float = 0
    tokens: float = 0
    cost_usd: float = 0
