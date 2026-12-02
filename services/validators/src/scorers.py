"""The four scorers (Desc M9). Each has its own rubric(s), its own KB queries and its own features.

demand_scorer       -> demand_pain
competition_scorer  -> competition, differentiation
feasibility_scorer  -> feasibility, learning   (both depend on this student's profile)
risk_scorer         -> risk
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from common import DimensionScore, Profile
from common.rubrics import load_rubric
from common.scoring import EvidenceLine, ScoreRequest, to_dimension_score
from common.trace import Tracer

from . import features as F
from .clients import ABSTAINED, KB_FAILURES, KBClient, ScoringBackend
from .facts import IdeaFacts


@dataclass
class Ctx:
    idea: str
    profile: Profile
    facts: IdeaFacts
    run_id: str
    kb: KBClient
    backend: ScoringBackend
    tracer: Tracer
    k: int = 8
    attempts: int = 2


@dataclass
class ScorerResult:
    scores: list[DimensionScore] = field(default_factory=list)
    evidence: dict[str, dict] = field(default_factory=dict)  # evidence_id -> KB item, for the UI links
    extra: dict[str, Any] = field(default_factory=dict)  # facts for the gates


async def retrieve(ctx: Ctx, agent: str, queries: list[str], kinds: list[str], parent: int | None) -> list[dict]:
    """Run the scorer's own queries in the KB; a failed query does not fail the scorer."""
    seen: dict[str, dict] = {}
    for q in queries[:3]:
        t = ctx.tracer.timer()
        try:
            items = await ctx.kb.search(q, kinds, ctx.k, ctx.run_id, ctx.attempts)
            err = None
        except Exception as e:  # tool timeout / KB down: the scorer abstains instead of crashing the run
            items, err = [], f"{type(e).__name__}: {str(e)[:120]}"
            KB_FAILURES.labels("search").inc()
        ctx.tracer.emit(
            agent,
            "tool_call",
            parent,
            tool="search_kb",
            input={"query": q, "kinds": kinds},
            output={"n": len(items), "ids": [i["evidence_id"] for i in items][:10]},
            latency_ms=t.ms(),
            error=err,
        )
        for it in items:
            if it["evidence_id"] not in seen or it.get("score", 0) > seen[it["evidence_id"]].get("score", 0):
                seen[it["evidence_id"]] = it
    return sorted(seen.values(), key=lambda i: -i.get("score", 0))


def lines(items: list[dict], limit: int = 10) -> list[EvidenceLine]:
    return [
        EvidenceLine(evidence_id=i["evidence_id"], quote=i["quote"][:600], source=i.get("source", ""))
        for i in items[:limit]
    ]


async def score_dimension(
    ctx: Ctx, agent: str, dimension: str, items: list[dict], feats: dict, parent: int | None
) -> DimensionScore:
    rubric = load_rubric(dimension)
    req = ScoreRequest(
        dimension=dimension,
        rubric_version=rubric["rubric_version"],
        idea=ctx.idea,
        evidence=lines(items),  # type: ignore[arg-type]
        features=feats,
        run_id=ctx.run_id,
        profile={
            "skills": ctx.profile.skills,
            "hours_per_week": ctx.profile.hours_per_week,
            "weeks": ctx.profile.weeks_available,
            "team": ctx.profile.team_size,
            "compute": ctx.profile.compute,
            "goal": ctx.profile.goal,
            "interests": ctx.profile.interests,
        },
    )
    if not req.evidence:  # nothing to cite: abstain without spending a model call
        ABSTAINED.labels(dimension).inc()
        ctx.tracer.emit(agent, "decision", parent, tool="abstain", output=f"{dimension}: no evidence retrieved")
        return DimensionScore.abstain(
            dimension, "Abstained: the knowledge base returned no evidence.", req.rubric_version
        )  # type: ignore[arg-type]
    out, model = await ctx.backend.score(req, ctx.tracer, parent)
    if out is None:
        ABSTAINED.labels(dimension).inc()
        return DimensionScore.abstain(
            dimension, "Abstained: the scorer did not return valid JSON.", req.rubric_version, model
        )  # type: ignore[arg-type]
    ds = to_dimension_score(out, req, model)
    if ds.abstained:
        ABSTAINED.labels(dimension).inc()
    ctx.tracer.emit(
        agent,
        "decision",
        parent,
        output={
            "dimension": dimension,
            "score": ds.score,
            "confidence": ds.confidence,
            "evidence_ids": ds.evidence_ids,
        },
    )
    return ds


def by_id(*groups: list[dict]) -> dict[str, dict]:
    return {i["evidence_id"]: i for g in groups for i in g}


async def demand_scorer(ctx: Ctx, parent: int | None) -> ScorerResult:
    items = await retrieve(ctx, "demand_scorer", ctx.facts.queries.demand, ["complaint", "discussion"], parent)
    ds = await score_dimension(ctx, "demand_scorer", "demand_pain", items, F.demand_features(items), parent)
    return ScorerResult([ds], by_id(items), {"problem_items": items})


async def competition_scorer(ctx: Ctx, parent: int | None) -> ScorerResult:
    products = await retrieve(ctx, "competition_scorer", ctx.facts.queries.competition, ["product"], parent)
    complaints = await retrieve(ctx, "competition_scorer", ctx.facts.queries.differentiation, ["complaint"], parent)
    comp = await score_dimension(
        ctx, "competition_scorer", "competition", products, F.competition_features(products), parent
    )
    diff = await score_dimension(
        ctx,
        "competition_scorer",
        "differentiation",
        complaints + products[:4],
        F.differentiation_features(complaints, products),
        parent,
    )
    return ScorerResult([comp, diff], by_id(products, complaints), {"products": products, "problem_items": complaints})


async def feasibility_scorer(ctx: Ctx, parent: int | None) -> ScorerResult:
    items = await retrieve(ctx, "feasibility_scorer", ctx.facts.queries.feasibility, ["product"], parent)
    f = ctx.facts
    ff = F.feasibility_features(ctx.profile, f.est_hours, f.skills_needed, f.needs_gpu)
    feas = await score_dimension(ctx, "feasibility_scorer", "feasibility", items, ff, parent)
    learn = await score_dimension(
        ctx, "feasibility_scorer", "learning", items, F.learning_features(ctx.profile, f.skills_needed), parent
    )
    return ScorerResult([feas, learn], by_id(items), {"est_hours": f.est_hours})


async def risk_scorer(ctx: Ctx, parent: int | None) -> ScorerResult:
    items = await retrieve(ctx, "risk_scorer", ctx.facts.queries.risk, ["complaint", "discussion"], parent)
    f = ctx.facts
    rf = F.risk_features(f.risk_flags, f.handles_personal_data, f.regulated_domain)
    ds = await score_dimension(ctx, "risk_scorer", "risk", items, rf, parent)
    return ScorerResult([ds], by_id(items), {"risk_flags": f.risk_flags, "risk_blockers": f.risk_blockers})


SCORERS = {
    "demand_scorer": (demand_scorer, ("demand_pain",)),
    "competition_scorer": (competition_scorer, ("competition", "differentiation")),
    "feasibility_scorer": (feasibility_scorer, ("feasibility", "learning")),
    "risk_scorer": (risk_scorer, ("risk",)),
}


async def run_scorer(name: str, ctx: Ctx, parent: int | None, timeout_s: float) -> ScorerResult:
    """One scorer with a timeout. A timeout or crash makes ITS dimensions abstain; the other scorers still finish."""
    fn, dims = SCORERS[name]
    try:
        return await asyncio.wait_for(fn(ctx, parent), timeout_s)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        from common.llm import BudgetExceeded

        if isinstance(e, BudgetExceeded):
            raise
        why = f"timeout after {timeout_s:g}s" if isinstance(e, TimeoutError) else f"{type(e).__name__}: {str(e)[:100]}"
        ctx.tracer.emit(name, "decision", parent, tool="scorer_failed", error=why, output=f"{', '.join(dims)} abstain")
        for d in dims:
            ABSTAINED.labels(d).inc()
        return ScorerResult([DimensionScore.abstain(d, f"Abstained: scorer failed ({why}).") for d in dims])  # type: ignore[arg-type]
