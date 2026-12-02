import pytest

from common.budget import OverBudget, RunBudget


def test_budget_from_config_matches_budgets_yaml():
    b = RunBudget.from_config()
    assert (b.max_tokens, b.max_pages, b.max_steps, b.max_cost_usd) == (60000, 40, 80, 0.05)


def test_exactly_at_the_cap_is_fine_over_it_raises():
    b = RunBudget(max_steps=3)
    b.spend(steps=3)
    b.check()
    b.spend(steps=1)
    with pytest.raises(OverBudget) as e:
        b.check()
    assert e.value.kind == "steps" and e.value.limit == 3


def test_cost_cap_and_extension_after_approval():
    b = RunBudget(max_cost_usd=0.05)
    b.spend(cost_usd=0.06)
    with pytest.raises(OverBudget):
        b.check()
    b.extend("cost_usd", 0.05)
    b.check()
    assert b.snapshot()["cost_usd"] == {"spent": 0.06, "limit": 0.1}
