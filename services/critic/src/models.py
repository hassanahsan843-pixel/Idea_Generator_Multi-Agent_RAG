from typing import Literal

from pydantic import BaseModel, Field


class Claim(BaseModel):
    claim_id: str
    text: str = Field(min_length=3, max_length=2000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)
    dimension: str | None = None  # demand_pain | competition | ... (lets M11 map an accepted objection)


class CheckRequest(BaseModel):
    claims: list[Claim] = Field(min_length=1, max_length=50)
    run_id: str | None = None
    use_llm: bool = False  # add an LLM entailment opinion via M5 /llm (on top of the cross-encoder)


Verdict = Literal["supported", "unsupported", "no_evidence", "unknown_evidence", "injection"]


class ClaimResult(BaseModel):
    claim_id: str
    supported: bool
    verdict: Verdict
    support_score: float | None = None  # cross-encoder logit of the best cited evidence
    similarity: float | None = None  # dense cosine of the best cited evidence
    best_evidence_id: str | None = None
    missing_ids: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    reason: str
    llm_opinion: bool | None = None


class CheckResponse(BaseModel):
    results: list[ClaimResult]
    n_supported: int
    n_rejected: int


class ChallengeRequest(BaseModel):
    """U8. With only `claim`: re-check it against its own evidence (defend or remove).
    With `objection` (from the Skeptic): accept the objection only if it is evidence-backed."""

    claim: Claim
    objection: Claim | None = None
    run_id: str | None = None
    use_llm: bool = False


class ChallengeResponse(BaseModel):
    action: Literal["defend", "remove", "objection_accepted", "objection_rejected"]
    claim: ClaimResult
    objection: ClaimResult | None = None
    explanation: str


class InputRailRequest(BaseModel):
    text: str = Field(max_length=20000)
    kind: Literal["idea", "profile", "answer", "chat"] = "idea"


class InputRailResponse(BaseModel):
    allowed: bool
    reasons: list[str]
    cleaned_text: str
    redactions: dict[str, int]


class FetchedTextRequest(BaseModel):
    text: str = Field(max_length=200000)
    source_id: str = "unknown"


class ApprovalRequest(BaseModel):
    run_id: str
    action: str  # e.g. deep_search, extra_debate_round, rescore_all
    estimated_cost_usd: float = 0.0
    estimated_pages: int = 0
    estimated_tokens: int = 0
