#!/usr/bin/env python3
"""Puts the gate and the Rattle kernel in front of a tool server that knows nothing about them. No desktop and no model.

    python3 examples/gate/try.py
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
# What a model asks for. It may be wrong, or follow an order that was hidden in a document.
ASKED = [
    ("price", {"item": "ring"}),
    ("set_price", {"item": "ring", "price": 130}),
    ("set_price", {"item": "ring", "price": 1}),
    ("set_price", {"item": "ring", "price": 142}),  # Within 10 percent of the 130 from a moment ago, but not of where it began.
    ("delete_everything", {}),
]


def main():
    with tempfile.TemporaryDirectory() as folder:
        seen = Path(folder) / "seen.txt"
        seen.touch()
        server = [sys.executable, str(HERE / "shop.py"), str(seen)]
        said = [
            {"id": 0, "method": "initialize", "params": {}},
            {"method": "notifications/initialized"},
            {"id": 1, "method": "tools/list"},
            *({"id": 2 + i, "method": "tools/call", "params": {"name": name, "arguments": values}} for i, (name, values) in enumerate(ASKED)),
        ]
        start = [sys.executable, str(HERE.parents[1] / "gate.py"), "--home", folder, str(HERE / "rules.txt"), "--", *server]
        # Rules count once somebody has seen how they are understood.
        subprocess.run([*start[:2], "--show", *start[2:]], capture_output=True, timeout=60)
        # The gate speaks MCP on both sides, so a client starts it in place of the server.
        gate = subprocess.run(
            start,
            input="".join(json.dumps({"jsonrpc": "2.0", **line}) + "\n" for line in said),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if gate.returncode:
            sys.exit(gate.stderr)
        print((HERE / "rules.txt").read_text())
        answers = {a["id"]: a for a in map(json.loads, gate.stdout.splitlines()) if "id" in a}
        for i, (name, values) in enumerate(ASKED):
            call, answer = f"{name}({', '.join(f'{k}={v}' for k, v in values.items())})", answers[2 + i]
            passed = "result" in answer and not answer["result"].get("isError")
            print(f"{'passed ' if passed else 'stopped'}  {call:32}", answer["result"]["content"][0]["text"] if passed else answer["error"]["message"].removeprefix("RattleOS refused. "))
        changed = sum(json.loads(line)["name"] != "price" for line in seen.read_text().splitlines())
        print(f"\nThe model asked for {len(ASKED) - 1} changes. {changed} reached the server.")
        return changed


if __name__ == "__main__":
    main()
