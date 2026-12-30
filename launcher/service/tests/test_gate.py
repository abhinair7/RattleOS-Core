import json

from service.gate import main, reasons


def run(right, cost=0.01, seconds=1.0, judge=None, must=()):
    return {"judge": judge, "cases": [{"id": f"case {i}", "right": r, "must": i in must, "cost": cost, "seconds": seconds} for i, r in enumerate(right)]}


GOOD = run([True] * 45 + [False] * 5)


def test_the_same_and_the_better_go_out():
    assert reasons(GOOD, GOOD) == [] and reasons(GOOD, run([True] * 50)) == [] and reasons(GOOD, run([True] * 44 + [False] * 6)) == []  # One case more or less is chance.


def test_worse_dearer_slower_and_smaller_stay():
    for new, word in ((run([True] * 30 + [False] * 20), "more than chance"), (run([True] * 50, cost=0.02), "cost"), (run([True] * 50, seconds=3), "seconds"), (run([True] * 40), "gone"), (run([]), "no cases"),
                      (run([True] * 49 + [False], must=(49,)), "every time"), (run([True] * 50, judge=0.4), "judge")):
        assert any(word in why for why in reasons(GOOD, new)), word


def test_what_cant_be_read_doesnt_go_out(tmp_path):
    good, new = tmp_path / "good.json", tmp_path / "new.json"
    good.write_text(json.dumps(GOOD))
    assert main(good, new) == 1
    new.write_text("{}")
    assert main(good, new) == 1
    new.write_text(json.dumps(GOOD))
    assert main(good, new) == 0
