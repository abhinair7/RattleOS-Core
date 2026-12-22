"""A small stdio MCP server for the tests. It sends a notification before every answer, as real ones may."""

import json
import sys


def send(**packet):
    print(json.dumps(dict(packet, jsonrpc="2.0")), flush=True)


for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    send(method="notifications/message", params=dict(level="info", data="working"))
    if request["method"] == "initialize":
        result = dict(protocolVersion="2024-11-05", capabilities=dict(tools={}), serverInfo=dict(name="echo", version="1"))
    elif request["method"] == "tools/list":
        result = dict(tools=[dict(name="add", description="Adds. It takes a and b.", inputSchema=dict(type="object"))])
    else:
        numbers = request["params"]["arguments"]
        result = dict(content=[dict(type="text", text=str(numbers["a"] + numbers["b"]))])
    send(id=request["id"], result=result)
