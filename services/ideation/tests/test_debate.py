import pytest

from common.trace import Tracer
from src.debate import discover, is_renamed_copy, jaccard
from src.models import DiscoverRequest
from tests.conftest import idea


def req(profile, **kw):
    return DiscoverRequest(profile=profile, run_id="run_t", n_ideas=kw.pop("n_ideas", 1), **kw)


def fatal(i=0, ids=("card_p1#c0",)):
    return {
        "objections": [
            {
                "idea": i,
                "dimension": "differentiation",
                "text": "LogLens already explains CI logs.",
                "evidence_ids": list(ids),
                "fatal": True,
            }
        ]
    }


async def test_happy_path_idea_cites_gap_evidence_and_has_missing_features(fakes, deps, profile):
    r = await discover(req(profile), *deps)
    assert [i.title for i in r.ideas] == ["CI Explainer"] and r.rounds == 1
    i = r.ideas[0]
    assert i.gap_evidence_ids == ["card_c1#c0"] and i.missing_features[0].feature == "plain English summaries"
    assert r.prompt_versions == {"ideator": "ideator@v1", "gap_analyst": "gap_analyst@v1", "skeptic": "skeptic@v1"}


async def test_idea_without_gap_evidence_is_dropped(fakes, deps, profile):
    fakes.ideator = [{"ideas": [idea("Invented", ids=["card_zzz#c9"])]}]
    r = await discover(req(profile, max_rounds=1), *deps)
    assert r.ideas == [] and r.dropped[0].kind == "no_gap_evidence"


async def test_idea_that_ignores_the_students_hours_is_dropped(fakes, deps, profile):
    fakes.ideator = [{"ideas": [idea("Huge", hours=5000)]}]  # profile has 120 hours
    r = await discover(req(profile, max_rounds=1), *deps)
    assert r.ideas == [] and r.dropped[0].kind == "too_big" and "120" in r.dropped[0].reason


async def test_renamed_copy_of_a_kb_product_is_dropped(fakes, deps, profile):
    fakes.ideator = [{"ideas": [idea("LogLens")]}]
    r = await discover(req(profile, max_rounds=1), *deps)
    assert r.ideas == [] and r.dropped[0].kind == "renamed_copy" and "LogLens" in r.dropped[0].reason


def test_renamed_copy_matching():
    prods = [{"name": "Build Buddy Pro"}]
    assert is_renamed_copy("build buddy pro", prods) == "Build Buddy Pro"
    assert is_renamed_copy("Build Buddy", prods) is None  # 2 of 3 words: not 80%
    assert jaccard("a b c d e", "a b c d f") == pytest.approx(4 / 6)


async def test_idea_defeated_with_accepted_evidence_backed_objection_is_dropped_and_logged(fakes, deps, profile):
    fakes.skeptic = [fatal()]
    r = await discover(req(profile, max_rounds=1), *deps)
    assert r.ideas == []
    d = r.dropped[0]
    assert d.kind == "defeated" and d.evidence_ids == ["card_p1#c0"] and d.objection["dimension"] == "differentiation"


async def test_objection_the_critic_rejects_does_not_drop_the_idea(fakes, deps, profile):
    fakes.skeptic, fakes.accept = [fatal()], False
    r = await discover(req(profile, max_rounds=1), *deps)
    assert [i.title for i in r.ideas] == ["CI Explainer"] and r.dropped == []


async def test_objection_with_invented_evidence_is_discarded_before_the_critic(fakes, deps, profile):
    fakes.skeptic = [fatal(ids=("card_zzz#c9",))]
    r = await discover(req(profile, max_rounds=1), *deps)
    assert len(r.ideas) == 1 and r.dropped == []


async def test_critic_unreachable_fails_closed_nothing_is_defeated(fakes, deps, profile):
    fakes.skeptic, fakes.critic_down = [fatal()], True
    r = await discover(req(profile, max_rounds=1), *deps)
    assert len(r.ideas) == 1  # an unchecked objection is never accepted


async def test_non_fatal_accepted_objection_is_carried_forward_for_m11(fakes, deps, profile):
    fakes.skeptic = [
        {
            "objections": [
                {
                    "idea": 0,
                    "dimension": "competition",
                    "text": "Several similar tools exist.",
                    "evidence_ids": ["card_p1#c0"],
                    "fatal": False,
                }
            ]
        }
    ]
    r = await discover(req(profile, max_rounds=1), *deps)
    assert r.ideas[0].objections[0]["dimension"] == "competition" and r.dropped == []


async def test_debate_never_exceeds_three_rounds(fakes, deps, profile):
    # every round the ideator proposes a new idea and the skeptic defeats it: the loop must still stop at 3
    fakes.ideator = [{"ideas": [idea(f"Idea number {n}", text=f"Distinct text {n} " * 4)]} for n in range(10)]
    fakes.skeptic = [fatal()]
    r = await discover(req(profile, max_rounds=3), *deps)
    assert r.rounds == 3 and fakes.count("ideator") == 3 and fakes.count("skeptic") == 3
    assert len([d for d in r.dropped if d.kind == "defeated"]) == 3


async def test_max_rounds_above_three_is_rejected_by_the_schema(profile):
    with pytest.raises(ValueError):
        DiscoverRequest(profile=profile, max_rounds=4)


async def test_round_two_replaces_the_defeated_idea(fakes, deps, profile):
    fakes.ideator = [
        {"ideas": [idea("First try")]},
        {
            "ideas": [
                idea("Second try", ids=["card_c2#c0"], text="Log search with plain English summaries for students.")
            ]
        },
    ]
    fakes.skeptic = [fatal(), {"objections": []}]
    r = await discover(req(profile, max_rounds=3), *deps)
    assert [i.title for i in r.ideas] == ["Second try"] and r.rounds == 2
    assert [d.title for d in r.dropped] == ["First try"]
    assert r.ideas[0].rounds_survived == 1


async def test_invalid_json_from_the_ideator_gives_no_ideas_not_a_crash(fakes, deps, profile):
    fakes.raw["ideator"] = "I think you should build an app!"
    r = await discover(req(profile, max_rounds=1), *deps)
    assert r.ideas == [] and fakes.count("ideator") == 2  # first try + one retry


async def test_budget_exceeded_stops_the_debate_for_m3_to_handle(fakes, deps, profile, monkeypatch):
    from common.llm import BudgetExceeded, LLMClient

    async def over(self, *a, **k):
        raise BudgetExceeded("cost_usd", 0.06, 0.05)

    monkeypatch.setattr(LLMClient, "chat", over)
    with pytest.raises(BudgetExceeded):
        await discover(req(profile), *deps)


async def test_gap_evidence_is_wrapped_as_data_in_the_ideator_prompt(fakes, deps, profile):
    await discover(req(profile, max_rounds=1), *deps)
    body = next(b for a, b in fakes.calls if a == "ideator")
    user = body["messages"][-1]["content"]
    assert "<<DATA" in user and "CI logs are unreadable" in user


async def test_niche_narrowing_keeps_only_gaps_in_matching_niches(fakes, deps, profile):
    await discover(req(profile, max_rounds=1), *deps)
    user = next(b for a, b in fakes.calls if a == "ideator")["messages"][-1]["content"]
    assert "CI logs are unreadable" in user and "Thesis deadline" not in user  # niche n1 matched, n2 did not


async def test_every_step_is_traced(fakes, deps, profile):
    sink: list[dict] = []
    await discover(req(profile, max_rounds=1), *deps, Tracer("run_t", "", sink))
    assert {"ideation", "ideator", "gap_analyst", "skeptic"} <= {r["agent"] for r in sink}
