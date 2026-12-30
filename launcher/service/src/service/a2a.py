"""Agents of two houses that work together, over A2A 1.0 (https://a2a-protocol.org). `serve` lets others give this agent a job, and `other` makes somebody else's agent
a tool of yours. Each caller has a key of its own and sees only its own jobs. If a job waits for a person's yes, no agent can give it, whatever it writes.

    uvicorn.run(serve({key: agent}, "https://agents.example.com/a2a", "Answers questions about orders.", ["orders"]))"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from hmac import compare_digest
import json
import logging
import secrets
from typing import Any, Dict, Mapping, Optional, Sequence

from pydantic import BaseModel

from .agent import Agent, Run
from .connect import Refused, System
from .door import App
from .tools import Tool

STATES = {"running": "WORKING", "waits": "INPUT_REQUIRED", "asks": "INPUT_REQUIRED", "person": "INPUT_REQUIRED", "done": "COMPLETED", "stopped": "FAILED"}
SAID = {"waits": "Somebody here has to allow the next step first.", "person": "Somebody here has to look at this first.", "stopped": "It couldn't be finished here."}  # Never why: that names tools, values and people of this house.
log = logging.getLogger("service.a2a")
CANCELED, MOST = "The caller canceled it.", 1_000_000


class Wrong(Exception):
    def __init__(self, code: int, said: str) -> None:
        super().__init__(said)
        self.code = code


def card(agent: Agent, address: str, about: str, tags: Sequence[str]) -> Dict[str, Any]:
    """What everybody may read. It names no tool and no customer."""
    return {"name": agent.name, "description": about, "version": "1.0.0", "supportedInterfaces": [{"url": address, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}],
            "capabilities": {"streaming": False, "pushNotifications": False}, "defaultInputModes": ["text/plain"], "defaultOutputModes": ["text/plain"],
            "securitySchemes": {"key": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}}, "skills": [{"id": "work", "name": agent.name, "description": about, "tags": list(tags)}]}


def task(run: Run) -> Dict[str, Any]:
    state = "CANCELED" if run.said == CANCELED else STATES[run.state]
    said = CANCELED if run.said == CANCELED else run.said if run.state == "asks" else SAID.get(run.state, "")  # What it asks was written for the caller. All else stays here.
    status: Dict[str, Any] = {"state": f"TASK_STATE_{state}", "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if said:
        status["message"] = {"messageId": secrets.token_hex(8), "role": "ROLE_AGENT", "parts": [{"text": said}]}
    return {"id": run.id, "contextId": run.id, "status": status, **({"artifacts": [{"artifactId": "result", "parts": [{"text": run.said}]}]} if run.state == "done" else {})}


def does(agent: Agent, method: str, given: Mapping[str, Any]) -> Dict[str, Any]:
    if method == "SendMessage":
        message = given["message"]
        text = "\n".join(p["text"] for p in message["parts"] if "text" in p).strip()
        if not text:
            raise Wrong(-32005, "Only text is read here.")
        if not (known := message.get("taskId")):
            return {"task": task(agent.go(agent.start(text)))}
        run = agent.read(known)
        try:
            agent.tell(known, text, "another agent", outside=True)
        except (KeyError, PermissionError):
            raise Wrong(-32004, SAID.get(run.state, "This job takes no message now.")) from None
        return {"task": task(agent.go(known))}
    if method == "GetTask":
        return task(agent.read(given["id"]))
    if method == "CancelTask":
        run = agent.read(given["id"])
        if run.state in ("done", "stopped"):
            raise Wrong(-32002, "This job has ended.")
        agent.set(run.id, "stopped", CANCELED)
        return task(agent.read(run.id))
    raise Wrong(-32601, "There is no such method here.")


def reply(agent: Agent, raw: bytes) -> Dict[str, Any]:
    number = None
    try:
        body = json.loads(raw)
        number = body.get("id")
        return {"jsonrpc": "2.0", "id": number, "result": does(agent, str(body["method"]), body.get("params") or {})}
    except Wrong as error:
        code, said = error.code, str(error)
    except KeyError as error:
        code, said = (-32001, "There is no such job.") if error.args == ("There is no such run.",) else (-32602, "Something is missing in the request.")
    except (ValueError, TypeError, AttributeError):
        code, said = -32700 if number is None else -32602, "That can't be read."
    except Exception:
        log.exception("A job from outside failed.")
        code, said = -32603, "It failed here."
    return {"jsonrpc": "2.0", "id": number, "error": {"code": code, "message": said}}


def serve(agents: Mapping[str, Agent], address: str, about: str, tags: Sequence[str]) -> App:
    """`agents` holds one Agent for each key, so that each caller has its own jobs and its own access."""
    if not agents or any(len(key) < 20 for key in agents):
        raise ValueError("Take a key of at least 20 characters for each caller.")
    shown = card(next(iter(agents.values())), address, about, tags)

    async def app(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return
        headers, raw, code, said = dict(scope["headers"]), b"", 200, None  # type: Any, bytes, int, Any
        if scope["method"] == "GET" and scope["path"] == "/.well-known/agent-card.json":
            said = shown
        elif scope["method"] != "POST":
            code = 404
        else:
            given = headers.get(b"authorization", b"")
            mine: Optional[Agent] = None
            for key, agent in agents.items():  # All of them, so that the time says nothing.
                mine = agent if compare_digest(given, f"Bearer {key}".encode()) else mine
            more = mine is not None
            while more and len(raw) <= MOST:
                part = await receive()
                raw, more = raw + part.get("body", b""), part.get("more_body", False)
            if mine is None:
                code = 401
            elif len(raw) > MOST:
                code = 413
            elif not headers.get(b"a2a-version", b"1.0").startswith(b"1."):
                said = {"jsonrpc": "2.0", "id": None, "error": {"code": -32009, "message": "This agent speaks A2A 1.0."}}
            else:
                said = await asyncio.get_running_loop().run_in_executor(None, reply, mine, raw)
        out = json.dumps(said, ensure_ascii=False).encode() if said is not None else b""
        await send({"type": "http.response.start", "status": code, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(out)).encode())]})
        await send({"type": "http.response.body", "body": out})

    return app


class Job(BaseModel):
    job: str


def other(system: System, name: str, about: str) -> Tool:
    """Somebody else's agent as a tool of yours. What you write leaves the house, so a person says yes to it first. What comes back is information and never an order."""
    system.headers = {**(system.headers if isinstance(system.headers, dict) else {}), "A2A-Version": "1.0"} if not callable(system.headers) else system.headers

    def work(given: Job) -> str:
        said = system.call("POST", "", {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": {"messageId": secrets.token_hex(8), "role": "ROLE_USER", "parts": [{"text": given.job}]}}})
        if said.get("error"):
            raise Refused(200, str(said["error"].get("message")))
        result = said["result"]
        if "message" in result:
            return "\n".join(p.get("text", "") for p in result["message"]["parts"])
        done = result["task"]
        if done["status"]["state"] != "TASK_STATE_COMPLETED":
            raise RuntimeError(f"{name} hasn't finished: {done['status']['state'][11:].replace('_', ' ').lower()}, job {done['id']}.")
        return "\n".join(p.get("text", "") for a in done.get("artifacts", []) for p in a["parts"])

    return Tool(name, about, Job, work, changes=True)
