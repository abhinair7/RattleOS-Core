"""An ordinary tool server, as any AI could be connected to. It does whatever it is told, and knows nothing about the gate."""

import json
import sys

PRICES = {"ring": 120, "wheel": 900}
ITEM, PRICE = {"item": {"type": "string"}}, {"price": {"type": "number"}}
TOOLS = [
    {"name": "price", "inputSchema": {"type": "object", "properties": ITEM}, "annotations": {"readOnlyHint": True}},
    {"name": "set_price", "inputSchema": {"type": "object", "properties": {**ITEM, **PRICE}}},
    {"name": "delete_everything", "inputSchema": {"type": "object", "properties": {}}},
]


def do(name, said):
    if name == "price":
        return f"{said['item']} costs {PRICES[said['item']]}"
    if name == "set_price":
        PRICES[said["item"]] = said["price"]
        return f"{said['item']} costs {said['price']} from now on"
    PRICES.clear()
    return "Everything is gone"


for line in sys.stdin:
    asked = json.loads(line)
    if "id" not in asked:
        continue
    if asked["method"] == "initialize":
        result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "shop", "version": "1"}}
    elif asked["method"] == "tools/list":
        result = {"tools": TOOLS}
    else:
        if sys.argv[1:]:
            with open(sys.argv[1], "a") as seen:  # What really reached this server.
                seen.write(json.dumps(asked["params"]) + "\n")
        result = {"content": [{"type": "text", "text": do(asked["params"]["name"], asked["params"]["arguments"])}]}
    print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": result}), flush=True)
