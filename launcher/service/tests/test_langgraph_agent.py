import json

import pytest
from pydantic import BaseModel

from service.flows.langgraph_agent import Claims, Steps, helper
from service.tools import Tool


class Order(BaseModel):
    order: int


LOOK, PAY, DONE = {"use": "look", "with": {"order": 7}}, {"plan": "pay it back", "use": "refund", "with": {"order": 7}}, {"done": "Paid back."}


class Graph:
    """Walks the steps as LangGraph would, with the same rule for the way and the same adding up. `build` itself needs LangGraph and isn't run here."""

    def __init__(self, folder, *moves, yes=True, **more):
        self.moves, self.told, self.paid, self.went = list(moves), [], [], []
        self.tools = [Tool("look", "Looks.", Order, lambda given: {"total": 50}), Tool("refund", "Pays.", Order, lambda given: self.paid.append(given.order) or {"receipt": 1}, changes=True)]
        self.steps = Steps(self.model, self.tools, Claims(folder / "claims.sqlite"), lambda move: yes, **more)

    def model(self, system, text):
        self.told.append(text)
        move = self.moves.pop(0) if len(self.moves) > 1 else self.moves[0]
        return move if isinstance(move, str) else json.dumps(move)

    def run(self, state=None, at="think"):
        state = state or {"job": "Pay order 7 back", "run": "r1"}
        while at != "end":
            self.went.append(at)
            new = getattr(self.steps, at)(state)
            state = {**state, **new, "steps": state.get("steps", []) + new.get("steps", [])}
            at = self.steps.way(state)
        return state


def test_a_change_goes_by_a_person_and_is_made_once(tmp_path):
    graph = Graph(tmp_path, LOOK, PAY, DONE)
    out = graph.run()
    assert (out["end"], out["said"], graph.paid) == ("done", "Paid back.", [7])
    assert graph.went == ["think", "act", "think", "approve", "act", "think"]
    no = Graph(tmp_path, PAY, {"done": "Nothing was paid."}, yes=False)
    assert no.run()["end"] == "done" and no.paid == [] and "A person said no." in no.told[-1]


def test_cut_off_after_paying_it_asks_instead_of_paying_again(tmp_path):
    graph = Graph(tmp_path, DONE)
    before = {"job": "Pay", "run": "r1", "steps": [], "move": {"tool": "refund", "given": {"order": 7}, "yes": True}}
    graph.steps.act(before)  # The computer went off before this came into the checkpoint, so LangGraph runs it again.
    out = graph.run(before, "act")
    assert out["end"] == "person" and "Did it happen?" in out["said"] and graph.paid == [7]


def test_it_learns_from_what_failed_and_stops_in_time(tmp_path):
    graph = Graph(tmp_path, "Sure!", {"use": "look", "with": {"order": "x"}}, LOOK, DONE)
    assert graph.run()["end"] == "done" and "one JSON object" in graph.told[1] and "order: " in graph.told[2]
    assert "Three steps in a row failed" in Graph(tmp_path, {"use": "delete_all"}).run()["said"]
    assert "limit after 5 steps" in Graph(tmp_path, LOOK, most=5).run()["said"]


def test_it_remembers_over_many_jobs_and_a_helper_only_reads(tmp_path):
    graph = Graph(tmp_path, DONE, facts=lambda: ["Refunds over 100 go to Ana."])
    graph.run()
    assert "Known: Refunds over 100 go to Ana." in graph.told[0]
    with pytest.raises(ValueError):
        helper("payer", "Pays", graph.model, graph.tools)


def test_a_dear_call_goes_by_a_person_too(tmp_path):
    graph = Graph(tmp_path, LOOK, {"done": "Too dear."}, yes=False)
    graph.steps.tools["look"] = Tool("look", "Looks.", Order, lambda given: graph.paid.append(given.order), dear=lambda given: "This takes about 40 hours." if given.order == 7 else "")
    assert graph.run()["end"] == "done" and graph.went == ["think", "approve", "think"] and graph.paid == []
    forged = {"job": "Look", "run": "r2", "steps": [], "move": {"tool": "look", "given": {"order": 7}, "why": ""}}  # What stands in the checkpoint doesn't count.
    assert graph.steps.way(forged) == "approve"
    with pytest.raises(ValueError):
        helper("reader", "Reads.", graph.model, [graph.steps.tools["look"]])
