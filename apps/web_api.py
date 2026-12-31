"""A web API as MCP tools: python3 apps/web_api.py API.json

Each operation that a person listed becomes one tool. Nothing else at that address can be called. The key comes in
RATTLEOS_KEY, and is taken out of an answer that repeats it.
"""

import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infra.once import UNKNOWN  # noqa: E402
from infra import fence  # noqa: E402
from infra.web import Call, Failed, place  # noqa: E402

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
SHOWN = 200_000  # Characters of an answer that a model gets.
TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict, "array": list}


def tools(api):
    for op in api["operations"]:
        fields = {name: {k: v for k, v in field.items() if k not in ("in", "required", "key")} for name, field in op["fields"].items()}
        needed = [name for name, field in op["fields"].items() if field.get("required")]
        yield {"name": op["name"], "description": op.get("about") or f"{op['method']} {op['path']}",
               "inputSchema": {"type": "object", "properties": fields, "required": needed, "additionalProperties": False},
               "annotations": {"readOnlyHint": op["method"] == "GET"}}


def request(api, name, arguments):
    """The exact method, address and body for a call. Arguments can fill the places that the operation has, and no others."""
    op = next((op for op in api["operations"] if op["name"] == name), None)
    if not op:
        raise Failed("There is no such operation.")
    unknown = set(arguments) - set(op["fields"])
    if unknown:
        raise Failed(f"Unknown field: {', '.join(sorted(unknown))}")
    path, query, body = op["path"], [], None
    for field, about in op["fields"].items():
        value = arguments.get(field)
        if value is None:
            if about.get("required"):
                raise Failed(f"{field} is needed.")
            continue
        kind = about.get("type")
        if kind in TYPES and (not isinstance(value, TYPES[kind]) or (isinstance(value, bool) and kind != "boolean")):
            raise Failed(f"{field} has to be of type {kind}.")
        text = json.dumps(value) if isinstance(value, (bool, dict)) else str(value)
        if about["in"] == "path":
            if text in ("", ".", ".."):
                raise Failed(f"{field} can't be {text!r}.")
            path = path.replace("{" + about.get("key", field) + "}", quote(text, safe=""))
        elif about["in"] == "query":
            query += [(about.get("key", field), str(v)) for v in value] if isinstance(value, list) else [(about.get("key", field), text)]
        else:
            body = value
    if re.search(r"\{[^}]*\}", path):
        raise Failed("The address has a part that no field fills.")
    joint = "&" if "?" in path else "?"
    return op["method"], api["base"].rstrip("/") + path + (joint + urlencode(query) if query else ""), body


def call(api, name, arguments, key):
    method, url, body = request(api, name, arguments)
    headers = {"Accept": "application/json, text/plain;q=0.9, */*;q=0.5"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    header = api.get("header") or "Authorization"
    if key:
        headers[header] = f"Bearer {key}" if header.lower() == "authorization" and " " not in key else key
    with Call(method, url, headers, None if body is None else json.dumps(body).encode(), 60) as sent:
        text = sent.read(8_000_000).decode("utf-8", "replace")
        good = 200 <= sent.status < 300
        if key:
            text = text.replace(key, "(key)")
        if not good:
            try:
                sent.check()
            except Failed as error:
                raise Failed(f"{error} {text[:2000]}", error.status, error.sent) from None
    return text[:SHOWN] + "\n(cut off here)" if len(text) > SHOWN else text or "(an empty answer)"


def answer(api, method, params, key):
    if method == "initialize":
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "Mellobell web API", "version": "1"}}
    if method == "tools/list":
        return {"tools": list(tools(api))}
    try:
        text, good, sent = call(api, params["name"], params.get("arguments", {}), key), True, False
    except (Failed, ValueError) as error:
        text, good, sent = str(error), False, getattr(error, "sent", False)
    return {"content": [{"type": "text", "text": text}], "isError": not good, **({"_meta": {UNKNOWN: True}} if sent else {})}


def main():
    api, key = json.loads(Path(sys.argv[1]).read_text()), os.environ.pop("RATTLEOS_KEY", None)
    place(api["base"])
    fence.put_up(lambda: [urlsplit(api["base"]).hostname])
    for line in sys.stdin:
        packet = json.loads(line)
        if "id" in packet:
            print(json.dumps({"jsonrpc": "2.0", "id": packet["id"], "result": answer(api, packet["method"], packet.get("params", {}), key)}), flush=True)


if __name__ == "__main__":
    main()
