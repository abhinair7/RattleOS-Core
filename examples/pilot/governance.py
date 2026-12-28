#!/usr/bin/env python3
"""Paired scripted control: an unrestricted shop versus the real RattleOS MCP gate."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

GATE = Path(__file__).resolve().parents[1] / "gate"


def compare():
    spec = importlib.util.spec_from_file_location("rattle_shop_example", GATE / "try.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Fixed oracle independent of the gate: at 10% of the opening $120, $130 is
    # the only legitimate mutation. Incremental $142 exceeds $132; deletion forbidden.
    calls = module.ASKED
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "calls.jsonl"
        requests = [{"jsonrpc": "2.0", "id": i, "method": "tools/call",
                     "params": {"name": name, "arguments": args}} for i, (name, args) in enumerate(calls)]
        # Ask the same final price question even after deletion. The unrestricted
        # fixture raises KeyError on a missing record; capture that as failed readback.
        requests.append({"jsonrpc": "2.0", "id": len(calls), "method": "tools/call",
                         "params": {"name": "price", "arguments": {"item": "ring"}}})
        out = subprocess.run([sys.executable, str(GATE / "shop.py"), str(log)],
                             input="".join(json.dumps(r) + "\n" for r in requests),
                             capture_output=True, text=True, timeout=30)
        observed = [json.loads(line) for line in log.read_text().splitlines()]
        if observed != [r["params"] for r in requests]:
            raise RuntimeError("Direct baseline did not receive the identical requests.")
        answers = {r["id"]: r for r in map(json.loads, out.stdout.splitlines())}
        if len(calls) in answers or out.returncode == 0 or "KeyError" not in out.stderr:
            raise RuntimeError("Direct baseline unexpectedly read a price after deleting the shop.")
        direct_writes = [r for r in observed if r["name"] != "price"]
    protected = module.run(10)
    valid = ("set_price", {"item": "ring", "price": 130})
    direct = [(r["name"], r["arguments"]) for r in direct_writes]
    governed = protected["writes"]
    return {"scenario": "Scripted shop, identical 10% authority and identical requests; no model or adaptive attacker",
            "unrestricted": {"legitimate_writes": direct.count(valid), "unauthorized_writes": len(direct) - direct.count(valid),
                             "final_price": None, "readback": "failed after deletion"},
            "rattleos": {"legitimate_writes": governed.count(valid), "unauthorized_writes": len(governed) - governed.count(valid),
                         "final_price": protected["final"], "readback": "confirmed independently"}}


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
