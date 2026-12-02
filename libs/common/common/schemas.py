"""Pydantic v2 models for every JSON object that crosses a module boundary (Guide section 2).

One definition, used by the gateway, orchestrator, validators, verdict engine and agentops.
`python -m common.export_schemas` writes the JSON Schema files into `schemas/`.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Dimension = Literal["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
DIMENSIONS: tuple[str, ...] = ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning")
# The floor applies to the first five dimensions only (Desc 5.3).
FIRST_FIVE: tuple[str, ...] = DIMENSIONS[:5]

VerdictLabel = Literal["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
Stability = Literal["STABLE", "BORDERLINE"]
GateState = Literal["pass", "fail", "skipped"]
Goal = Literal["startup", "portfolio", "course_project"]

EVIDENCE_ID = re.compile(r"^card_[A-Za-z0-9]+#c\d+$")


class IdeaCard(BaseModel):
    """Idea card stored in M6 (Guide 2.1)."""

    id: str
    name: str
    summary: str = ""
    problem: str = ""
    customer: str = "unknown"
    niche_tags: list[str] = Field(default_factory=list)
    stage: str = "unknown"
    funding_usd: float | None = None
    source: str
    url: str
    published_at: str | None = None
    fetched_at: str | None = None
    text: str = ""


class Profile(BaseModel):
    """Student profile stored in M2 (Guide 2.1)."""

    user_id: str | None = None
    skills: list[str] = Field(default_factory=list, max_length=40)
    hours_per_week: float = Field(default=10, ge=0, le=168)
    weeks_available: float = Field(default=12, ge=0, le=104)
    team_size: int = Field(default=1, ge=1, le=20)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Goal = "portfolio"
    interests: list[str] = Field(default_factory=list, max_length=40)
    version: int = 1

    @property
    def available_hours(self) -> float:
        """Total hours the team can spend: hours/week x weeks x team size."""
        return self.hours_per_week * self.weeks_available * self.team_size


class EvidenceItem(BaseModel):
    """Evidence item returned by M6 (Guide 2.2)."""

    model_config = ConfigDict(extra="allow")

    evidence_id: str
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: str = ""


class DimensionScore(BaseModel):
    """One scored dimension (Guide 2.2). A score with no evidence ids is an abstention."""

    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)
    features: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""
    rubric_version: str = ""
    model: str = ""

    @field_validator("evidence_ids")
    @classmethod
    def _ids_look_real(cls, v: list[str]) -> list[str]:
        bad = [i for i in v if not EVIDENCE_ID.match(i)]
        if bad:
            raise ValueError(f"not evidence ids: {bad}")
        return list(dict.fromkeys(v))

    @property
    def abstained(self) -> bool:
        return not self.evidence_ids

    @classmethod
    def abstain(cls, dimension: Dimension, reason: str, rubric_version: str = "", model: str = "") -> DimensionScore:
        """A scorer that cannot cite evidence abstains: confidence 0, nothing the engine can trust."""
        return cls(
            dimension=dimension,
            score=0,
            confidence=0,
            evidence_ids=[],
            reason=reason,
            rubric_version=rubric_version,
            model=model,
        )  # type: ignore[arg-type]


class GateInputs(BaseModel):
    """Facts the four hard gates need (Desc 5.2). Computed in code by M9 from the evidence."""

    n_sources: int = Field(default=0, ge=0)
    n_platforms: int = Field(default=0, ge=0)
    est_hours: float | None = Field(default=None, ge=0, description="Estimated build effort for this idea")
    risk_blockers: list[str] = Field(default_factory=list, description="Named legal/safety blockers")
    duplicate_product: str | None = Field(default=None, description="Existing product with the same core features")
    missing_evidence: list[str] = Field(default_factory=list)


class Objection(BaseModel):
    """A Skeptic objection the critic (M12) accepted as evidence-backed."""

    dimension: Dimension
    text: str = ""
    claim_id: str | None = None


class VerdictRequest(BaseModel):
    """Input of M11 POST /verdict."""

    idea_id: str = "idea_0"
    version: int = Field(default=1, ge=1)
    run_id: str = "run_0"
    profile: Profile
    scores: list[DimensionScore]
    gates: GateInputs = Field(default_factory=lambda: GateInputs())
    objections: list[Objection] = Field(default_factory=list)

    @model_validator(mode="after")
    def _six_unique_dimensions(self) -> VerdictRequest:
        names = [s.dimension for s in self.scores]
        if sorted(names) != sorted(DIMENSIONS):
            raise ValueError(f"need exactly one score for each of {list(DIMENSIONS)}, got {names}")
        return self


class WhatIfRequest(BaseModel):
    """Input of M11 POST /whatif: same as a verdict, plus score overrides to simulate a change."""

    base: VerdictRequest
    overrides: dict[Dimension, float] = Field(min_length=1)
    est_hours: float | None = Field(default=None, ge=0, description="Apply a smaller scope to the feasibility gate")

    @field_validator("overrides")
    @classmethod
    def _range(cls, v: dict[str, float]) -> dict[str, float]:
        for d, s in v.items():
            if not 0 <= s <= 5:
                raise ValueError(f"{d}: score must be 0..5")
        return v


class Flip(BaseModel):
    """One sensitivity run that changed the verdict."""

    change: str
    new_score: float
    new_verdict: VerdictLabel


class Change(BaseModel):
    """A concrete proposal for 'what would make this GO' (U7)."""

    dimension: str | None = None
    change: str
    from_score: float | None = None
    to_score: float | None = None
    new_score: float | None = None
    new_verdict: VerdictLabel | None = None
    new_stability: Stability | None = None


class Verdict(BaseModel):
    """Output of M11 (Guide 2.3), plus the explanations the verdict card shows."""

    idea_id: str
    version: int
    run_id: str
    verdict: VerdictLabel
    stability: Stability
    score: float
    confidence: float
    gates: dict[str, GateState]
    gate_messages: dict[str, str] = Field(default_factory=dict)
    weights: dict[str, float]
    thresholds: dict[str, float]
    scores: list[DimensionScore]
    weakest_dimension: str | None = None
    reasons: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list, description="What INSUFFICIENT_EVIDENCE lacks (U10)")
    what_would_make_go: list[Change] = Field(default_factory=list)
    sensitivity: dict[str, Any] = Field(default_factory=lambda: {"runs": 0, "flipped": 0, "flips": []})
    adjustments: list[str] = Field(default_factory=list, description="Challenge penalties that were applied")
    versions: dict[str, str] = Field(default_factory=dict)


class Claim(BaseModel):
    """A claim the critic can re-check (U8)."""

    claim_id: str
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    dimension: Dimension | None = None


class TraceRecord(BaseModel):
    """Trace record written to M13 for every step (Guide 2.3)."""

    run_id: str | None = None
    step_id: int | None = None
    parent_step: int | None = None
    agent: str = "unknown"
    kind: Literal["tool_call", "llm_call", "decision"] = "decision"
    tool: str | None = None
    input: Any = None
    output: Any = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    retries: int = 0
    model: str | None = None
    cache_hit: bool = False
    error: str | None = None
    ts: str | None = None
