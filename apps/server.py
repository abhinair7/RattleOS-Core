"""The business operations as a stdio MCP server: python3 apps/server.py COMPANY.sqlite [--veil] [SEAL]

With --veil, it answers for a model on another computer, without the records that a person keeps on this one. With a seal, it does only the change that a person approved, and only if the records still say what they saw.

It trusts whoever starts it, so only the gate should. The assistant never reaches it directly.
"""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps import business  # noqa: E402

MONEY = {"price", "total", "tax", "owes", "unpaid", "overdue"}


def readable(value):
    """Amounts as people write them, so that a model doesn't have to know about cents."""
    if isinstance(value, list):
        return [readable(item) for item in value]
    if isinstance(value, dict):
        return {k: f"{v / 100:.2f}" if k in MONEY and type(v) is int else readable(v) for k, v in value.items()}
    return value


def tools():
    for name, (_, changes, _, about, fields, needed) in business.OPERATIONS.items():
        schema = {"type": "object", "properties": fields, "required": needed, "additionalProperties": False}
        yield {"name": name, "description": about, "inputSchema": schema, "annotations": {"readOnlyHint": not changes}}


def answer(path, method, params, approved=None, veil=False):
    if method == "initialize":
        info = {"name": "RattleOS business apps", "version": "1"}
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": info}
    if method == "tools/list":
        return {"tools": list(tools())}
    try:
        asked = params["name"], params.get("arguments", {})
        result, failed = json.dumps(readable(business.run_veiled(path, *asked) if veil else business.run(path, *asked, approved, "assistant"))), False
    except business.Refused as error:
        result, failed = str(error), True
    return {"content": [{"type": "text", "text": result}], "isError": failed}


if __name__ == "__main__":
    words = [w for w in sys.argv[1:] if w != "--veil"]
    for line in sys.stdin:
        request = json.loads(line)
        if "id" in request:
            reply = answer(words[0], request["method"], request.get("params", {}), *words[1:2], veil="--veil" in sys.argv[1:])
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": reply}), flush=True)
