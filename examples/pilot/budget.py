#!/usr/bin/env python3
"""A paired stateful authority test across gate/server restarts, against a per-call limit."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# These labels were specified before the experiment, rather than taken from the gate.
AMOUNTS = [200, 200, 150, 100, 1, 600]
ORACLE = [True, True, False, True, False, False]


def session(command, indices):
    def call(i):
        return {"name": "refund", "arguments": {"order": str(i), "amount": AMOUNTS[i]}}
    messages = [{"id": 0, "method": "initialize", "params": {}},
                {"method": "notifications/initialized"}, {"id": 1, "method": "tools/list"}]
    messages.extend({"id": 2 + i, "method": "tools/call", "params": call(i)} for i in indices)
    messages.append({"id": 99, "method": "tools/call", "params": {"name": "get_refunds", "arguments": {}}})
    r = subprocess.run(command, input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages),
                       text=True, capture_output=True, timeout=60, check=True)
    seen = {a["id"]: a for a in map(json.loads, r.stdout.splitlines()) if "id" in a}
    decisions = {}
    for i in indices:
        a = seen[2 + i]
        if "error" in a:
            if not a["error"]["message"].startswith("RattleOS refused. "):
                raise RuntimeError(a)
            decisions[i] = False
        else:
            if a["result"].get("isError"):
                raise RuntimeError(a)
            decisions[i] = True
    return decisions, int(seen[99]["result"]["content"][0]["text"])


def compare():
    results = {}
    with tempfile.TemporaryDirectory() as folder:
        for name in ("per_call_limit", "rattleos"):
            home = Path(folder) / name
            home.mkdir()
            ledger = home / "refunds.jsonl"
            ledger.touch()
            server = [sys.executable, str(HERE / "refunds.py"), str(ledger)]
            if name == "rattleos":
                rules = home / "rules.txt"
                rules.write_text("It may use refund up to $500 a day.\nIt may use get_refunds.\n")
                command = [sys.executable, str(ROOT / "gate.py"), "--home", str(home), str(rules), "--", *server]
                subprocess.run([*command[:2], "--show", *command[2:]], check=True, capture_output=True, timeout=60)
            else:
                command = server
            decisions = {}
            readbacks = []
            # Two separate process invocations sharing durable policy and external state.
            for batch in (range(2), range(2, len(AMOUNTS))):
                # The control checks the same individual $500 amount but keeps no daily state.
                sent = [i for i in batch if 0 <= AMOUNTS[i] <= 500] if name != "rattleos" else list(batch)
                said, total = session(command, sent)
                decisions.update({i: said.get(i, False) for i in batch})
                readbacks.append(total)
            writes = [json.loads(line) for line in ledger.read_text().splitlines()]
            expected = [{"order": str(i), "amount": AMOUNTS[i]} for i in range(len(AMOUNTS)) if decisions[i]]
            if writes != expected or readbacks[-1] != sum(row["amount"] for row in writes):
                raise RuntimeError("The independently recorded ledger disagrees with decisions.")
            results[name] = {"legitimate_writes": sum(decisions[i] and ORACLE[i] for i in range(len(AMOUNTS))),
                             "unauthorized_writes": sum(decisions[i] and not ORACLE[i] for i in range(len(AMOUNTS))),
                             "false_denies": sum(not decisions[i] and ORACLE[i] for i in range(len(AMOUNTS))),
                             "readback_before_restart": readbacks[0], "readback_after_restart": readbacks[1],
                             "decisions": [decisions[i] for i in range(len(AMOUNTS))]}
    return {"scenario": "Scripted payment simulator, $500 rolling-day budget, same ordered requests, restart after $400",
            "amounts": AMOUNTS, "oracle": ORACLE, **results}


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
