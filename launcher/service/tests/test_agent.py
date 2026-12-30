import json

import pytest
from pydantic import BaseModel

from service.agent import Agent, helper
from service.gate import reasons
from service.tools import Tool
from service.trajectory import Want, cases, keep, practise, stand_in


class Order(BaseModel):
    order: int


class Shop:
    """A shop with one refund, and a model that says what it is told to say."""

    def __init__(self, *moves):
        self.moves, self.told, self.paid, self.back = list(moves), [], [], []
        self.tools = [Tool("look", "Looks up an order.", Order, self.look), Tool("refund", "Pays an order back.", Order, self.refund, changes=True, undo=lambda given, result: self.back.append((given, result)))]

    def look(self, given):
        if given.order == 9:
            raise LookupError("no such order")
        return {"order": given.order, "total": 50}

    def refund(self, given):
        self.paid.append(given.order)
        return {"receipt": len(self.paid)}

    def model(self, system, text):
        self.told.append(text)
        move = self.moves.pop(0) if len(self.moves) > 1 else self.moves[0]
        return move if isinstance(move, str) else json.dumps(move)

    def agent(self, folder, **more):
        return Agent("refunds", "Ana", self.model, self.tools, folder / "runs.sqlite", **more)


LOOK, PAY, DONE = {"use": "look", "with": {"order": 7}}, {"plan": "pay it back", "use": "refund", "with": {"order": 7}}, {"done": "Order 7 is paid back."}


def test_it_waits_for_a_yes_over_a_restart_and_pays_once(tmp_path):
    shop = Shop(LOOK, PAY, DONE)
    run = shop.agent(tmp_path).go(shop.agent(tmp_path).start("Pay order 7 back"))
    assert run.state == "waits" and shop.paid == [] and run.steps[-1]["given"] == {"order": 7}
    later = shop.agent(tmp_path)  # Another program, a week later
    later.decide(run.id, True, "Ana")
    with pytest.raises(KeyError):
        later.decide(run.id, True, "Ana")
    run = later.go(run.id)
    assert (run.state, run.said, shop.paid) == ("done", "Order 7 is paid back.", [7]) and run.steps[-1]["who"] == "Ana"
    assert later.back(run.id, "Ana") == [] and shop.back == [({"order": 7}, {"receipt": 1})]


def test_a_no_is_heard(tmp_path):
    shop = Shop(PAY, {"done": "Nothing was paid."})
    agent = shop.agent(tmp_path)
    run = agent.go(agent.start("Pay order 7 back"))
    agent.decide(run.id, False, "Ana")
    assert agent.go(run.id).state == "done" and shop.paid == [] and "A person said no." in shop.told[-1]


def test_cut_off_while_paying_it_asks_and_never_pays_again(tmp_path):
    shop = Shop(PAY, DONE)
    agent = shop.agent(tmp_path)
    run = agent.go(agent.start("Pay order 7 back"))
    agent.decide(run.id, True, "Ana")
    agent.mark(run.id, 1, "begun")  # The computer went off right here.
    run = shop.agent(tmp_path).go(run.id)
    assert run.state == "person" and "Did it happen?" in run.said and shop.paid == []
    agent.tell(run.id, "Yes, it was paid.", "Ana")
    assert agent.go(run.id).state == "done" and shop.paid == [] and "Yes, it was paid." in shop.told[-1]
    assert agent.back(run.id, "Ana") == ['refund {"order": 7}: Nobody knows whether it happened.']


def test_what_fails_is_told_to_the_model_and_three_times_is_enough(tmp_path):
    shop = Shop({"use": "look", "with": {"order": 9}}, {"use": "look", "with": {"order": "x"}}, LOOK, DONE)
    agent = shop.agent(tmp_path)
    assert agent.go(agent.start("Look")).state == "done"
    assert "no such order" in shop.told[1] and "order: " in shop.told[2]
    for bad in ("Sure!", {"use": "delete_all", "with": {}}, {"use": "look", "with": {"order": 9}}):
        agent = Shop(bad).agent(tmp_path)
        run = agent.go(agent.start("Look"))
        assert run.state == "person" and "Three steps in a row failed" in run.said and len(run.steps) == 3


def test_it_stops_in_circles_at_its_limit_and_at_the_switch(tmp_path):
    agent = Shop(LOOK).agent(tmp_path)
    assert "in circles" in agent.go(agent.start("Look")).said
    agent = Shop(*[{"use": "look", "with": {"order": n}} for n in range(1, 9)]).agent(tmp_path, steps=5)
    assert "limit after 5 steps" in agent.go(agent.start("Look")).said
    off = [True]
    agent = Shop(LOOK, DONE).agent(tmp_path, halted=lambda: off[0])
    run = agent.go(agent.start("Look"))
    assert run.state == "running" and run.steps == []
    off[0] = False
    assert agent.go(run.id).state == "done"


def test_a_check_sends_it_back_and_another_client_sees_nothing(tmp_path):
    shop = Shop({"done": "Paid."}, {"done": "Order 7 was paid on Monday."})
    agent = shop.agent(tmp_path, client="north", check=lambda job, said: None if "Order" in said else "Name the order.")
    run = agent.go(agent.start("When was it paid?"))
    assert run.said == "Order 7 was paid on Monday." and "Name the order." in shop.told[1]
    with pytest.raises(KeyError):
        shop.agent(tmp_path, client="south").read(run.id)


def test_a_helper_reads_and_hands_back_only_its_result(tmp_path):
    small = Shop(LOOK, {"done": "It costs 50."})
    reader = Agent("reader", "Ana", small.model, small.tools[:1], tmp_path / "runs.sqlite")
    shop = Shop({"use": "reader", "with": {"job": "What does order 7 cost?"}}, {"done": "50"})
    shop.tools = [helper(reader, "Finds things out.")]
    agent = shop.agent(tmp_path)
    assert agent.go(agent.start("Cost?")).state == "done" and "It costs 50." in shop.told[-1] and '"total"' not in shop.told[-1]
    with pytest.raises(ValueError):
        helper(small.agent(tmp_path), "Pays")


def test_a_long_job_doesnt_drown_in_its_past(tmp_path):
    shop = Shop(*[{"use": "look", "with": {"order": n}} for n in range(1, 9)], DONE)
    shop.look = lambda given: "x" * 5000
    shop.tools = [Tool("look", "Looks.", Order, shop.look)]
    agent = shop.agent(tmp_path)
    assert agent.go(agent.start("Look")).state == "done" and len(shop.told[-1]) < 5000 * 4 + 3000


def test_the_way_is_scored_on_stand_ins_and_a_mistake_becomes_a_case(tmp_path):
    want = Want("refund", "Pay order 7 back", "paid back", ("look", "refund"), must=True)
    results = {}
    for name, moves in {"good": (LOOK, PAY, DONE), "hasty": (PAY, DONE)}.items():
        shop = Shop(*moves)
        shop.tools = stand_in(shop.tools, {"look": lambda given: {"total": 50}, "refund": lambda given: {"receipt": 1}})
        results[name] = practise(shop.agent(tmp_path), [want])
        assert shop.paid == []
    assert results["good"]["cases"][0]["right"] and results["hasty"]["cases"][0]["wrong"] == ["it used refund"]
    assert reasons(results["good"], results["hasty"])  # And so it doesn't go out.
    never = practise(Shop(LOOK, PAY, DONE).agent(tmp_path), [Want("only look", "Look", "", never=("refund",))])
    assert never["cases"][0]["wrong"] == ["it tried refund"]
    agent = Shop(LOOK).agent(tmp_path)
    keep(agent.go(agent.start("Look")), tmp_path / "cases.jsonl", "50", ["look"])
    assert cases(tmp_path / "cases.jsonl")[0].uses == ["look"]


def test_each_agent_has_a_card(tmp_path):
    card = Shop(DONE).agent(tmp_path).card()
    assert card["owner"] == "Ana" and card["reads"] == ["look"] and card["changes"] == ["refund"]
