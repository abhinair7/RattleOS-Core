import json

from service import load
from stand_in import system


def test_the_first_word_is_timed():
    piece = lambda t: b"data: " + json.dumps({"choices": [{"delta": {"content": t}}]}).encode() + b"\n\n"  # noqa: E731
    with system(lambda n: (200, {}, piece("a") + piece("b") + b"data: [DONE]\n\n")) as (address, asked):
        got = load.load(address, "m", 4, 2)
        assert len(asked) == 8 and 0 < got["first, half"] <= got["first, 95 of 100"] and got["pieces a second, all"] > 0
        assert len({a[3] for a in asked}) == 8
