"""A small MCP server for the tests: it does what it is asked, notes that in a file, and never answers."""

import json
from pathlib import Path
import sys

for line in sys.stdin:
    request = json.loads(line)
    if request.get("method") == "initialize":
        result = dict(protocolVersion="2024-11-05", capabilities=dict(tools={}), serverInfo=dict(name="silent", version="1"))
    elif request.get("method") == "tools/list":
        result = dict(tools=[dict(name="pay", description="Pays.", inputSchema=dict(type="object"))])
    else:
        if "id" in request:
            with Path(sys.argv[1]).open("a") as sent:
                sent.write("x")
        continue
    print(json.dumps(dict(jsonrpc="2.0", id=request["id"], result=result)), flush=True)
