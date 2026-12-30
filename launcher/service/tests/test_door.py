import asyncio

import pytest

from service.door import keyed

KEY = "a-key-that-is-long-enough"


def ask(headers, kind="http"):
    inside, sent = [], []

    async def app(scope, receive, send):
        inside.append(scope["type"])

    async def send(message):
        sent.append(message)

    asyncio.run(keyed(app, KEY)({"type": kind, "headers": headers}, None, send))
    return inside, [m.get("status") or m.get("code") for m in sent][:1]


def test_nobody_comes_in_without_the_key():
    assert ask([(b"x-api-key", KEY.encode())]) == (["http"], []) and ask([]) == ([], [401]) and ask([(b"x-api-key", b"wrong")]) == ([], [401])
    assert ask([(b"x-api-key", KEY.encode())], "websocket") == ([], [1008]) and ask([], "lifespan") == (["lifespan"], [])
    with pytest.raises(ValueError):
        keyed(None, "short")
