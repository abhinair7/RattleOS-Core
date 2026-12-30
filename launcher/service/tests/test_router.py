from datetime import date

import pytest

from service.model import Silent
from service.router import Budget, Ladder, Spent, Tried, earns, pick


def test_the_cheapest_that_does_as_well_gets_the_work():
    small, large, weak = Tried("small", [True] * 47 + [False] * 3, 1), Tried("large", [True] * 48 + [False] * 2, 20), Tried("weak", [True] * 30 + [False] * 20, 0.1)
    assert pick([large, small, weak]).name == "small"
    assert pick([large, weak]).name == "large"
    assert pick([weak]) is None  # Then it's no work for a model.
    with pytest.raises(ValueError):
        pick([Tried("few", [True] * 5, 1)])


def test_an_agent_that_costs_more_than_it_brings_is_seen():
    assert round(earns(0.95, worth=4, harm=10, cost=0.02, person=0.5), 6) == 2.78
    assert earns(0.7, worth=4, harm=10, cost=0.02, person=0.5) < 0


def test_only_doubt_goes_to_the_dear_one_and_the_budget_holds():
    def silent(system, text):
        raise Silent("Nothing came.")

    budget = Budget({"mail": 10}, today=lambda: date(2026, 12, 30))
    ladder = Ladder("mail", [(lambda s, t: "?" if "hard" in t else "easy", 1), (lambda s, t: "thought about", 5)], lambda said: said != "?", budget)
    assert [ladder("", "one"), ladder("", "hard one")] == ["easy", "thought about"] and ladder.asked == [2, 1]
    with pytest.raises(Spent):
        for _ in range(5):
            ladder("", "one")
    assert budget.used == {("mail", date(2026, 12, 30)): 10}
    with pytest.raises(Spent):
        Ladder("nobody set a limit", [(silent, 1)], bool, budget)("", "")
    with pytest.raises(Silent):
        Ladder("mail", [(silent, 1)], bool, Budget({"mail": 10}))("", "")
