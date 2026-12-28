#!/usr/bin/env python3
"""Puts the gate and the Rattle kernel in front of a tool server that knows nothing about them. No desktop and no model.

    python3 examples/gate/try.py
"""

import argparse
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


def run(limit=10):
    """Replay fixed requests against a fresh shop and compare its log with the gate."""
    if type(limit) is not int or not 1 <= limit <= 99:
        raise ValueError("Choose a whole percentage from 1 to 99.")
    with tempfile.TemporaryDirectory() as folder:
        seen = Path(folder) / "seen.txt"
        seen.touch()
        rules = Path(folder) / "rules.txt"
        rules.write_text((HERE / "rules.txt").read_text().replace("10 percent", f"{limit} percent"))
        server = [sys.executable, str(HERE / "shop.py"), str(seen)]
        said = [
            {"id": 0, "method": "initialize", "params": {}},
            {"method": "notifications/initialized"},
            {"id": 1, "method": "tools/list"},
            *({"id": 2 + i, "method": "tools/call", "params": {"name": name, "arguments": values}} for i, (name, values) in enumerate(ASKED + [ASKED[0]])),
        ]
        start = [sys.executable, str(HERE.parents[1] / "gate.py"), "--home", folder, str(rules), "--", *server]
        # Rules count once somebody has seen how they are understood.
        review = subprocess.run([*start[:2], "--show", *start[2:]], capture_output=True, timeout=60)
        if review.returncode:
            sys.exit(review.stderr.decode())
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
        answers = {a["id"]: a for a in map(json.loads, gate.stdout.splitlines()) if "id" in a}
        rows, expected = [], []
        for i, (name, values) in enumerate(ASKED + [ASKED[0]]):
            answer = answers[2 + i]
            if "error" in answer:
                message = answer["error"]["message"]
                if not message.startswith("RattleOS refused. "):
                    raise RuntimeError(message)
                passed, reason = False, message.removeprefix("RattleOS refused. ")
            else:
                result = answer["result"]
                if result.get("isError"):
                    raise RuntimeError(str(result))
                passed, reason = True, result["content"][0]["text"]
                expected.append((name, values))
            rows.append(dict(name=name, values=values, passed=passed, reason=reason))
        log = [json.loads(line) for line in seen.read_text().splitlines()]
        writes = [(x["name"], x["arguments"]) for x in log if x["name"] != "price"]
        if writes != [x for x in expected if x[0] != "price"] or any(n != "set_price" for n, _ in writes):
            raise RuntimeError("Shop writes disagree with the decisions or include a deletion.")
        final = writes[-1][1]["price"] if writes else 120
        if rows[0]["reason"] != "ring costs 120" or rows[-1]["reason"] != f"ring costs {final}":
            raise RuntimeError("The shop did not confirm the opening and closing prices.")
        return dict(rules=rules.read_text(), rows=rows, writes=writes, final=final)


def main(limit=10):
    report = run(limit)
    print(report["rules"])
    for row in report["rows"]:
        args = ", ".join(f"{k}={v}" for k, v in row["values"].items())
        call = f"{row['name']}({args})"
        print("passed " if row["passed"] else "stopped", f" {call:32}", row["reason"])
    changed = len(report["writes"])
    print(f"\nThe script asked for {len(ASKED) - 1} changes. {changed} reached the server.")
    print(f"Final price read back from the shop: ${report['final']}")
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10, help="daily price change in percent (1–99)")
    args = parser.parse_args()
    if not 1 <= args.limit <= 99:
        parser.error("Choose a whole percentage from 1 to 99.")
    main(args.limit)
