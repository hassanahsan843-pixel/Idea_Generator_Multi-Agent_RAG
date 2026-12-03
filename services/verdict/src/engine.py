"""M11 Verdict Engine: plain, deterministic code. No LLM, no clock, no randomness (Desc section 5).

Pipeline (Fig. 4): challenge penalties -> gates -> weighted score -> confidence -> thresholds
-> sensitivity -> what-would-make-GO. The same request and config always give the same Verdict.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from common import DIMENSIONS, FIRST_FIVE, DimensionScore, Verdict, VerdictRequest
from common.config import EngineConfig
from common.schemas import Change

ENGINE_VERSION = "m11@v1"
NO_ESTIMATE = "No estimate of the build effort, so the feasibility gate cannot be checked."
STEP = 0.5  # granularity of the what-would-make-GO search
EPS = 1e-9

LABELS = {
    "demand_pain": "Demand and pain",
    "competition": "Competition",
    "differentiation": "Differentiation",
    "feasibility": "Feasibility",
    "risk": "Risk",
    "learning": "Learning and portfolio value",
}


def r2(x: float) -> float:
    """Round for display. Decisions always use unrounded numbers."""
    return round(x + 0.0, 2)


@dataclass(frozen=True)
class Decision:
    verdict: str
    score: float
    weakest: str | None


# --------------------------------------------------------------------------- scoring


def weighted_score(scores: dict[str, float], weights: dict[str, float]) -> float:
    """Sum of weight x score, scaled to 0-100 (weights add to 100, scores are 0-5)."""
    return sum(weights[d] * scores[d] for d in DIMENSIONS) / 5.0


def decide(scores: dict[str, float], weights: dict[str, float], cfg: EngineConfig) -> Decision:
    """Thresholds step of Fig. 4. GO needs score >= T_go and no first-five score below the floor."""
    score = weighted_score(scores, weights)
    breach = any(scores[d] < cfg.floor - EPS for d in FIRST_FIVE)
    if score >= cfg.t_go - EPS and not breach:
        v = "GO"
    elif score >= cfg.t_no - EPS:
        v = "PIVOT"
    else:
        v = "NO-GO"
    return Decision(v, score, weakest_dimension(scores, weights))


def weakest_dimension(scores: dict[str, float], weights: dict[str, float]) -> str:
    """Lowest score. Ties go to the dimension with the larger weight, then to the fixed dimension order."""
    return min(DIMENSIONS, key=lambda d: (scores[d], -weights[d], DIMENSIONS.index(d)))


def shift_weight(weights: dict[str, float], dim: str, pct: float) -> dict[str, float]:
    """Move one weight by pct percent and share the difference among the others in proportion (Desc 5.3)."""
    new = dict(weights)
    target = weights[dim] * (1 + pct / 100.0)
    diff = target - weights[dim]
    others = sum(w for d, w in weights.items() if d != dim)
    new[dim] = target
    for d, w in weights.items():
        if d != dim:
            new[d] = w - diff * (w / others) if others else w
    return new


# --------------------------------------------------------------------------- challenge


def apply_challenge(
    scores: list[DimensionScore], req: VerdictRequest, cfg: EngineConfig
) -> tuple[list[DimensionScore], list[str]]:
    """Each accepted objection: -0.5 score (at most -1.0 per dimension) and -0.1 confidence (Desc 5.3)."""
    notes: list[str] = []
    counts: dict[str, int] = {}
    for o in req.objections:
        counts[o.dimension] = counts.get(o.dimension, 0) + 1
    out: list[DimensionScore] = []
    for s in scores:
        n = counts.get(s.dimension, 0)
        if n:
            penalty = min(cfg.max_penalty, n * cfg.penalty_per_objection)
            new_score = max(0.0, s.score - penalty)
            new_conf = max(0.0, s.confidence - n * cfg.confidence_penalty)
            notes.append(
                f"{LABELS[s.dimension]}: {n} accepted objection(s) lowered the score by {r2(s.score - new_score)} "
                f"and confidence by {r2(s.confidence - new_conf)}"
            )
            s = s.model_copy(update={"score": new_score, "confidence": new_conf})
        out.append(s)
    return out, notes


# --------------------------------------------------------------------------- gates


def run_gates(
    req: VerdictRequest, scores: dict[str, float], cfg: EngineConfig
) -> tuple[dict[str, str], dict[str, str], str | None]:
    """Evidence -> Feasibility -> Risk -> Duplicate, in order. The first failure decides; later gates are 'skipped'."""
    g = req.gates
    states = {"evidence": "skipped", "feasibility": "skipped", "risk": "skipped", "duplicate": "skipped"}
    msgs: dict[str, str] = {}
    failed: str | None = None

    for name in states:
        if failed:
            break
        if name == "evidence":
            ok = g.n_sources >= cfg.min_sources and g.n_platforms >= cfg.min_platforms
            if not ok:
                msgs[name] = (
                    f"Found {g.n_sources} independent source(s) on {g.n_platforms} platform(s); "
                    f"need at least {cfg.min_sources} sources on {cfg.min_platforms} platforms."
                )
        elif name == "feasibility":
            if g.est_hours is None:  # unknown effort: the gate cannot be judged, so it is not passed
                msgs[name] = NO_ESTIMATE
                continue
            have = req.profile.available_hours
            ok = g.est_hours <= have + EPS
            if not ok:
                msgs[name] = (
                    f"Needs about {r2(g.est_hours)} hours but you have {r2(have)} "
                    f"({r2(req.profile.hours_per_week)} h/week x {r2(req.profile.weeks_available)} weeks x "
                    f"{req.profile.team_size} people). Gap: {r2(g.est_hours - have)} hours."
                )
        elif name == "risk":
            ok = not g.risk_blockers
            if not ok:
                msgs[name] = "Blocker: " + "; ".join(g.risk_blockers)
        else:
            dup = g.duplicate_product
            ok = not dup or scores["differentiation"] >= cfg.duplicate_override - EPS
            if not ok:
                msgs[name] = (
                    f"Existing product with the same core features for the same user: {dup}. "
                    f"Differentiation is {r2(scores['differentiation'])}, needs {cfg.duplicate_override:g} or more."
                )
        states[name] = "pass" if ok else "fail"
        if not ok:
            failed = name
    return states, msgs, failed


# --------------------------------------------------------------------------- confidence


def overall_confidence(scores: list[DimensionScore], n_sources: int) -> float:
    """0.7 x mean dimension confidence + 0.3 x min(1, sources / 5). Abstaining scorers count as confidence 0."""
    mean = sum(0.0 if s.abstained else s.confidence for s in scores) / len(scores)
    return 0.7 * mean + 0.3 * min(1.0, n_sources / 5.0)


# --------------------------------------------------------------------------- sensitivity


def sensitivity(
    scores: dict[str, float], conf: dict[str, float], weights: dict[str, float], base: str, cfg: EngineConfig
) -> dict:
    """Recompute the verdict with every weight +/- 20% and the least confident score +/- 1: 6 x 2 + 2 = 14 runs."""
    flips: list[dict] = []
    runs = 0
    for d in DIMENSIONS:
        for sign in (+1, -1):
            runs += 1
            w = shift_weight(weights, d, sign * cfg.weight_delta_pct)
            res = decide(scores, w, cfg)
            if res.verdict != base:
                flips.append(
                    {
                        "change": f"{LABELS[d]} weight {'+' if sign > 0 else '-'}{cfg.weight_delta_pct:g}% "
                        f"({r2(weights[d])} to {r2(w[d])})",
                        "new_score": r2(res.score),
                        "new_verdict": res.verdict,
                    }
                )
    least = min(DIMENSIONS, key=lambda d: (conf[d], DIMENSIONS.index(d)))
    for sign in (+1, -1):
        runs += 1
        s = dict(scores)
        s[least] = min(5.0, max(0.0, s[least] + sign * cfg.score_delta))
        res = decide(s, weights, cfg)
        if res.verdict != base:
            flips.append(
                {
                    "change": f"{LABELS[least]} (least confident score) {'+' if sign > 0 else '-'}{cfg.score_delta:g} "
                    f"({r2(scores[least])} to {r2(s[least])})",
                    "new_score": r2(res.score),
                    "new_verdict": res.verdict,
                }
            )
    return {"runs": runs, "flipped": len(flips), "flips": flips, "least_confident": least}


def is_stable(
    scores: dict[str, float], conf: dict[str, float], weights: dict[str, float], cfg: EngineConfig
) -> tuple[Decision, dict]:
    d = decide(scores, weights, cfg)
    return d, sensitivity(scores, conf, weights, d.verdict, cfg)


# --------------------------------------------------------------------------- what would make GO


def what_would_make_go(
    scores: dict[str, float], conf: dict[str, float], weights: dict[str, float], cfg: EngineConfig, limit: int = 3
) -> list[Change]:
    """Smallest single-dimension increase (steps of 0.5) that gives a GO which stays GO under sensitivity.

    One proposal per dimension, smallest increase first; ties go to the larger resulting score.
    """
    options: list[tuple[float, float, Change]] = []
    for d in DIMENSIONS:
        x = scores[d]
        k = math.floor(x / STEP + EPS) + 1
        while k * STEP <= 5 + EPS:
            new = min(5.0, k * STEP)
            trial = dict(scores)
            trial[d] = new
            dec, sens = is_stable(trial, conf, weights, cfg)
            if dec.verdict == "GO" and sens["flipped"] == 0:
                options.append(
                    (
                        new - x,
                        -dec.score,
                        Change(
                            dimension=d,
                            from_score=r2(x),
                            to_score=r2(new),
                            new_score=r2(dec.score),
                            new_verdict="GO",
                            new_stability="STABLE",
                            change=f"Raise {LABELS[d]} from {r2(x)} to {r2(new)} (for example by narrowing the idea).",
                        ),
                    )
                )
                break
            k += 1
    options.sort(key=lambda o: (o[0], o[1], o[2].dimension or ""))
    return [o[2] for o in options[:limit]]


# --------------------------------------------------------------------------- main entry


def compute_verdict(req: VerdictRequest, cfg: EngineConfig) -> Verdict:
    weights = dict(cfg.weights[req.profile.goal])
    adjusted, notes = apply_challenge(req.scores, req, cfg)
    by_dim = {s.dimension: s for s in adjusted}
    scores = {d: by_dim[d].score for d in DIMENSIONS}
    conf = {d: (0.0 if by_dim[d].abstained else by_dim[d].confidence) for d in DIMENSIONS}
    ordered = [by_dim[d] for d in DIMENSIONS]

    versions = {
        "engine": ENGINE_VERSION,
        "rubrics": ",".join(sorted({s.rubric_version for s in req.scores if s.rubric_version})) or "unversioned",
        "profile_weights": cfg.weights_version,
        "thresholds": cfg.thresholds_version,
    }
    base = dict(
        idea_id=req.idea_id,
        version=req.version,
        run_id=req.run_id,
        weights=weights,
        thresholds=cfg.thresholds(),
        scores=ordered,
        adjustments=notes,
        versions=versions,
    )

    states, msgs, failed = run_gates(req, scores, cfg)
    score = weighted_score(scores, weights)
    confidence = overall_confidence(ordered, req.gates.n_sources)

    if failed == "evidence":
        missing = list(req.gates.missing_evidence) or [msgs["evidence"]]
        return Verdict(
            **base,
            verdict="INSUFFICIENT_EVIDENCE",
            stability="STABLE",
            score=r2(score),
            confidence=r2(confidence),
            gates=states,
            gate_messages=msgs,
            missing=missing,
            reasons=["Evidence gate failed: " + msgs["evidence"], "The system does not guess without evidence."],
            what_would_make_go=[Change(change="Add or find more independent evidence: " + m) for m in missing[:3]],
        )
    if failed:
        fix = {
            "feasibility": "Reduce the scope, add team members or hours, until the estimate fits your available hours.",
            "risk": "Remove or work around the named blocker, then re-validate.",
            "duplicate": "Differentiate the core features from the named product (Differentiation 3 or more).",
        }[failed]
        return Verdict(
            **base,
            verdict="NO-GO",
            stability="STABLE",
            score=r2(score),
            confidence=r2(confidence),
            gates=states,
            gate_messages=msgs,
            weakest_dimension=failed if failed != "duplicate" else "differentiation",
            reasons=[f"{failed.capitalize()} gate failed: {msgs[failed]}"],
            what_would_make_go=[Change(change=fix)],
        )

    if req.gates.est_hours is None:  # no other gate failed, but abstain instead of assuming the idea fits
        return Verdict(
            **base,
            verdict="INSUFFICIENT_EVIDENCE",
            stability="STABLE",
            score=r2(score),
            confidence=r2(confidence),
            gates=states,
            gate_messages=msgs,
            missing=[NO_ESTIMATE],
            reasons=[NO_ESTIMATE, "The system does not guess whether the idea fits your hours."],
            what_would_make_go=[Change(change="Describe the core features and scope so the effort can be estimated.")],
        )

    if confidence < cfg.min_confidence - EPS:
        return Verdict(
            **base,
            verdict="INSUFFICIENT_EVIDENCE",
            stability="STABLE",
            score=r2(score),
            confidence=r2(confidence),
            gates=states,
            gate_messages=msgs,
            weakest_dimension=None,
            missing=[
                f"Overall confidence {r2(confidence)} is below {cfg.min_confidence:g}",
                *[f"{LABELS[d]}: no cited evidence" for d in DIMENSIONS if by_dim[d].abstained],
            ],
            reasons=["Confidence too low: the system abstains instead of guessing."],
            what_would_make_go=[Change(change="Gather more evidence so the scorers can cite it.")],
        )

    dec, sens = is_stable(scores, conf, weights, cfg)
    stability = "BORDERLINE" if sens["flipped"] else "STABLE"
    reasons: list[str] = []
    breaches = [d for d in FIRST_FIVE if scores[d] < cfg.floor - EPS]
    if dec.verdict == "GO":
        reasons.append(
            f"Score {r2(dec.score)} is at least T_go {cfg.t_go:g} and no dimension is below the floor {cfg.floor:g}."
        )
    elif dec.verdict == "PIVOT":
        if breaches:
            reasons.append(f"Floor breach: {', '.join(LABELS[d] for d in breaches)} below {cfg.floor:g}.")
        else:
            reasons.append(f"Score {r2(dec.score)} is between T_no {cfg.t_no:g} and T_go {cfg.t_go:g}.")
        reasons.append(f"Weakest dimension: {LABELS[dec.weakest or '']}.")
    else:
        reasons.append(f"Score {r2(dec.score)} is below T_no {cfg.t_no:g}.")
    if stability == "BORDERLINE":
        reasons.append(f"{sens['flipped']} of {sens['runs']} sensitivity runs change the verdict.")

    wmg: list[Change] = []
    if dec.verdict != "GO" or stability == "BORDERLINE":
        wmg = what_would_make_go(scores, conf, weights, cfg)
    return Verdict(
        **base,
        verdict=dec.verdict,
        stability=stability,
        score=r2(dec.score),
        confidence=r2(confidence),
        gates=states,
        gate_messages=msgs,
        weakest_dimension=dec.weakest,
        reasons=reasons,
        what_would_make_go=wmg,
        sensitivity=sens,
    )


def compute_whatif(
    req: VerdictRequest, overrides: dict[str, float], cfg: EngineConfig, est_hours: float | None = None
) -> Verdict:
    """Apply a proposed change and recompute: version + 1, computed by the engine (U7)."""
    scores = [
        s.model_copy(update={"score": overrides[s.dimension]}) if s.dimension in overrides else s for s in req.scores
    ]
    gates = req.gates.model_copy(update={"est_hours": est_hours}) if est_hours is not None else req.gates
    new = req.model_copy(update={"scores": scores, "version": req.version + 1, "gates": gates})
    return compute_verdict(new, cfg)
