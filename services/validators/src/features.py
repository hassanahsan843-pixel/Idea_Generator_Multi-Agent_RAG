"""Features computed in code from the evidence and the profile (Desc 5.1: features + model judgment).

Pure functions: no network, no model. The scorers pass these numbers into the prompt and they are stored on each score.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from common import Profile


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def source_counts(items: list[dict]) -> dict[str, int]:
    """Independent sources = distinct cards (each card is one public page); platforms = distinct sites."""
    cards = {i["card_id"] for i in items}
    platforms: set[str] = set()
    for i in items:
        platforms.update(i.get("platforms") or [i.get("source", "")])
    platforms.discard("")
    return {"n_sources": len(cards), "n_platforms": len(platforms)}


def trend_growth(items: list[dict], now: datetime | None = None) -> float:
    """(mentions in the last 180 days - mentions in the 180 days before) / max(1, the earlier count)."""
    now = now or datetime.now(UTC)
    recent = prior = 0
    for i in items:
        d = _date(i.get("published_at"))
        if d is None:
            continue
        if d >= now - timedelta(days=180):
            recent += 1
        elif d >= now - timedelta(days=360):
            prior += 1
    return round((recent - prior) / max(1, prior), 3)


def demand_features(items: list[dict], now: datetime | None = None) -> dict[str, Any]:
    return {
        **source_counts(items),
        "complaint_count": sum(1 for i in items if i.get("kind") == "complaint"),
        "trend_growth": trend_growth(items, now),
    }


def competition_features(products: list[dict]) -> dict[str, Any]:
    cards = {p["card_id"] for p in products}
    return {
        "competitor_count": len(cards),
        "top_competitor_score": round(max((p.get("score", 0) for p in products), default=0.0), 3),
    }


def differentiation_features(complaints: list[dict], products: list[dict]) -> dict[str, Any]:
    return {
        "gap_evidence_count": len({c["card_id"] for c in complaints}),
        "closest_product_score": round(max((p.get("score", 0) for p in products), default=0.0), 3),
    }


def _norm(xs: list[str]) -> set[str]:
    return {x.strip().lower() for x in xs if x and x.strip()}


def _matches(needed: str, have: set[str]) -> bool:
    return any(needed == h or needed in h or h in needed for h in have)


def feasibility_features(
    profile: Profile, est_hours: float | None, skills_needed: list[str], needs_gpu: bool
) -> dict[str, Any]:
    have = _norm(profile.skills)
    need = _norm(skills_needed)
    overlap = (sum(1 for n in need if _matches(n, have)) / len(need)) if need else 1.0
    avail = profile.available_hours
    return {
        "est_hours": est_hours,
        "available_hours": round(avail, 1),
        "hours_ratio": round(est_hours / avail, 3) if est_hours is not None and avail > 0 else None,
        "skill_overlap": round(overlap, 3),
        "needs_gpu": needs_gpu,
        "compute_ok": (not needs_gpu) or profile.compute != "laptop",
    }


def risk_features(flags: list[str], personal_data: bool, regulated: bool) -> dict[str, Any]:
    return {"n_risk_flags": len(flags), "handles_personal_data": personal_data, "regulated_domain": regulated}


def learning_features(profile: Profile, skills_needed: list[str]) -> dict[str, Any]:
    have, need, wants = _norm(profile.skills), _norm(skills_needed), _norm(profile.interests)
    new = [n for n in need if not _matches(n, have)]
    return {
        "n_new_skills": len(new),
        "wanted_overlap": round(sum(1 for n in need if _matches(n, wants)) / len(need), 3) if need else 0.0,
        "goal": profile.goal,
    }


def evidence_missing(stats: dict[str, Any], min_sources: int, min_platforms: int) -> list[str]:
    """Plain-language list of what the evidence gate lacks (U10)."""
    out = []
    if stats["n_sources"] < min_sources:
        out.append(
            f"Only {stats['n_sources']} independent source(s) describe this problem; need at least {min_sources}."
        )
    if stats["n_platforms"] < min_platforms:
        plats = ", ".join(stats.get("platforms") or []) or "none"
        out.append(f"Evidence comes from {stats['n_platforms']} platform(s) ({plats}); need at least {min_platforms}.")
    return out
