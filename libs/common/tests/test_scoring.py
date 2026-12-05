from common.scoring import EvidenceLine, ScoreOutput, ScoreRequest, resolve_ids, to_dimension_score

ALLOWED = ["card_a1#c0", "card_a1#c2", "card_b2#c0"]


def test_bare_card_ids_map_to_their_retrieved_chunks():
    assert resolve_ids(["card_b2"], ALLOWED) == ["card_b2#c0"]
    assert resolve_ids(["card_a1"], ALLOWED) == ["card_a1#c0", "card_a1#c2"]
    assert resolve_ids(["[card_b2#c0]", "card_b2#c0"], ALLOWED) == ["card_b2#c0"]


def test_invented_ids_are_still_dropped():
    assert resolve_ids(["card_zz", "card_a1#c9", "zz"], ALLOWED) == []


def test_score_survives_a_missing_suffix_without_a_confidence_penalty():
    req = ScoreRequest(dimension="competition", rubric_version="competition@v2", idea="an idea here",
                       evidence=[EvidenceLine(evidence_id=i, quote="q") for i in ALLOWED])
    ds = to_dimension_score(ScoreOutput(score=5, confidence=0.9, evidence_ids=["card_b2"]), req, "m")
    assert (ds.score, ds.confidence, ds.evidence_ids) == (5, 0.9, ["card_b2#c0"])
    ds = to_dimension_score(ScoreOutput(score=5, confidence=0.9, evidence_ids=["card_b2", "card_zz"]), req, "m")
    assert ds.confidence == 0.9 * 0.8


def test_missing_prefix_is_accepted_and_feature_led_dimensions_get_the_hint():
    from common.scoring import system_prompt

    assert resolve_ids(["b2", "a1#c2"], ALLOWED) == ["card_b2#c0", "card_a1#c2"]
    assert "judged mainly from FEATURES" in system_prompt("feasibility", "feasibility@v1")
    assert "judged mainly from FEATURES" not in system_prompt("demand_pain", "demand_pain@v1")
