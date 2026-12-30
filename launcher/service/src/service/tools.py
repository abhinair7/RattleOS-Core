"""What an agent may do. Looking things up is free. Whatever changes something waits until a person said yes to exactly that, and each call leaves a
line that names what was done, by whom and when."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import threading
from typing import Any, Callable, Dict, Optional, Type

from pydantic import BaseModel


@dataclass(frozen=True)
class Tool:
    name: str
    about: str  # What it does, and when not to use it.
    takes: Type[BaseModel]
    run: Callable[[Any], Any]
    changes: bool = False
    dear: Optional[Callable[[Any], str]] = None  # Why this one call needs a yes although it changes nothing, such as "This takes about 40 hours of computing." Or "".
    undo: Optional[Callable[[Any, Any], Any]] = None  # Takes it back, from what was given and what came of it. The agent never sees it.

    def waits(self, given: Any) -> str:
        """Why a person has to say yes first, or nothing."""
        return "It changes something." if self.changes else self.dear(given) if self.dear else ""

    def schema(self) -> Dict[str, Any]:
        return {"name": self.name, "description": self.about, "input_schema": self.takes.model_json_schema()}


@dataclass(frozen=True)
class Waiting:
    ticket: str
    tool: str
    given: Dict[str, Any]


@dataclass
class Desk:
    """All tools behind one counter."""

    trail: Path
    tools: Dict[str, Tool] = field(default_factory=dict)
    waiting: Dict[str, Waiting] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, tool: Tool) -> None:
        if tool.name in self.tools:
            raise ValueError(f"There is already a tool called {tool.name}.")
        self.tools[tool.name] = tool

    def note(self, what: str, tool: str, given: Dict[str, Any], who: str) -> None:
        line = {"at": datetime.now(timezone.utc).isoformat(), "what": what, "tool": tool, "given": given, "who": who}
        self.trail.parent.mkdir(parents=True, exist_ok=True)
        with self.lock, self.trail.open("a", encoding="utf-8") as trail:
            trail.write(json.dumps(line, ensure_ascii=False) + "\n")

    def call(self, name: str, given: Dict[str, Any], who: str = "agent") -> Any:
        """What the tool says, or the ticket that a person has to say yes to. Wrong input is refused before anything runs."""
        tool = self.tools[name]
        checked = tool.takes.model_validate(given)
        if tool.waits(checked):
            ticket = Waiting(secrets.token_urlsafe(9), name, checked.model_dump(mode="json"))
            self.waiting[ticket.ticket] = ticket
            self.note("asked", name, ticket.given, who)
            return ticket
        self.note("read", name, checked.model_dump(mode="json"), who)
        return tool.run(checked)

    def decide(self, ticket: str, yes: bool, who: str) -> Optional[Any]:
        """A person's word on one ticket. It counts once, and for exactly what was shown."""
        with self.lock:
            held = self.waiting.pop(ticket, None)
        if held is None:
            raise KeyError("That was decided already, or never asked.")
        self.note("allowed" if yes else "refused", held.tool, held.given, who)
        if not yes:
            return None
        tool = self.tools[held.tool]
        return tool.run(tool.takes.model_validate(held.given))
