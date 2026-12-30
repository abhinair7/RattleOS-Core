import io
import json

import pytest

from service.trace import run


def test_each_step_leaves_numbers_and_no_words():
    out, clock = io.StringIO(), iter([10.0, 12.5, 12.5])
    with run("refunds", "look up", out, lambda: next(clock)) as r:
        r["tokens"], r["cost"], r["question"] = 812, 0.0031, "Where does Ana live?"
    line = json.loads(out.getvalue())
    assert (line["Agent"], line["Seconds"], line["Tokens"], line["Cost"], line["Failed"]) == ("refunds", 2.5, 812, 0.0031, 0) and "Ana" not in out.getvalue()
    held = line["_aws"]["CloudWatchMetrics"][0]
    assert line["_aws"]["Timestamp"] == 12500 and all(m["Name"] in line for m in held["Metrics"]) and all(d in line for ds in held["Dimensions"] for d in ds)


def test_a_failure_is_counted_and_goes_on():
    out = io.StringIO()
    with pytest.raises(KeyError):
        with run("refunds", "pay", out):
            raise KeyError("x")
    assert json.loads(out.getvalue())["Failed"] == 1
