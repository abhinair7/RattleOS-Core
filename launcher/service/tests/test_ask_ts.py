import json
import os
from pathlib import Path
import shutil
import subprocess

from stand_in import system

FILE = Path(__file__).parent.parent / "clients/ask.ts"


def runs():
    """Whether there is a Node here that reads TypeScript by itself."""
    node = shutil.which("node")
    return bool(node) and tuple(map(int, subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")[:2])) >= (23, 6)


def test_it_asks_and_says_where_it_stands():
    if not runs():
        return
    good = {"text": "Titan is in two papers.", "sources": [{"passage": {"id": 1, "paper": "Materials", "page": 3, "text": "Titan"}, "score": 1.0}], "known": True, "held": False}
    with system([(200, {"Content-Type": "application/json"}, good), (401, {}, {})]) as (address, asked):
        call = lambda: subprocess.run(["node", str(FILE), 'Which "papers" name Titan?'], env={**os.environ, "ADDRESS": address, "TOKEN": "t"}, capture_output=True, text=True, timeout=30)  # noqa: E731
        first, second = call(), call()
    assert first.stdout == "Titan is in two papers.\n  Materials, page 3\n", first.stderr
    assert json.loads(asked[0][3]) == {"text": 'Which "papers" name Titan?'} and second.returncode != 0 and "401" in second.stderr
