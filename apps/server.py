"""The business operations as a stdio MCP server: python3 apps/server.py COMPANY.sqlite [--veil] [--away] [--only=NAME,NAME] [SEAL]

With --only, no other operation exists here. With --veil, it answers for a model on another computer, without the records that a person keeps on this one. With a seal, it does only the change that a person approved, and only if the records still say what they saw.

It trusts whoever starts it, so only the gate should. The assistant never reaches it directly.
"""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps import business  # noqa: E402
from infra.once import ASK, CALL  # noqa: E402

MONEY = {"price", "total", "tax", "owes", "unpaid", "overdue", "cost", "rate", "money", "placing"}  # Kept in cents.
UNKNOWN = {"cost", "rate"}  # 0 stands for one that nobody entered, or that a model elsewhere isn't told. It isn't free.
# The numbers of a figure that the company follows. What they count stands beside them, as `kind`.
FOLLOWED = {"now", "low", "high", "before", "usual_low", "usual_high", "came", "so_far", "value"}
WRITTEN = {"money": lambda v: f"{v / 100:.2f}", "percent": lambda v: f"{v * 100:.1f}%", "minutes": lambda v: f"{v / 60:.1f} hours", "days": lambda v: round(v, 1), "count": lambda v: round(v, 1)}


def readable(value, kind=None):
    """Amounts, shares and times as people write them, so that a model doesn't have to know how they are kept."""
    if isinstance(value, list):
        return [readable(item, kind) for item in value]
    if isinstance(value, dict):
        kind = value.get("kind") if "figure" in value else kind
        return {k: None if k in UNKNOWN and v == 0 else f"{v / 100:.2f}" if k in MONEY and type(v) is int else WRITTEN[kind](v) if k in FOLLOWED and kind in WRITTEN and type(v) in (int, float) else readable(v, kind) for k, v in value.items()}
    return value


def tools(only=None):
    for name, (_, changes, _, about, fields, needed) in business.OPERATIONS.items():
        if only is not None and name not in only:
            continue
        schema = {"type": "object", "properties": fields, "required": needed, "additionalProperties": False}
        yield {"name": name, "description": about, "inputSchema": schema, "annotations": {"readOnlyHint": not changes}}


def answer(path, method, params, approved=None, veil=False, only=None, away=False):
    """With `away` the model is on another computer, and nothing was kept here when it started. That can change while it works, so each
    call looks again."""
    if method == "initialize":
        info = {"name": "Mellobell business apps", "version": "1"}
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": info}
    if method == "tools/list":
        return {"tools": list(tools(only))}
    if method == ASK:  # The gate wants to know what became of a call that it got no answer to.
        return {"happened": business.happened(path, params["id"])}
    try:
        asked = params["name"], params.get("arguments", {})
        if only is not None and asked[0] not in only:
            raise business.Refused("There is no such tool here.")
        result, failed = json.dumps(readable(business.run_veiled(path, *asked) if veil or away and business.keeps_any(path) else business.run(path, *asked, approved, "assistant", (params.get("_meta") or {}).get(CALL)))), False
    except business.Refused as error:
        result, failed = str(error), True
    return {"content": [{"type": "text", "text": result}], "isError": failed}


if __name__ == "__main__":
    words = [w for w in sys.argv[1:] if not w.startswith("--")]
    only = next((set(w[7:].split(",")) for w in sys.argv[1:] if w.startswith("--only=")), None)
    for line in sys.stdin:
        request = json.loads(line)
        if "id" in request:
            reply = answer(words[0], request["method"], request.get("params", {}), *words[1:2], veil="--veil" in sys.argv[1:], only=only, away="--away" in sys.argv[1:])
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": reply}), flush=True)
