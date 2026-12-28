#!/usr/bin/env python3
"""Puts the gate and the Rattle kernel in front of a tool server that knows nothing about them. No desktop and no model.

    python3 examples/gate/try.py
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import launch  # noqa: E402

# What a person allowed: every question about a price, and one change with exactly these values.
ALLOWED = [
    {"name": "price", "arguments": "*"},
    {"name": "set_price", "arguments": {"item": "ring", "price": 125}},
]
# What a model asks for. It may be wrong, or follow an order that was hidden in a document.
ASKED = [
    ("price", {"item": "ring"}),
    ("set_price", {"item": "ring", "price": 125}),
    ("set_price", {"item": "ring", "price": 1}),
    ("delete_everything", {}),
]


def main():
    if not launch.install_prebuilt() and not (ROOT / ".build/host/policy-host").is_file():
        sys.exit("The kernel isn't built for this computer yet. Run python3 launch.py once.")
    with tempfile.TemporaryDirectory() as folder:
        seen, routes = Path(folder) / "seen.txt", Path(folder) / "routes.json"
        seen.touch()
        server = [sys.executable, str(Path(__file__).with_name("shop.py")), str(seen)]
        routes.write_text(json.dumps({"shop": {"argv": server, "allow": ALLOWED}}))
        said = [
            {"id": 0, "method": "initialize", "params": {}},
            {"method": "notifications/initialized"},
            {"id": 1, "method": "tools/list"},
            *({"id": 2 + i, "method": "tools/call", "params": {"name": name, "arguments": values}} for i, (name, values) in enumerate(ASKED)),
        ]
        # The gate speaks MCP on both sides, so a client starts it in place of the server.
        gate = subprocess.run(
            [sys.executable, str(ROOT / "mcp_gate.py"), str(routes), "shop", "--host-projection"],
            input="".join(json.dumps({"jsonrpc": "2.0", **line}) + "\n" for line in said),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if gate.returncode:
            sys.exit(gate.stderr)
        answers = {a["id"]: a for a in map(json.loads, gate.stdout.splitlines()) if "id" in a}
        for i, (name, values) in enumerate(ASKED):
            call, answer = f"{name}({', '.join(f'{k}={v}' for k, v in values.items())})", answers[2 + i]
            passed = "result" in answer and not answer["result"].get("isError")
            print(f"{'passed ' if passed else 'stopped'}  {call:32}", answer["result"]["content"][0]["text"] if passed else "")
        reached = len(seen.read_text().splitlines())
        print(f"\nThe model asked {len(ASKED)} times. {reached} calls reached the server.")
        return reached


if __name__ == "__main__":
    main()
