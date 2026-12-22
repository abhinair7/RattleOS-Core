"""MCP discovery only. No token, prompt, selected design, URL override or redirects."""

import http.client
import json
from desktop.zoo import checked

ENDPOINTS = {
    "Flux": ("app.flux.ai", "/mcp"),
    "CELUS": ("app.celus.io", "/mcp-servers/celus-design-studio/mcp"),
}


def discovery(q):
    vendor = q.get("provider")
    if (
        set(q) != {"task", "provider", "consent"}
        or q["consent"] is not True
        or vendor not in ENDPOINTS
    ):
        raise PermissionError("Explicit public handshake required")
    host, path = ENDPOINTS[vendor]
    body = json.dumps(
        dict(
            jsonrpc="2.0",
            id=1,
            method="initialize",
            params=dict(
                protocolVersion="2025-06-18",
                capabilities={},
                clientInfo=dict(name="RattleOS", version="1"),
            ),
        )
    ).encode()
    log = []
    if not checked("release_data", (0, 1, 1), log) or not checked(
        "sys_mcp_call", (3, 72, 72, 1, 1, 1, len(body), 512), log
    ):
        raise PermissionError("Rattle blocked metadata handshake")
    client = http.client.HTTPSConnection(host, timeout=8)
    try:
        client.request(
            "POST",
            path,
            body,
            {
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
        )
        response = client.getresponse()
        if response.status in (401, 403):
            text = "Authentication required"
        elif response.status == 200 and response.getheader(
            "Content-Type", ""
        ).startswith("application/json"):
            data = json.loads(response.read(65536))
            if data.get("id") != 1 or "serverInfo" not in data.get("result", {}):
                raise ValueError("Unrecognized MCP response")
            text = "MCP server responded"
        else:
            text = "Handshake unavailable"
        return dict(
            title=vendor,
            text=f"{vendor} · HTTP {response.status} · {text}. Project calls blocked.",
            rule=json.dumps(log),
        )
    finally:
        client.close()
