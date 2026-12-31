"""The service: uvicorn service.api:app. It answers questions, lets a person decide, and takes news from other systems.

TOKEN is what callers send as a bearer token, PERSON_TOKEN what a person needs to say yes, and WEBHOOK_SECRET what a sender signs with. Without
them it only starts, and lets nobody in. No agent may hold PERSON_TOKEN, or it could allow its own changes."""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import hmac
import logging
import os
from pathlib import Path
import re
import secrets
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from . import chunks, rag
from .misuse import Watch
from .model import Silent, chosen
from .paths import COMPANY
from .shapes import Answer, Question
from .tools import Desk

log = logging.getLogger("service")
app = FastAPI(title="Answers from our papers")
papers = rag.Papers(chunks.ready(COMPANY))
desk = Desk(trail=COMPANY.parent / "log" / "trail.jsonl")
seen: "OrderedDict[str, None]" = OrderedDict()
words = {w for p in papers.passages.values() for w in re.findall(r"[\w+#.]+", p.text.casefold())}
watch = Watch(ours=words.__contains__, most=int(os.environ.get("QUESTIONS_AN_HOUR", "40")), whole=int(os.environ.get("QUESTIONS_IN_ALL", "2000")))
ELSEWHERE = "I can only help with questions about us. If this was one, please put it in other words, or ask one of our people."


def holds(name: str, authorization: str) -> None:
    token = os.environ.get(name, "")
    if not token or not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "This needs another token.")


def caller(authorization: str = Header(default="")) -> None:
    holds("TOKEN", authorization)


def person(authorization: str = Header(default="")) -> None:
    if os.environ.get("PERSON_TOKEN") == os.environ.get("TOKEN"):
        raise HTTPException(503, "TOKEN and PERSON_TOKEN have to differ.")
    holds("PERSON_TOKEN", authorization)


@app.middleware("http")
async def written(request: Request, go: Callable[[Request], Awaitable[Response]]) -> Response:
    """One number for each request, in the log and in the answer. What was asked isn't written down."""
    number, began = secrets.token_hex(6), time.perf_counter()
    answer = await go(request)
    answer.headers["X-Request-Id"] = number
    log.info("%s %s %s %d %.0f ms", number, request.method, request.url.path, answer.status_code, 1000 * (time.perf_counter() - began))
    return answer


@app.get("/", include_in_schema=False)
def page() -> FileResponse:
    return FileResponse(Path(__file__).resolve().parents[2] / "web/index.html", headers={"Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'"})


@app.get("/review", include_in_schema=False)
def review() -> FileResponse:
    return FileResponse(Path(__file__).resolve().parents[2] / "web/review.html", headers={"Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'"})


@app.get("/waiting", dependencies=[Depends(person)])
def waiting() -> List[Dict[str, Any]]:
    """What an agent wants to change, for the one who decides."""
    return [{"ticket": w.ticket, "about": desk.tools[w.tool].about, "given": w.given} for w in list(desk.waiting.values())]


@app.get("/health")
def health() -> Dict[str, int]:
    return {"passages": len(papers.passages)}


@app.post("/ask", dependencies=[Depends(caller)])
def ask(question: Question, x_visitor: str = Header(default="", max_length=200)) -> Answer:
    """X-Visitor says who sits in front of the chat, as your own server knows them, such as their address. Without it only
    the limit for all of them together holds. TOKEN belongs on that server and never in a page, because whoever has it can name anybody."""
    if odd := watch.before(x_visitor, question.text):  # Before the model, so that it costs nothing.
        if odd["new"]:
            desk.note("misuse", "chat", {"why": odd["why"]}, "watch")
            log.warning("The chat reached its limit for an hour." if odd["why"] == ["whole"] else "Somebody uses the chat as a free AI: %s" % ", ".join(odd["why"]))
        if odd["wait"]:
            raise HTTPException(429, "Too many questions right now. Please come back in an hour, or ask one of our people.", headers={"Retry-After": "3600"})
        return Answer(text=ELSEWHERE, known=False)
    try:
        return rag.ask(papers, chosen(), question.text)
    except Silent as error:  # The passages alone are still of use.
        found = papers.find(question.text)
        log.warning("The model is silent: %s", error)
        return Answer(text="The model doesn't answer right now. These are the places in the papers.", sources=found, known=False)


@app.post("/decide/{ticket}", dependencies=[Depends(person)])
def decide(ticket: str, yes: bool, who: str) -> Dict[str, Any]:
    try:
        return {"done": yes, "result": desk.decide(ticket, yes, who)}
    except KeyError as error:
        raise HTTPException(404, str(error.args[0])) from error


@app.get("/misuse", dependencies=[Depends(person)])
def misuse() -> List[Dict[str, Any]]:
    """Who has to wait, and why, for the one who looks after the chat."""
    return watch.flagged()


@app.post("/misuse/clear", dependencies=[Depends(person)])
def clear(visitor: str) -> Dict[str, bool]:
    """It was a customer after all."""
    return {"done": watch.clear(visitor)}


@app.post("/news", status_code=202)
async def news(request: Request, x_signature: str = Header(default=""), x_event: Optional[str] = Header(default=None)) -> Dict[str, bool]:
    """A webhook. The signature is checked over the raw bytes, and news that comes twice counts once."""
    raw, secret = await request.body(), os.environ.get("WEBHOOK_SECRET", "")
    right = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not secret or not hmac.compare_digest(right.encode(), x_signature.removeprefix("sha256=").encode()):
        raise HTTPException(401, "The signature doesn't fit.")
    key = x_event or hashlib.sha256(raw).hexdigest()
    if key in seen:
        return {"new": False}
    seen[key] = None
    if len(seen) > 10_000:
        seen.popitem(last=False)
    await run_in_threadpool(desk.note, "news", "webhook", {"event": key, "bytes": len(raw)}, "sender")
    return {"new": True}
