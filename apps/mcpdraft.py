"""Generate a standalone, read-only MCP snapshot server from explicitly supplied JSON."""
from datetime import date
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


def unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("Repeated field")
        data[key] = value
    return data


def daily_prices(data):
    """Normalize one user-supplied daily price series. Never fetch, mix symbols or infer units."""
    if not isinstance(data, dict):
        raise ValueError("Supply a daily price object with provider, symbol, currency and results.")
    provider, symbol, currency, rows = (data.get(k) for k in ("provider", "symbol", "currency", "results"))
    if not isinstance(provider, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,39}", provider):
        raise ValueError("Include the provider from the export.")
    if not isinstance(symbol, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,23}", symbol):
        raise ValueError("Supply one ticker symbol for this snapshot.")
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("Supply a three-letter uppercase currency code.")
    if data.get("warnings") or data.get("error") or data.get("errors") or data.get("interval", "1d") != "1d":
        raise ValueError("Use daily results and resolve provider errors or warnings first.")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("Supply 1–1,000 daily results for a single symbol.")
    seen, clean = set(), []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or row.get("symbol", symbol) != symbol or row.get("currency", currency) != currency or row.get("provider", provider) != provider:
            raise ValueError(f"Row {i} must match the symbol, currency and provider.")
        day = row.get("date")
        try:
            valid = isinstance(day, str) and date.fromisoformat(day).isoformat() == day
        except ValueError:
            valid = False
        if not valid or day in seen:
            raise ValueError(f"Row {i} needs a unique date in YYYY-MM-DD format.")
        seen.add(day)
        prices = {k: row.get(k) for k in ("open", "high", "low", "close")}
        if any(type(v) not in (int, float) or not 0 < v <= 10**15 for v in prices.values()):
            raise ValueError(f"Row {i} needs positive numeric open, high, low and close prices.")
        if not all(prices["low"] <= prices[k] <= prices["high"] for k in ("open", "close")):
            raise ValueError(f"Row {i} has prices outside the daily range.")
        volume = row.get("volume")
        if volume is not None and (type(volume) not in (int, float) or not 0 <= volume <= 2**53-1):
            raise ValueError(f"Row {i} needs a nonnegative numeric volume or null.")
        clean.append({"date": day, **prices, "volume": volume})
    clean.sort(key=lambda item: item["date"])
    return {"kind": "daily_prices", "version": 1, "live": False, "origin": "user_supplied",
            "provider": provider, "symbol": symbol, "currency": currency, "interval": "1d",
            "first": clean[0]["date"], "last": clean[-1]["date"], "rows": clean}


def build(body):
    name, desc, raw = body.get("name"), body.get("description"), body.get("data")
    if not isinstance(name, str) or not re.fullmatch(r"get_[a-z][a-z0-9_]{0,59}", name):
        raise ValueError("Use a read-only tool name such as get_shipping_policy.")
    if not isinstance(desc, str) or not desc.strip() or len(desc) > 250:
        raise ValueError("Describe what the tool returns, in at most 250 characters.")
    if not isinstance(raw, str) or len(raw) > 100000:
        raise ValueError("Supply at most 100,000 characters of JSON.")
    try:
        data = json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite number")))
        encoded = json.dumps(data, ensure_ascii=True, allow_nan=False)
    except (ValueError, RecursionError) as error:
        raise ValueError("Enter valid finite JSON without duplicate keys.") from error
    if not isinstance(data, (dict, list)):
        raise ValueError("Use a JSON object or array for the snapshot.")
    snapshot(name, desc, data)
    preview = {}
    if body.get("format", "json") == "openbb-daily":
        data = daily_prices(data)
        encoded = json.dumps(data, ensure_ascii=True, allow_nan=False)
        preview = {"prices": data}
    elif body.get("format", "json") != "json":
        raise ValueError("Choose JSON or an OpenBB daily price snapshot.")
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
    return {**preview, "source": source, "checks": ["Initialize", "List exactly one tool", "Read snapshot",
                                        "Reject unknown tool", "Reject unexpected arguments"]}
