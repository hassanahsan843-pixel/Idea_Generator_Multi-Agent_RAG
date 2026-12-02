"""Request and response bodies for the M2 HTTP API."""

from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

Goal = Literal["startup", "portfolio", "course_project"]


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)  # bcrypt only reads the first 72 bytes


class UserOut(BaseModel):
    id: str
    email: str


class ProfileBody(BaseModel):
    skills: list[str] = Field(default_factory=list, max_length=40)
    hours_per_week: float = Field(default=10, ge=0, le=168)
    weeks_available: float = Field(default=12, ge=0, le=104)
    team_size: int = Field(default=1, ge=1, le=20)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Goal = "portfolio"
    interests: list[str] = Field(default_factory=list, max_length=40)


class ProfileOut(ProfileBody):
    user_id: str
    version: int


class IdeaIn(BaseModel):
    user_id: str
    title: str = Field(min_length=2, max_length=200)
    text: str = Field(min_length=10, max_length=5000)
    source: Literal["own", "generated"] = "own"


class VersionIn(BaseModel):
    text: str = Field(min_length=10, max_length=5000)
    change_note: str = Field(default="", max_length=500)


class VersionOut(BaseModel):
    idea_id: str
    version: int
    text: str
    change_note: str
    created_at: str
    verdict: str | None = None
    score: float | None = None


class IdeaOut(BaseModel):
    id: str
    user_id: str
    title: str
    source: str
    created_at: str
    latest_version: int
    latest_verdict: str | None = None
    latest_score: float | None = None
    latest_stability: str | None = None


class VerdictIn(BaseModel):
    verdict: dict[str, Any]  # the M11 Verdict JSON, stored as is
    profile_version: int = 1


class RunIn(BaseModel):
    id: str
    user_id: str
    kind: Literal["discover", "validate"]
    idea_id: str | None = None


class RunPatch(BaseModel):
    status: str | None = None
    idea_id: str | None = None


class RunOut(BaseModel):
    id: str
    user_id: str
    kind: str
    status: str
    idea_id: str | None


class ApprovalIn(BaseModel):
    run_id: str
    action: str = Field(max_length=40)
    estimated_cost_usd: float = Field(default=0, ge=0)


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "declined"]


class ApprovalOut(BaseModel):
    id: int
    run_id: str
    action: str
    estimated_cost_usd: float
    decision: str


class TurnIn(BaseModel):
    role: Literal["system", "user"]
    text: str = Field(min_length=1, max_length=4000)


class TraceIndexIn(BaseModel):
    run_id: str
    cost_usd: float = 0
    latency_ms: int = 0
    status: str = "RUNNING"
    steps: int = 0


class CacheKeyIn(BaseModel):
    idea_text: str
    profile_version: int
    rubric_version: str
    weights_version: str
    thresholds_version: str = ""
    engine_version: str = ""


class CachePut(BaseModel):
    key: str = Field(min_length=16, max_length=128)
    value: dict[str, Any]
    namespace: Literal["verdict", "retrieval"] = "verdict"
    ttl_s: int | None = Field(default=None, ge=1, le=7 * 24 * 3600)
