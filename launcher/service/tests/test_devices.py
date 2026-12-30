import csv

import pytest

from service.devices import Step, Stopped, run


class Carrier:
    def __init__(self, bad=()):
        self.active, self.seen, self.calls, self.bad = set(), set(), [], set(bad)

    def activate(self, device):
        self.calls.append(device)
        if device in self.bad:
            raise TimeoutError("no answer")
        self.active.add(device)

    def steps(self):
        return [Step("Activate SIM", self.active.__contains__, self.activate), Step("First contact", self.seen.__contains__, self.seen.add)]


def fleet(n):
    return {f"D{i}": {"carrier": "A" if i % 2 else "B"} for i in range(n)}


def test_a_batch_that_broke_off_goes_on_and_activates_nothing_twice(tmp_path):
    carrier = Carrier(bad=["D3"])
    assert run(fleet(30), carrier.steps(), tmp_path / "log.csv") == {"D3": "Activate SIM failed: TimeoutError: no answer"}
    carrier.bad = set()
    assert run(fleet(30), carrier.steps(), tmp_path / "log.csv") == {} and carrier.seen == set(fleet(30))
    assert carrier.calls.count("D3") == 2 and all(carrier.calls.count(d) == 1 for d in fleet(30) if d != "D3")
    rows = list(csv.DictReader((tmp_path / "log.csv").open()))
    assert rows[0]["carrier"] == "B" and sum(r["result"] != "ok" for r in rows) == 1 and len(rows) == 1 + 2 * 30


def test_too_many_failures_keep_the_rest_in_their_boxes(tmp_path):
    carrier = Carrier(bad=["D1", "D2", "D3"])
    with pytest.raises(Stopped, match="3 of the first 20 failed"):
        run(fleet(500), carrier.steps(), tmp_path / "log.csv")
    assert len(carrier.calls) == 20


def test_a_yes_that_changes_nothing_isnt_believed(tmp_path):
    steps = [Step("Activate SIM", lambda device: False, lambda device: None)]
    assert "nothing changed" in run(fleet(1), steps, tmp_path / "log.csv")["D0"]
