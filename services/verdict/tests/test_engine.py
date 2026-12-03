"""Unit tests for M11: every gate, every threshold edge, sensitivity, what-would-make-GO, the Desc 5.4 example."""

import pytest

from common import DIMENSIONS, DimensionScore, GateInputs, Objection, Profile
from src.engine import (
    compute_verdict,
    compute_whatif,
    decide,
    overall_confidence,
    shift_weight,
    weighted_score,
)

WORKED = {
    "demand_pain": 3.5,
    "competition": 2.0,
    "differentiation": 3.0,
    "feasibility": 4.0,
    "risk": 3.5,
    "learning": 4.5,
}


# ------------------------------------------------------------------ Desc 5.4 worked example


def test_worked_example_is_go_borderline_70_5(mk, cfg):
    v = compute_verdict(mk(WORKED), cfg)
    assert v.score == 70.5
    assert v.verdict == "GO"
    assert v.stability == "BORDERLINE"
    assert v.weakest_dimension == "competition"
    assert v.sensitivity["runs"] == 14


def test_worked_example_feasibility_weight_minus_20_gives_69_9_and_pivot(mk, cfg):
    w = dict(cfg.weights["portfolio"])
    shifted = shift_weight(w, "feasibility", -20)
    assert shifted["feasibility"] == pytest.approx(20)
    assert sum(shifted.values()) == pytest.approx(100)
    assert weighted_score(WORKED, shifted) == pytest.approx(69.87, abs=0.01)
    assert decide(WORKED, shifted, cfg).verdict == "PIVOT"
    v = compute_verdict(mk(WORKED), cfg)
    assert any("Feasibility weight -20%" in f["change"] and f["new_verdict"] == "PIVOT" for f in v.sensitivity["flips"])


def test_worked_example_competition_3_is_73_5_and_stable_go(mk, cfg):
    v = compute_whatif(mk(WORKED), {"competition": 3.0}, cfg)
    assert v.score == 73.5 and v.verdict == "GO" and v.stability == "STABLE"
    assert v.version == 2  # the what-if creates the next version
    shifted = shift_weight(dict(cfg.weights["portfolio"]), "feasibility", -20)
    assert weighted_score({**WORKED, "competition": 3.0}, shifted) == pytest.approx(73.1, abs=0.1)


def test_worked_example_what_would_make_go_proposes_a_stable_go(mk, cfg):
    v = compute_verdict(mk(WORKED), cfg)
    assert v.what_would_make_go, "a BORDERLINE GO must say what makes it stable"
    comp = next(c for c in v.what_would_make_go if c.dimension == "competition")
    assert (comp.from_score, comp.to_score, comp.new_score, comp.new_verdict) == (2.0, 3.0, 73.5, "GO")
    for c in v.what_would_make_go:  # every proposal must really be a stable GO
        assert c.new_verdict == "GO" and c.new_stability == "STABLE"
        applied = compute_whatif(mk(WORKED), {c.dimension: c.to_score}, cfg)
        assert applied.verdict == "GO" and applied.stability == "STABLE"


def test_what_would_make_go_is_smallest_first(mk, cfg):
    deltas = [c.to_score - c.from_score for c in compute_verdict(mk(WORKED), cfg).what_would_make_go]
    assert deltas == sorted(deltas)


def test_stable_go_proposes_nothing(mk, cfg):
    v = compute_verdict(mk(4.5), cfg)
    assert v.verdict == "GO" and v.stability == "STABLE" and v.what_would_make_go == []


# ------------------------------------------------------------------ threshold edges


def uniform_with_demand_offset(score_target: float, cfg):
    """Portfolio weights: demand weight 15 -> 3 points of total per 1.0 of demand score; others at 3.5 (= 70)."""
    return {**{d: 3.5 for d in DIMENSIONS}, "demand_pain": 3.5 + (score_target - 70) / 3}


@pytest.mark.parametrize("target,expected", [(69.99, "PIVOT"), (70.0, "GO"), (70.01, "GO")])
def test_t_go_edge(mk, cfg, target, expected):
    v = compute_verdict(mk(uniform_with_demand_offset(target, cfg)), cfg)
    assert v.verdict == expected
    assert v.score == pytest.approx(target, abs=0.006)


@pytest.mark.parametrize("target,expected", [(49.99, "NO-GO"), (50.0, "PIVOT"), (50.01, "PIVOT")])
def test_t_no_edge(mk, cfg, target, expected):
    scores = {d: 2.5 for d in DIMENSIONS}
    scores["demand_pain"] = 2.5 + (target - 50) / 3
    assert compute_verdict(mk(scores), cfg).verdict == expected


def test_floor_breach_blocks_go_even_with_high_score(mk, cfg):
    scores = {d: 5.0 for d in DIMENSIONS}
    scores["demand_pain"] = 1.49
    v = compute_verdict(mk(scores), cfg)
    assert v.score > 70
    assert v.verdict == "PIVOT" and v.weakest_dimension == "demand_pain"
    assert any("Floor breach" in r for r in v.reasons)


def test_floor_exactly_1_5_is_not_a_breach(mk, cfg):
    scores = {d: 5.0 for d in DIMENSIONS}
    scores["risk"] = 1.5
    assert compute_verdict(mk(scores), cfg).verdict == "GO"


def test_floor_does_not_apply_to_learning(mk, cfg):
    scores = {d: 5.0 for d in DIMENSIONS}
    scores["learning"] = 0.0
    assert compute_verdict(mk(scores), cfg).verdict == "GO"


def test_floor_breach_with_low_score_is_no_go(mk, cfg):
    scores = {d: 1.0 for d in DIMENSIONS}
    assert compute_verdict(mk(scores), cfg).verdict == "NO-GO"


# ------------------------------------------------------------------ confidence


def test_confidence_formula(mk):
    req = mk(3.5, conf=0.8, gates=GateInputs(n_sources=3, n_platforms=2, est_hours=1))
    assert overall_confidence(req.scores, 3) == pytest.approx(0.7 * 0.8 + 0.3 * 0.6)
    assert overall_confidence(req.scores, 50) == pytest.approx(0.7 * 0.8 + 0.3)  # sources capped at 5


def test_confidence_0_49_is_insufficient_evidence(mk, cfg):
    v = compute_verdict(mk(4.5, conf=0.27, gates=GateInputs(n_sources=5, n_platforms=2, est_hours=1)), cfg)
    assert v.confidence == pytest.approx(0.49, abs=0.005)
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and v.missing


def test_confidence_exactly_0_5_passes(mk, cfg):
    v = compute_verdict(mk(4.5, conf=2 / 7, gates=GateInputs(n_sources=5, n_platforms=2, est_hours=1)), cfg)
    assert v.confidence == pytest.approx(0.5)
    assert v.verdict == "GO"


def test_abstaining_scorer_counts_as_zero_confidence(mk, cfg):
    req = mk(4.5, conf=0.9)
    req.scores[0] = DimensionScore.abstain("demand_pain", "no evidence found")
    v = compute_verdict(req, cfg)
    assert v.confidence == pytest.approx(0.7 * (0.9 * 5 / 6) + 0.3, abs=0.01)
    req2 = mk(4.5, conf=0.5)
    for i in range(3):
        req2.scores[i] = DimensionScore.abstain(DIMENSIONS[i], "none")
    out = compute_verdict(req2, cfg)
    assert out.verdict == "INSUFFICIENT_EVIDENCE"
    assert any("no cited evidence" in m for m in out.missing)


# ------------------------------------------------------------------ gates


def test_evidence_gate_needs_3_sources_and_2_platforms(mk, cfg):
    for n_src, n_plat, ok in [(2, 2, False), (3, 1, False), (3, 2, True), (10, 1, False)]:
        v = compute_verdict(mk(4.5, gates=GateInputs(n_sources=n_src, n_platforms=n_plat, est_hours=1)), cfg)
        assert (v.gates["evidence"] == "pass") is ok
        assert (v.verdict == "INSUFFICIENT_EVIDENCE") is (not ok)


def test_evidence_gate_lists_what_is_missing_and_does_not_guess(mk, cfg):
    v = compute_verdict(
        mk(4.5, gates=GateInputs(n_sources=1, n_platforms=1, missing_evidence=["No Reddit mentions"])), cfg
    )
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and v.missing == ["No Reddit mentions"]
    assert v.gates == {"evidence": "fail", "feasibility": "skipped", "risk": "skipped", "duplicate": "skipped"}


def test_feasibility_gate_states_hours_gap(mk, cfg):
    prof = Profile(hours_per_week=10, weeks_available=2, team_size=1)  # 20 hours
    v = compute_verdict(mk(4.5, profile=prof, gates=GateInputs(n_sources=5, n_platforms=2, est_hours=200)), cfg)
    assert v.verdict == "NO-GO" and v.gates["feasibility"] == "fail"
    assert "Gap: 180" in v.gate_messages["feasibility"]


def test_feasibility_gate_boundary_is_inclusive(mk, cfg):
    prof = Profile(hours_per_week=10, weeks_available=2, team_size=1)
    ok = compute_verdict(mk(4.5, profile=prof, gates=GateInputs(n_sources=5, n_platforms=2, est_hours=20)), cfg)
    bad = compute_verdict(mk(4.5, profile=prof, gates=GateInputs(n_sources=5, n_platforms=2, est_hours=20.01)), cfg)
    assert ok.gates["feasibility"] == "pass" and bad.gates["feasibility"] == "fail"


def test_same_idea_differs_by_student(mk, cfg):
    """Desc section 2: GO for a team with 200 free hours, NO-GO for a solo student with 20."""
    gates = GateInputs(n_sources=5, n_platforms=2, est_hours=150)
    big = compute_verdict(
        mk(4.5, profile=Profile(hours_per_week=20, weeks_available=10, team_size=1), gates=gates), cfg
    )
    small = compute_verdict(
        mk(4.5, profile=Profile(hours_per_week=2, weeks_available=10, team_size=1), gates=gates), cfg
    )
    assert big.verdict == "GO" and small.verdict == "NO-GO"


def test_risk_gate_names_the_blocker(mk, cfg):
    v = compute_verdict(
        mk(4.5, gates=GateInputs(n_sources=5, n_platforms=2, est_hours=1, risk_blockers=["stores medical records"])),
        cfg,
    )
    assert v.verdict == "NO-GO" and v.gates["risk"] == "fail"
    assert "stores medical records" in v.gate_messages["risk"]


def test_duplicate_gate_names_product_and_is_overridden_by_differentiation_3(mk, cfg):
    gates = GateInputs(n_sources=5, n_platforms=2, est_hours=1, duplicate_product="Notion")
    low = compute_verdict(mk({**{d: 4.5 for d in DIMENSIONS}, "differentiation": 2.9}, gates=gates), cfg)
    assert low.verdict == "NO-GO" and "Notion" in low.gate_messages["duplicate"]
    edge = compute_verdict(mk({**{d: 4.5 for d in DIMENSIONS}, "differentiation": 3.0}, gates=gates), cfg)
    assert edge.gates["duplicate"] == "pass" and edge.verdict == "GO"


def test_gates_run_in_order_and_first_failure_wins(mk, cfg):
    prof = Profile(hours_per_week=1, weeks_available=1, team_size=1)
    bad = GateInputs(n_sources=1, n_platforms=1, est_hours=999, risk_blockers=["x"], duplicate_product="Y")
    assert compute_verdict(mk(4.5, profile=prof, gates=bad), cfg).verdict == "INSUFFICIENT_EVIDENCE"
    bad2 = bad.model_copy(update={"n_sources": 5, "n_platforms": 2})
    v = compute_verdict(mk(4.5, profile=prof, gates=bad2), cfg)
    assert v.verdict == "NO-GO" and v.gates == {
        "evidence": "pass",
        "feasibility": "fail",
        "risk": "skipped",
        "duplicate": "skipped",
    }
    bad3 = bad2.model_copy(update={"est_hours": 1})
    v = compute_verdict(mk(4.5, profile=prof, gates=bad3), cfg)
    assert v.gates["risk"] == "fail" and v.gates["duplicate"] == "skipped"


# ------------------------------------------------------------------ challenge


def obj(dim, n=1):
    return [Objection(dimension=dim, text="x") for _ in range(n)]


def test_accepted_objection_lowers_score_0_5_and_confidence_0_1(mk, cfg):
    v = compute_verdict(mk(4.0, conf=0.8, objections=obj("competition")), cfg)
    comp = next(s for s in v.scores if s.dimension == "competition")
    assert comp.score == 3.5 and comp.confidence == pytest.approx(0.7)
    assert v.adjustments and "Competition" in v.adjustments[0]


def test_penalty_is_capped_at_1_0_per_dimension_but_confidence_keeps_falling(mk, cfg):
    v = compute_verdict(mk(4.0, conf=0.8, objections=obj("risk", 3)), cfg)
    risk = next(s for s in v.scores if s.dimension == "risk")
    assert risk.score == 3.0 and risk.confidence == pytest.approx(0.5)


def test_challenge_can_flip_a_verdict(mk, cfg):
    base = {d: 3.5 for d in DIMENSIONS}  # exactly 70 -> GO
    assert compute_verdict(mk(base), cfg).verdict == "GO"
    assert compute_verdict(mk(base, objections=obj("demand_pain")), cfg).verdict == "PIVOT"


def test_score_never_goes_below_zero(mk, cfg):
    v = compute_verdict(mk({**{d: 4 for d in DIMENSIONS}, "risk": 0.3}, objections=obj("risk", 2)), cfg)
    assert next(s for s in v.scores if s.dimension == "risk").score == 0.0


# ------------------------------------------------------------------ sensitivity


def test_always_14_runs_and_weights_stay_at_100(mk, cfg):
    assert compute_verdict(mk(WORKED), cfg).sensitivity["runs"] == 14
    for goal, w in cfg.weights.items():
        for d in DIMENSIONS:
            for pct in (20, -20):
                assert sum(shift_weight(w, d, pct).values()) == pytest.approx(100), goal


def test_least_confident_score_is_the_one_moved(mk, cfg):
    v = compute_verdict(mk(WORKED, confs={"competition": 0.3}), cfg)
    assert v.sensitivity["least_confident"] == "competition"


def test_least_confident_plus_one_can_flip(mk, cfg):
    scores = {d: 3.4 for d in DIMENSIONS}  # 68 -> PIVOT; +1 on a score lifts it past 70
    v = compute_verdict(mk(scores, confs={"risk": 0.5}), cfg)
    assert v.verdict == "PIVOT" and v.stability == "BORDERLINE"
    assert any("least confident" in f["change"] for f in v.sensitivity["flips"])


def test_clear_cases_are_stable(mk, cfg):
    assert compute_verdict(mk(5.0), cfg).stability == "STABLE"
    assert compute_verdict(mk(0.5), cfg).stability == "STABLE"


# ------------------------------------------------------------------ determinism and config


def test_same_input_same_output(mk, cfg):
    a = compute_verdict(mk(WORKED), cfg).model_dump_json()
    b = compute_verdict(mk(WORKED), cfg).model_dump_json()
    assert a == b


def test_goal_changes_weights(mk, cfg):
    scores = {**{d: 3.0 for d in DIMENSIONS}, "feasibility": 5.0, "learning": 5.0}
    assert (
        compute_verdict(mk(scores, goal="course_project"), cfg).score
        > compute_verdict(mk(scores, goal="startup"), cfg).score
    )


def test_versions_recorded(mk, cfg):
    v = compute_verdict(mk(WORKED), cfg)
    assert v.versions["engine"] == "m11@v1" and v.versions["profile_weights"] == "w1"
    assert "competition@v1" in v.versions["rubrics"]


def test_whatif_does_not_mutate_the_original_request(mk, cfg):
    req = mk(WORKED)
    compute_whatif(req, {"competition": 5.0}, cfg)
    assert next(s for s in req.scores if s.dimension == "competition").score == 2.0 and req.version == 1


def test_whatif_with_smaller_scope_fixes_the_feasibility_gate(mk, cfg):
    prof = Profile(hours_per_week=10, weeks_available=2, team_size=1)
    req = mk(4.5, profile=prof, gates=GateInputs(n_sources=5, n_platforms=2, est_hours=200))
    assert compute_verdict(req, cfg).verdict == "NO-GO"
    assert compute_whatif(req, {"feasibility": 4.5}, cfg, est_hours=15).verdict == "GO"


def test_missing_effort_estimate_is_never_passed(mk, cfg):
    v = compute_verdict(mk(4.5, gates=GateInputs(n_sources=5, n_platforms=2)), cfg)
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and v.gates["feasibility"] == "skipped"
    assert v.missing and "effort" in v.missing[0]


def test_a_named_blocker_still_decides_when_effort_is_unknown(mk, cfg):
    v = compute_verdict(mk(4.5, gates=GateInputs(n_sources=5, n_platforms=2, risk_blockers=["illegal scraping"])), cfg)
    assert v.verdict == "NO-GO" and v.gates["risk"] == "fail" and v.gates["feasibility"] == "skipped"
