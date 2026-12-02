from typing import Any, Literal

from pydantic import BaseModel, Field

from common import Profile


class IdeaDraft(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    text: str = Field(min_length=20, max_length=1500)
    niche: str = Field(default="", max_length=80)
    gap_evidence_ids: list[str] = Field(default_factory=list, max_length=12)
    est_hours: float | None = Field(default=None, ge=0, le=50000)


class IdeatorOut(BaseModel):
    ideas: list[IdeaDraft] = Field(max_length=8)


class MissingFeature(BaseModel):
    feature: str = Field(max_length=200)
    evidence_ids: list[str] = Field(default_factory=list, max_length=8)


class AnalystOut(BaseModel):
    missing_features: list[MissingFeature] = Field(default_factory=list, max_length=8)


class SkepticObjection(BaseModel):
    idea: int = Field(ge=0)
    dimension: Literal["demand_pain", "competition", "differentiation", "feasibility", "risk"]
    text: str = Field(min_length=5, max_length=600)
    evidence_ids: list[str] = Field(default_factory=list, max_length=8)
    fatal: bool = False


class SkepticOut(BaseModel):
    objections: list[SkepticObjection] = Field(default_factory=list, max_length=12)


class DiscoverRequest(BaseModel):
    profile: Profile
    niche_wish: str | None = Field(default=None, max_length=300)
    run_id: str = "run_0"
    n_ideas: int = Field(default=4, ge=1, le=6)
    max_rounds: int = Field(default=3, ge=1, le=3)  # the plan's hard limit is 3 (budgets.yaml debate.max_rounds)


class Idea(BaseModel):
    id: str
    title: str
    text: str
    niche: str = ""
    gap_evidence_ids: list[str]
    est_hours: float | None = None
    missing_features: list[MissingFeature] = Field(default_factory=list)
    objections: list[dict[str, Any]] = Field(default_factory=list)  # accepted, non-fatal: M11 applies the penalty later
    rounds_survived: int = 0
    source: Literal["generated"] = "generated"


class Dropped(BaseModel):
    title: str
    round: int
    reason: str
    kind: Literal["no_gap_evidence", "renamed_copy", "too_big", "defeated", "duplicate_title"]
    objection: dict[str, Any] | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class DiscoverResponse(BaseModel):
    ideas: list[Idea]
    dropped: list[Dropped]
    rounds: int
    prompt_versions: dict[str, str]
    niches: list[dict[str, Any]] = Field(default_factory=list)
