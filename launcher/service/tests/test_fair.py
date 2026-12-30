from service.fair import between, exact, swapped, why


def test_the_chance_is_exact():
    assert round(exact(3, 4, 1, 4), 6) == 0.485714  # The tea test of 1935, both sides.
    assert exact(5, 10, 5, 10) == 1


def test_a_group_that_is_treated_differently_is_found_and_a_small_one_isnt_judged():
    cases = [{"town": t, "ok": i < n} for t, n, of in (("north", 80, 100), ("south", 50, 100), ("east", 66, 100), ("west", 0, 5)) for i in range(of)]
    said = {line["group"]: line for line in between(cases, "town", lambda c: c["ok"])}
    assert (said["north"]["say"], said["south"]["say"], said["east"]["say"], said["west"]["say"]) == ("treated differently", "treated differently", "no difference found", "too few cases to say")
    assert said["south"]["rate"] == 0.5 and "chance" not in said["west"]
    assert between([{"town": "north", "ok": True}], "town", lambda c: c["ok"])[0]["say"] == "too few cases to say"


def test_only_the_name_changed_and_the_answer_too():
    unfair, fair = lambda c: c["income"] > (50 if c["name"] == "Ana" else 40), lambda c: c["income"] > 40
    cases = [{"name": "Ana", "income": i} for i in (30, 45, 60)]
    assert [c["income"] for c, _ in swapped(unfair, cases, "name", ["Ana", "Tom"])] == [45] and swapped(fair, cases, "name", ["Ana", "Tom"]) == []


def test_a_decision_says_what_it_hung_on():
    others = [{"income": i, "years": 1, "name": "x"} for i in (10, 20, 90, 30)]
    assert why(lambda c: c["income"] > 40, {"income": 70, "years": 9, "name": "y"}, others) == [("income", 0.75)]
