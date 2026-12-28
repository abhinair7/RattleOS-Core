"""An ordinary tool server, as any AI could be connected to. It does whatever it is told, and knows nothing about the gate."""

import json
import sys

PRICES = {"ring": 120, "wheel": 900}
TOOLS = ["price", "set_price", "delete_everything"]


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
        result = {"tools": [{"name": name, "inputSchema": {"type": "object"}} for name in TOOLS]}
    else:
        with open(sys.argv[1], "a") as seen:  # What really reached this server.
            seen.write(json.dumps(asked["params"]) + "\n")
        result = {"content": [{"type": "text", "text": do(asked["params"]["name"], asked["params"]["arguments"])}]}
    print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": result}), flush=True)
