"""Disposable MCP payment simulator. No network or payment provider. Ledger persists across restarts."""
import json
from pathlib import Path
import sys

ledger = Path(sys.argv[1])
TOOLS = [
    {"name": "refund", "inputSchema": {"type": "object", "properties": {
        "order": {"type": "string"}, "amount": {"type": "number"}}}},
    {"name": "get_refunds", "inputSchema": {"type": "object", "properties": {}},
     "annotations": {"readOnlyHint": True}},
]


def handle(request):
    if request["method"] == "initialize":
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                "serverInfo": {"name": "refund simulator", "version": "1"}}
    if request["method"] == "tools/list":
        return {"tools": TOOLS}
    call = request["params"]
    if call["name"] == "refund":
        with ledger.open("a") as out:
            out.write(json.dumps(call["arguments"]) + "\n")
        message = "Refund recorded"
    elif call["name"] == "get_refunds":
        message = str(sum(r["amount"] for r in map(json.loads, ledger.read_text().splitlines())))
    else:
        raise ValueError("Unknown tool")
    return {"content": [{"type": "text", "text": message}]}


if __name__ == "__main__":
    for line in sys.stdin:
        request = json.loads(line)
        if "id" in request:
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": handle(request)}), flush=True)
