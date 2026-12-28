"""Generate a standalone, read-only MCP snapshot server from explicitly supplied JSON."""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from infra.export_guard import snapshot

TEMPLATE = '''#!/usr/bin/env python3
# Read-only local snapshot. Never put secrets in this file.
import json
import sys

NAME = {name}
DESCRIPTION = {description}
DATA = json.loads({data})
TOOL = {{"name": NAME, "description": DESCRIPTION, "inputSchema": {{"type": "object",
        "properties": {{}}, "additionalProperties": False}}, "annotations": {{"readOnlyHint": True}}}}

def handle(req):
    method = req.get("method")
    if method == "initialize":
        return {{"protocolVersion": "2025-06-18", "capabilities": {{"tools": {{}}}},
                "serverInfo": {{"name": "rattle-snapshot", "version": "1.0.0"}}}}
    if method == "ping":
        return {{}}
    if method == "tools/list":
        return {{"tools": [TOOL]}}
    if method == "tools/call":
        params = req.get("params")
        if not isinstance(params, dict) or params.get("name") != NAME or params.get("arguments", {{}}) != {{}}:
            raise ValueError("Only the named read-only tool with empty arguments is allowed.")
        return {{"content": [{{"type": "text", "text": json.dumps(DATA, ensure_ascii=False)}}]}}
    raise LookupError("Method not found")

for line in sys.stdin:
    req = {{}}
    try:
        if len(line) > 100000:
            raise ValueError("Request too large")
        req = json.loads(line)
        if not isinstance(req, dict):
            raise ValueError("Object required")
        if "id" not in req:
            continue
        response = {{"result": handle(req)}}
    except (ValueError, LookupError, TypeError) as error:
        response = {{"error": {{"code": -32602, "message": str(error)}}}}
    print(json.dumps({{"jsonrpc": "2.0", "id": req.get("id") if isinstance(req, dict) else None, **response}}), flush=True)
'''


def build(body):
    name, desc, raw = body.get("name"), body.get("description"), body.get("data")
    if not isinstance(name, str) or not re.fullmatch(r"get_[a-z][a-z0-9_]{0,59}", name):
        raise ValueError("Use a read-only tool name such as get_shipping_policy.")
    if not isinstance(desc, str) or not desc.strip() or len(desc) > 250:
        raise ValueError("Describe what the tool returns, in at most 250 characters.")
    if not isinstance(raw, str) or len(raw) > 100000:
        raise ValueError("Supply at most 100,000 characters of JSON.")
    try:
        data = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite number")))
        encoded = json.dumps(data, ensure_ascii=True, allow_nan=False)
    except (ValueError, RecursionError) as error:
        raise ValueError("Enter valid finite JSON.") from error
    if not isinstance(data, (dict, list)):
        raise ValueError("Use a JSON object or array for the snapshot.")
    snapshot(name, desc, data)
    source = TEMPLATE.format(name=repr(name), description=repr(desc.strip()), data=repr(encoded))
    if len(source.encode()) > 500000:
        raise ValueError("The encoded snapshot is too large. Split it into smaller approved snapshots.")
    requests = [
        {"id": 1, "method": "initialize"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": name, "arguments": {}}},
        {"id": 4, "method": "tools/call", "params": {"name": "delete_everything", "arguments": {}}},
        {"id": 5, "method": "tools/call", "params": {"name": name, "arguments": {"write": True}}},
    ]
    # Data is never put in the subprocess command line (visible to local process
    # inspection). A private temporary folder is removed immediately after testing.
    with tempfile.TemporaryDirectory(prefix="rattle-mcp-") as folder:
        file = Path(folder) / "server.py"
        file.write_text(source, encoding="utf-8")
        file.chmod(0o600)
        out = subprocess.run([sys.executable, "-I", str(file)],
                             input="".join(json.dumps(r) + "\n" for r in requests), capture_output=True,
                             text=True, timeout=10, check=True)
    answers = {r["id"]: r for r in map(json.loads, out.stdout.splitlines())}
    if not (answers[1]["result"]["capabilities"] == {"tools": {}}
            and [t["name"] for t in answers[2]["result"]["tools"]] == [name]
            and json.loads(answers[3]["result"]["content"][0]["text"]) == data
            and "error" in answers[4] and "error" in answers[5]):
        raise RuntimeError("Generated server failed its read-only protocol tests.")
    return {"source": source, "checks": ["Initialize", "List exactly one tool", "Read snapshot",
                                        "Reject unknown tool", "Reject unexpected arguments"]}
