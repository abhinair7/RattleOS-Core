import json

from pydantic import BaseModel, Field, ValidationError
import pytest

from service.tools import Desk, Tool


class Refund(BaseModel):
    order: int = Field(ge=1)
    amount: float = Field(gt=0, le=500)


def desk(tmp_path, done):
    d = Desk(trail=tmp_path / "log" / "trail.jsonl")
    d.add(Tool("refund", "Pays money back. Not for exchanges.", Refund, lambda r: done.append((r.order, r.amount)) or "paid", changes=True))
    d.add(Tool("look", "Looks an order up.", Refund, lambda r: r.order))
    return d


def test_a_change_waits_for_a_person_and_counts_once(tmp_path):
    done = []
    d = desk(tmp_path, done)
    ticket = d.call("refund", {"order": 7, "amount": 20}).ticket
    assert done == []
    assert d.decide(ticket, True, "Ana") == "paid" and done == [(7, 20.0)]
    with pytest.raises(KeyError):
        d.decide(ticket, True, "Ana")
    assert done == [(7, 20.0)]


def test_a_no_changes_nothing(tmp_path):
    done = []
    d = desk(tmp_path, done)
    assert d.decide(d.call("refund", {"order": 7, "amount": 20}).ticket, False, "Ana") is None
    assert done == []


def test_wrong_input_never_runs(tmp_path):
    done = []
    d = desk(tmp_path, done)
    for given in ({"order": 7, "amount": 501}, {"order": 0, "amount": 5}, {"order": "x"}):
        with pytest.raises(ValidationError):
            d.call("refund", given)
    assert done == [] and not d.waiting


def test_the_trail_names_who_and_what(tmp_path):
    d = desk(tmp_path, [])
    assert d.call("look", {"order": 3, "amount": 1}) == 3
    d.decide(d.call("refund", {"order": 7, "amount": 20}, who="helper").ticket, True, "Ana")
    lines = [json.loads(line) for line in d.trail.read_text().splitlines()]
    assert [(x["what"], x["who"]) for x in lines] == [("read", "agent"), ("asked", "helper"), ("allowed", "Ana")]
