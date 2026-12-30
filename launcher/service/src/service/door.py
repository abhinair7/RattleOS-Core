"""A key before any ASGI app, for whatever has no sign-in of its own."""

from __future__ import annotations

from hmac import compare_digest
from typing import Any, Awaitable, Callable

App = Callable[[Any, Any, Any], Awaitable[None]]


def keyed(app: App, key: str, name: str = "x-api-key") -> App:
    if len(key) < 20:
        raise ValueError("Take a key of at least 20 characters.")

    async def inside(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and not compare_digest(dict(scope["headers"]).get(name.encode(), b""), key.encode()):
            await send({"type": "http.response.start", "status": 401, "headers": [(b"content-length", b"0")]})
            await send({"type": "http.response.body", "body": b""})
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            await app(scope, receive, send)

    return inside
