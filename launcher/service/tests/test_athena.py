import pytest

from service.pipelines.athena import ask


class Fake:
    def __init__(self, states):
        self.states, self.given, self.stopped = iter(states), None, False

    def start_query_execution(self, **given):
        self.given = given
        return {"QueryExecutionId": "1"}

    def get_query_execution(self, QueryExecutionId):
        return {"QueryExecution": {"Status": {"State": next(self.states), "StateChangeReason": "no such table"}}}

    def stop_query_execution(self, QueryExecutionId):
        self.stopped = True

    def get_paginator(self, name):
        rows = lambda *lines: {"ResultSet": {"Rows": [{"Data": [{"VarCharValue": c} if c else {} for c in line]} for line in lines]}}  # noqa: E731
        return type("P", (), {"paginate": lambda self, **k: [rows(("shop", "total"), ("north", "5")), rows(("south", ""))]})()


def test_an_answer_over_two_pages_and_words_apart_from_the_text():
    fake = Fake(["QUEUED", "RUNNING", "SUCCEEDED"])
    assert ask(fake, "SELECT shop, total FROM sales WHERE day = ?", ["2026-12-30"], "db", "team", wait=lambda s: None) == [{"shop": "north", "total": "5"}, {"shop": "south", "total": ""}]
    assert fake.given["ExecutionParameters"] == ["2026-12-30"] and "2026" not in fake.given["QueryString"]


def test_it_stops_and_it_says_why():
    fake = Fake(["RUNNING"] * 99)
    with pytest.raises(TimeoutError):
        ask(fake, "SELECT 1", [], "db", "team", seconds=5, wait=lambda s: None)
    assert fake.stopped
    with pytest.raises(RuntimeError, match="no such table"):
        ask(Fake(["FAILED"]), "SELECT 1", [], "db", "team", wait=lambda s: None)
