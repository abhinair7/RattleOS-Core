import json
from pathlib import Path

import pytest

from service.aws import yours

FLOW = json.loads((Path(__file__).parent.parent / "aws/approval.asl.json").read_text())


def follow(answers):
    """Walks the steps as AWS would. `answers` says what each task gives back, or an error."""
    at, way = FLOW["StartAt"], []
    while True:
        step = FLOW["States"][at]
        way.append(at)
        if step["Type"] == "Choice":
            at = step["Choices"][0]["Next"] if answers["Ask a person"] == {"yes": True} else step["Default"]
        elif step["Type"] in ("Succeed", "Fail"):
            return way
        elif isinstance(answers.get(at), Exception):
            at = step["Catch"][0]["Next"]
        elif step.get("End"):
            return way
        else:
            at = step["Next"]


def test_nothing_is_paid_without_a_yes():
    for word in ({"yes": False}, {}, TimeoutError()):
        assert "Pay" not in follow({"Ask a person": word})
    assert follow({"Ask a person": {"yes": True}}) == ["Ask a person", "Was it a yes?", "Pay", "Write it down"]


def test_what_fails_after_paying_is_taken_back_or_somebody_is_called():
    yes = {"Ask a person": {"yes": True}}
    assert follow({**yes, "Write it down": OSError()})[-2:] == ["Take it back", "Not done"]
    assert follow({**yes, "Pay": OSError()})[-2:] == ["Take it back", "Not done"]  # It may have been paid, and only the answer got lost.
    assert follow({**yes, "Pay": OSError(), "Take it back": OSError()})[-2:] == ["Call somebody", "Half done"]


def test_every_task_ends_and_leads_somewhere():
    for name, step in FLOW["States"].items():
        for to in [step.get("Next"), step.get("Default"), *(c["Next"] for c in step.get("Catch", []) + step.get("Choices", []))]:
            assert to is None or to in FLOW["States"], name
        if step["Type"] == "Task" and "lambda" in step["Resource"]:
            assert step["TimeoutSeconds"] and step["Catch"], name


def test_what_isnt_written_yet_fails_loudly():
    for part in (yours.ask, yours.pay, yours.write, yours.undo):
        with pytest.raises(NotImplementedError):
            part({}, None)
