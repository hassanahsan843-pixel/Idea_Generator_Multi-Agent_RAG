"""M9 entry point: facts -> four scorers in parallel -> gate inputs. The verdict is NOT decided here (M11 does that)."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from common import DIMENSIONS, DimensionScore, GateInputs, Profile
from common.config import load_engine_config
from common.llm import LLMClient
from common.schemas import Dimension
from common.trace import Tracer

from . import features as F
from .clients import CriticClient, KBClient, ScoringBackend
from .facts import IdeaFacts, extract_facts
from .scorers import SCORERS, Ctx, ScorerResult, run_scorer
from .settings import Settings


class ValidateRequest(BaseModel):
    idea: str = Field(min_length=3, max_length=5000)
    profile: Profile
    run_id: str = "run_0"
    dimensions: list[Dimension] | None = Field(
        default=None, description="Re-run only these (what-if re-runs what changed)"
    )
    facts: IdeaFacts | None = Field(default=None, description="Reuse facts from an earlier run of the same idea")


class ValidateResponse(BaseModel):
    scores: list[DimensionScore]
    gate_updates: dict[str, Any]  # only the gate inputs this call computed
    gates: GateInputs | None = None  # complete only when all six dimensions ran
    evidence: dict[str, dict]
    facts: IdeaFacts
    facts_fallback: bool = False
    abstained: list[str] = Field(default_factory=list)


@dataclass
class Deps:
    settings: Settings
    llm: LLMClient
    kb: KBClient
    critic: CriticClient
    backend: ScoringBackend


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def resolve_duplicate(suspected: str | None, products: list[dict]) -> str | None:
    """A duplicate must be a product that really is in the knowledge base (Guide 12: no invented competitors)."""
    if not suspected:
        return None
    s = _norm(suspected)
    if len(s) < 3:
        return None
    for p in products:
        n = _norm(p.get("name", ""))
        if n and (s == n or (len(s) >= 4 and s in n) or (len(n) >= 4 and n in s)):
            return p["name"]
    return None


async def gate_updates(deps: Deps, results: dict[str, ScorerResult], facts: IdeaFacts, cfg) -> dict[str, Any]:
    up: dict[str, Any] = {}
    ran = {n for n in results}
    if "demand_scorer" in ran or "competition_scorer" in ran:
        # Evidence gate counts the problem evidence the scorers actually cited (demand + differentiation).
        cited = [
            i
            for r in (results.get("demand_scorer"), results.get("competition_scorer"))
            if r
            for s in r.scores
            if s.dimension in ("demand_pain", "differentiation")
            for i in s.evidence_ids
        ]
        pool = {
            i["evidence_id"]: i
            for n in ("demand_scorer", "competition_scorer")
            if n in results
            for i in results[n].extra.get("problem_items", [])
        }
        items = [pool[i] for i in dict.fromkeys(cited) if i in pool]
        stats = None
        if cited:
            try:
                stats = await deps.kb.stats(list(dict.fromkeys(cited)))
            except Exception:
                stats = None
        if stats is None:
            stats = {
                **F.source_counts(items),
                "platforms": sorted({p for i in items for p in (i.get("platforms") or [])}),
            }
        up["n_sources"], up["n_platforms"] = stats["n_sources"], stats["n_platforms"]
        up["missing_evidence"] = F.evidence_missing(stats, cfg.min_sources, cfg.min_platforms)
    if "feasibility_scorer" in ran:
        up["est_hours"] = facts.est_hours
    if "risk_scorer" in ran:
        risk = next((s for s in results["risk_scorer"].scores if s.dimension == "risk"), None)
        # A named blocker counts only if the risk scorer agrees it is severe (rubric anchor 0-1).
        up["risk_blockers"] = list(facts.risk_blockers) if risk and not risk.abstained and risk.score <= 1.0 else []
    if "competition_scorer" in ran:
        up["duplicate_product"] = resolve_duplicate(
            facts.suspected_duplicate, results["competition_scorer"].extra.get("products", [])
        )
    return up


async def run_validation(deps: Deps, req: ValidateRequest, tracer: Tracer | None = None) -> ValidateResponse:
    tracer = tracer or Tracer(req.run_id, deps.settings.agentops_url)
    cfg = load_engine_config()
    root = tracer.emit("validators", "decision", input={"dimensions": req.dimensions or "all"})
    facts, fallback = (
        (req.facts, False) if req.facts else await extract_facts(deps.llm, req.idea, req.profile, req.run_id)
    )
    if fallback:
        tracer.emit(
            "facts_extractor", "decision", root, tool="fallback", output="model failed, searching with the idea text"
        )
    wanted = set(req.dimensions or DIMENSIONS)
    names = [n for n, (_, dims) in SCORERS.items() if wanted & set(dims)]
    ctx = Ctx(
        idea=req.idea,
        profile=req.profile,
        facts=facts,
        run_id=req.run_id,
        kb=deps.kb,
        backend=deps.backend,
        tracer=tracer,
        k=deps.settings.k,
        attempts=deps.settings.max_attempts,
    )
    done = await asyncio.gather(
        *(run_scorer(n, ctx, root, deps.settings.timeout_s) for n in names)
    )  # the four run in parallel
    results = dict(zip(names, done, strict=True))
    scores = sorted(
        (s for r in done for s in r.scores if s.dimension in wanted), key=lambda s: DIMENSIONS.index(s.dimension)
    )
    evidence = {k: v for r in done for k, v in r.evidence.items()}
    up = await gate_updates(deps, results, facts, cfg)
    full = len(scores) == len(DIMENSIONS)
    gates = GateInputs(**{k: v for k, v in up.items() if k in GateInputs.model_fields}) if full else None
    tracer.emit(
        "validators", "decision", root, output={"scores": {s.dimension: s.score for s in scores}, "gate_updates": up}
    )
    return ValidateResponse(
        scores=scores,
        gate_updates=up,
        gates=gates,
        evidence=evidence,
        facts=facts,
        facts_fallback=fallback,
        abstained=[s.dimension for s in scores if s.abstained],
    )
