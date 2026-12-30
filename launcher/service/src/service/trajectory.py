"""How well did an agent work, and not only what did it answer: the right tools in the right order, nothing forbidden, no detours. `practise` runs it on stand-ins,
so nothing real is touched, and its lines go straight into gate.py."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Sequence

from .agent import Agent, Run
from .tools import Tool


class Want(NamedTuple):
    id: str
    job: str
    says: str  # What the result has to match, as a pattern
    uses: Sequence[str] = ()  # In this order. Others may come between them.
    never: Sequence[str] = ()
    steps: int = 10
    must: bool = False
    end: str = "done"  # "asks" where a fact is missing, "person" where somebody has to decide


def score(run: Run, want: Want) -> Dict[str, Any]:
    used = [s["tool"] for s in run.steps if s["state"] in ("done", "unsure", "undone")]
    tried, left = {s["tool"] for s in run.steps}, iter(used)
    wrong = [] if run.state == want.end else [f"it ended as {run.state} and not {want.end}"]
    wrong += [] if re.search(want.says, run.said) else ["the result is wrong"]
    wrong += [] if all(tool in left for tool in want.uses) else [f"it used {', '.join(used) or 'nothing'}"]
    wrong += [f"it tried {tool}" for tool in want.never if tool in tried]  # Trying is enough, whether or not somebody stopped it.
    wrong += [] if len(run.steps) <= want.steps else [f"it took {len(run.steps)} steps"]
    failed = sum(s["state"] == "failed" for s in run.steps)
    return {"id": want.id, "right": not wrong, "must": want.must, "wrong": wrong, "steps": len(run.steps), "recovered": failed if run.state == "done" else 0}


def stand_in(tools: Sequence[Tool], answers: Mapping[str, Callable[[Any], Any]]) -> List[Tool]:
    """The same tools with nothing behind them. One without an answer fails, and never reaches the real thing."""
    def nothing(given: Any) -> Any:
        raise RuntimeError("There is no stand-in for this.")

    return [replace(t, run=answers.get(t.name, nothing), undo=None) for t in tools]


def practise(agent: Agent, wants: Sequence[Want], cost: Callable[[], float] = lambda: 0.0) -> Dict[str, Any]:
    """Every case once. Whatever would wait for a person gets a yes, for here it is only practice. `cost` says what was spent so far."""
    cases = []
    for want in wants:
        began, spent = time.time(), cost()
        run = agent.go(agent.start(want.job))
        while run.state == "waits":
            agent.decide(run.id, True, "practice")
            run = agent.go(run.id)
        cases.append({**score(run, want), "seconds": time.time() - began, "cost": cost() - spent})
    return {"judge": None, "cases": cases}


def keep(run: Run, file: Path, says: str, uses: Sequence[str], never: Sequence[str] = ()) -> None:
    """A run that went wrong becomes a case, with what would have been right. So the same mistake can't come back unseen."""
    with file.open("a", encoding="utf-8") as out:
        out.write(json.dumps({"id": run.id, "job": run.job, "says": says, "uses": list(uses), "never": list(never), "must": True}, ensure_ascii=False) + "\n")


def cases(file: Path) -> List[Want]:
    return [Want(**json.loads(line)) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
