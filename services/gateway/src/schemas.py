"""Every request body the public API accepts. Unknown fields are refused, lengths are bounded."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from common.schemas import Dimension


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(Strict):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class ProfileIn(Strict):
    skills: list[str] = Field(default_factory=list, max_length=40)
    hours_per_week: float = Field(default=10, ge=0, le=168)
    weeks_available: float = Field(default=12, ge=0, le=104)
    team_size: int = Field(default=1, ge=1, le=20)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Literal["startup", "portfolio", "course_project"] = "portfolio"
    interests: list[str] = Field(default_factory=list, max_length=40)


class ValidateIn(Strict):
    idea_text: str = Field(min_length=3, max_length=5000)
    idea_id: str | None = Field(default=None, max_length=40)


class DiscoverIn(Strict):
    niche_wish: str | None = Field(default=None, max_length=300)
    deep: bool = False
    n_ideas: int = Field(default=3, ge=1, le=5)


class AnswerIn(Strict):
    question_id: str = Field(max_length=40)
    answer: str = Field(min_length=1, max_length=2000)


class ApproveIn(Strict):
    decision: Literal["approved", "declined"]


class ChallengeIn(Strict):
    dimension: Dimension
    version: int | None = Field(default=None, ge=1)
    objection: str | None = Field(default=None, min_length=3, max_length=600)


class WhatIfIn(Strict):
    version: int = Field(ge=1)
    dimension: Dimension
    change: str = Field(min_length=3, max_length=500)
    to_score: float | None = Field(default=None, ge=0, le=5)
    preview: bool = False
