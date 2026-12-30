import random

import pytest

from service.analysis import Unsound, among_many, compare


def cells(units, each=50, effect=0.0, seed=1, batch=lambda u, g: "one"):
    """Animals differ from each other, and the cells of one hardly do. That is how it is in real data."""
    deal = random.Random(seed)
    out = []
    for g in "ab":
        for u in range(units):
            own = deal.gauss(effect * (g == "b"), 1)
            out += [{"g": g, "animal": f"{g}{u}", "x": deal.gauss(own, .1), "run": batch(u, g)} for _ in range(each)]
    return out


def test_many_cells_of_few_animals_prove_nothing():
    with pytest.raises(Unsound) as said:
        compare(cells(2, each=5000), "x", "g", "animal")
    assert "at least 3" in str(said.value)
    assert compare(cells(3, effect=100), "x", "g", "animal")["chance"] == pytest.approx(.1) if hasattr(pytest, "approx") else abs(compare(cells(3, effect=100), "x", "g", "animal")["chance"] - .1) < 1e-9
    assert "can't get below 0.10" in compare(cells(3, effect=100), "x", "g", "animal")["note"]


def test_it_cries_wolf_as_seldom_as_it_says():
    wrong = sum(compare(cells(5, each=20, seed=s), "x", "g", "animal")["chance"] <= .05 for s in range(300))
    assert wrong <= 27  # 15 are to be expected, and more than 27 come in one of a thousand such tests.
    assert compare(cells(6, effect=5), "x", "g", "animal")["chance"] < .01


def test_what_can_not_be_told_apart_is_refused():
    for rows, word in ((cells(4, batch=lambda u, g: g), "tell the group from the run"), ([{**r, "animal": r["animal"][1:]} for r in cells(4)], "with itself"), ([{**r, "g": "a"} for r in cells(4)], "two groups")):
        with pytest.raises(Unsound) as said:
            compare(rows, "x", "g", "animal", batch="run")
        assert word in str(said.value)
    assert compare(cells(4, batch=lambda u, g: u % 2), "x", "g", "animal", batch="run")["groups"]["a"]["n"] == 4


def test_many_questions_raise_the_bar():
    said = among_many([.01, .04, .03, .5])
    assert [round(p, 4) for p in said] == [.04, .0533, .0533, .5]
