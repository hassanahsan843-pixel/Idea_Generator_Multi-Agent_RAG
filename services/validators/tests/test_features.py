from datetime import UTC, datetime, timedelta

import pytest

from common import Profile
from src import features as F

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def mk(card, plat, days, kind="complaint"):
    return {
        "card_id": card,
        "platforms": [plat],
        "source": plat,
        "kind": kind,
        "published_at": (NOW - timedelta(days=days)).isoformat(),
    }


def test_source_counts_are_distinct_cards_and_platforms():
    items = [mk("c1", "hackernews", 5), mk("c1", "hackernews", 5), mk("c2", "github", 5)]
    assert F.source_counts(items) == {"n_sources": 2, "n_platforms": 2}


def test_trend_growth_recent_vs_prior_half_year():
    items = [mk("a", "x", 10), mk("b", "x", 50), mk("c", "x", 100), mk("d", "x", 200), mk("e", "x", 300)]
    assert F.trend_growth(items, NOW) == pytest.approx((3 - 2) / 2)
    assert F.trend_growth([mk("a", "x", 10), mk("b", "x", 20)], NOW) == 2.0  # no prior mentions: divide by 1
    assert F.trend_growth([{"card_id": "z", "published_at": None}], NOW) == 0.0


def test_demand_features_count_complaints():
    f = F.demand_features([mk("a", "hackernews", 5), mk("b", "github", 5, "discussion")], NOW)
    assert f["complaint_count"] == 1 and f["n_platforms"] == 2


def test_feasibility_features_use_profile_hours_and_skills():
    p = Profile(skills=["Python", "React"], hours_per_week=10, weeks_available=12, team_size=2, compute="laptop")
    f = F.feasibility_features(p, 120, ["python", "postgres"], needs_gpu=True)
    assert f["available_hours"] == 240 and f["hours_ratio"] == 0.5
    assert f["skill_overlap"] == 0.5 and f["compute_ok"] is False
    assert F.feasibility_features(p, None, [], False)["hours_ratio"] is None


def test_learning_features_new_skills_and_wanted_overlap():
    p = Profile(skills=["python"], interests=["docker", "kubernetes"])
    f = F.learning_features(p, ["python", "docker", "kubernetes", "rag"])
    assert f["n_new_skills"] == 3 and f["wanted_overlap"] == 0.5


def test_evidence_missing_is_plain_language():
    msgs = F.evidence_missing({"n_sources": 1, "n_platforms": 1, "platforms": ["hackernews"]}, 3, 2)
    assert "Only 1 independent" in msgs[0] and "hackernews" in msgs[1]
    assert F.evidence_missing({"n_sources": 3, "n_platforms": 2, "platforms": []}, 3, 2) == []
