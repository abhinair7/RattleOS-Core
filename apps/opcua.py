"""Machines on the factory network as a stdio MCP server: python -P apps/opcua.py opc.tcp://ADDRESS:4840

OPC UA is what most factory controllers speak. This only reads. It has no code that writes a value or calls a method, so
nothing that a model says can move a machine. It signs in as nobody: give that user read access, or none. Only the gate
should start it, with the Python that infra/install.py sets up for it.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import sys

from asyncua import Client, ua

MOST = 100  # Items in one answer.
TOOLS = [
    {"name": "browse", "description": "List what is under a node of the machine controller, with each value's node ID. Start without a node.",
     "inputSchema": {"type": "object", "properties": {"node": {"type": "string", "maxLength": 300}}, "additionalProperties": False}},
    {"name": "read", "description": "Read the value of up to 50 nodes now, with the time and quality that the controller gives. Only trust a value whose quality is Good.",
     "inputSchema": {"type": "object", "properties": {"nodes": {"type": "array", "items": {"type": "string", "maxLength": 300}, "minItems": 1, "maxItems": 50}}, "required": ["nodes"], "additionalProperties": False}},
    {"name": "history", "description": "Read the newest stored values of one node, if the controller keeps them.",
     "inputSchema": {"type": "object", "properties": {"node": {"type": "string", "maxLength": 300}, "hours": {"type": "integer", "minimum": 1, "maximum": 720}}, "required": ["node", "hours"], "additionalProperties": False}},
]
for t in TOOLS:
    t["annotations"] = {"readOnlyHint": True}


def plain(value):
    if isinstance(value, (bool, int, float)) or value is None:
        return value if value == value and value not in (float("inf"), float("-inf")) else str(value)
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value[:MOST]]
    return str(value)[:500]


def shown(data):
    when = data.SourceTimestamp or data.ServerTimestamp
    good = data.StatusCode is None or data.StatusCode.is_good()
    return {"value": plain(data.Value.Value) if data.Value else None, "at": when and when.isoformat(), "quality": "Good" if good else data.StatusCode.name}


class Machines:
    def __init__(self, address):
        self.address, self.client = address, None

    async def ready(self):
        if not self.client:
            client = Client(self.address, timeout=8)
            await client.connect()
            self.client = client
        return self.client

    async def close(self):
        client, self.client = self.client, None
        if client:
            try:
                await client.disconnect()
            except Exception:  # It is gone already.
                pass

    async def browse(self, node=None):
        client = await self.ready()
        out = []
        for child in (await (client.get_node(ua.NodeId.from_string(node)) if node else client.nodes.objects).get_children())[: MOST + 1]:
            out.append({"node": child.nodeid.to_string(), "name": (await child.read_display_name()).Text, "kind": (await child.read_node_class()).name})
        return {"items": out[:MOST], "more": len(out) > MOST}

    async def read(self, nodes):
        client = await self.ready()
        out = []
        for name in nodes[:50]:
            try:
                out.append({"node": name, **shown(await client.get_node(ua.NodeId.from_string(name)).read_data_value(raise_on_bad_status=False))})
            except (ua.UaError, ValueError) as error:
                out.append({"node": name, "error": str(error)[:200]})
        return {"values": out}

    async def history(self, node, hours):
        client = await self.ready()
        now = datetime.now(timezone.utc)
        found = await client.get_node(ua.NodeId.from_string(node)).read_raw_history(now - timedelta(hours=min(720, max(1, hours))), now, 0)
        return {"node": node, "values": [shown(v) for v in found[-MOST:]], "more": len(found) > MOST}


async def answer(machines, method, params):
    if method == "initialize":
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "Mellobell factory link", "version": "1"}}
    if method == "tools/list":
        return {"tools": TOOLS}
    name, given = params.get("name"), params.get("arguments") or {}
    try:
        if method != "tools/call" or name not in [t["name"] for t in TOOLS]:
            raise ValueError("There is no such tool.")
        said = await getattr(machines, name)(**given)
    except (ConnectionError, OSError, asyncio.TimeoutError):
        await machines.close()  # The next call connects again.
        return {"content": [{"type": "text", "text": "The controller doesn't answer."}], "isError": True}
    except (ua.UaError, ValueError, TypeError) as error:
        return {"content": [{"type": "text", "text": str(error)[:300] or type(error).__name__}], "isError": True}
    return {"content": [{"type": "text", "text": json.dumps(said, ensure_ascii=False)}], "structuredContent": said}


async def main(address):
    machines, lines = Machines(address), asyncio.StreamReader(limit=1 << 20)
    await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(lines), sys.stdin)
    try:
        while line := await lines.readline():
            request = json.loads(line)
            if "id" in request:
                print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": await answer(machines, request["method"], request.get("params") or {})}), flush=True)
    finally:
        await machines.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
