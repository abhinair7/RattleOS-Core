"""An agent in LangGraph with the same tools as agent.py: it thinks, asks a person before it changes anything, acts, and looks at what came back. Its state lies in
a checkpoint after each step, so it goes on after a week or a crash. The steps are plain functions, and only `build` needs LangGraph.

LangGraph runs a step again from its beginning if it was cut off. So the question to a person stands in a step of its own, and a change is claimed before it is made:
if the claim is there already, nobody knows whether it happened, and a person has to say.

    from langgraph.checkpoint.sqlite import SqliteSaver          (or PostgresSaver, if several computers work on it)
    with SqliteSaver.from_conn_string("runs.sqlite") as saver:
        agent, at = build(model, tools, Claims(Path("claims.sqlite")), saver), {"configurable": {"thread_id": "refund-7"}, "recursion_limit": 100}
        agent.invoke({"job": "Pay order 7 back", "run": "refund-7"}, at)       stops, and shows the change under "__interrupt__"
        agent.invoke(Command(resume=True), at)                                 goes on after a yes"""

from __future__ import annotations

from contextlib import closing
import json
import operator
from pathlib import Path
import sqlite3
from typing import Annotated, Any, Callable, Dict, List, Sequence, TypedDict

from pydantic import BaseModel, ValidationError

from ..agent import RULES, line
from ..tools import Tool


class State(TypedDict, total=False):
    job: str
    run: str
    steps: Annotated[List[Dict[str, Any]], operator.add]  # Each step is added, and none is ever changed.
    move: Dict[str, Any]
    end: str  # done, asks (for a fact), person (somebody has to look) or stopped
    said: str


class Claims:
    """Who did what, once. It lies outside the checkpoint, since that is written only after a step."""

    def __init__(self, file: Path) -> None:
        self.file = file
        with closing(sqlite3.connect(file)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS claims(key TEXT PRIMARY KEY)")

    def __call__(self, key: str) -> bool:
        with closing(sqlite3.connect(self.file, timeout=30)) as db, db:
            return db.execute("INSERT OR IGNORE INTO claims VALUES(?)", (key,)).rowcount == 1


class Steps:
    def __init__(self, model: Callable[[str, str], str], tools: Sequence[Tool], claim: Callable[[str], bool], ask: Callable[[Any], Any], most: int = 20, facts: Callable[[], Sequence[str]] = tuple) -> None:
        """`facts` is what it remembers over many jobs, such as lambda: [i.value["text"] for i in store.search(("north", "facts"))]. A person can read and correct it there."""
        self.model, self.tools, self.claim, self.ask, self.most, self.facts = model, {t.name: t for t in tools}, claim, ask, most, facts

    def think(self, state: State) -> State:
        steps = state.get("steps", [])
        if len(steps) >= self.most:
            return {"end": "stopped", "said": f"It reached its limit after {len(steps)} steps."}
        if len(steps) >= 3 and all(s["state"] == "failed" for s in steps[-3:]):
            return {"end": "person", "said": f"Three steps in a row failed. The last one: {steps[-1]['result']}"}
        about = json.dumps([t.schema() for t in self.tools.values()])
        past = [f"{n}. {s['tool']} {json.dumps(s['given'])}: {s['state']}. {s['result'] if n > len(steps) - 3 else s['result'][:200]}" for n, s in enumerate(steps, 1)]
        said = self.model(f"{RULES}\n\nTools: {about}", "\n".join(map(line, [f"Job: {state['job']}", *(f"Known: {f}" for f in self.facts()), *past])))
        name, given = "answer", {}
        try:
            move = json.loads(said[said.index("{"):said.rindex("}") + 1])
            for end, key in (("done", "done"), ("person", "person"), ("asks", "ask")):
                if key in move:
                    return {"end": end, "said": str(move[key])}
            name, given = str(move["use"]), move.get("with") or {}
            checked = self.tools[name].takes.model_validate(given)
            return {"move": {"tool": name, "given": checked.model_dump(mode="json"), "plan": str(move.get("plan", ""))[:300], "why": self.tools[name].waits(checked)}}
        except ValidationError as error:
            why = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        except KeyError:
            why = f"There is no such tool. There are: {', '.join(self.tools)}"
        except (ValueError, TypeError, AttributeError):
            why = "That wasn't one JSON object."
        return {"move": {}, "steps": [{"tool": name, "given": given, "state": "failed", "result": why}]}

    def approve(self, state: State) -> State:
        """Nothing stands before the question, because all of this runs again when the answer comes."""
        move = state["move"]
        if self.ask(move) is True:
            return {"move": {**move, "yes": True}}
        return {"move": {}, "steps": [{**self.line(move), "state": "refused", "result": "A person said no."}]}

    def act(self, state: State) -> State:
        move = state["move"]
        tool = self.tools[move["tool"]]
        if self.why(move) and not self.claim(f"{state['run']} {len(state.get('steps', []))}"):
            return {"move": {}, "end": "person", "said": f"I was cut off during {tool.name} with {json.dumps(move['given'])}. Did it happen?"}
        try:
            result, how = json.dumps(tool.run(tool.takes.model_validate(move["given"])), ensure_ascii=False, default=str), "done"
        except Exception as error:  # The model reads it, and tries another way.
            result, how = f"{type(error).__name__}: {error}"[:500], "failed"
        return {"move": {}, "steps": [{**self.line(move), "state": how, "result": result}]}

    @staticmethod
    def line(move: Dict[str, Any]) -> Dict[str, Any]:
        return {"tool": move["tool"], "given": move["given"]}

    def why(self, move: Dict[str, Any]) -> str:
        """Why this needs a yes, or nothing. It is asked of the tool each time, and not read from the checkpoint."""
        tool = self.tools[move["tool"]]
        return tool.waits(tool.takes.model_validate(move["given"]))

    def way(self, state: State) -> str:
        """Where it goes from each step. What needs a yes and has none can only go to a person."""
        move = state.get("move") or {}
        return "end" if state.get("end") else "think" if not move else "act" if move.get("yes") or not self.why(move) else "approve"


def build(model: Callable[[str, str], str], tools: Sequence[Tool], claim: Callable[[str], bool], saver: Any, **more: Any) -> Any:
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    steps, graph = Steps(model, tools, claim, interrupt, **more), StateGraph(State)
    for name in ("think", "approve", "act"):
        graph.add_node(name, getattr(steps, name))
        graph.add_conditional_edges(name, steps.way, {"think": "think", "approve": "approve", "act": "act", "end": END})
    graph.add_edge(START, "think")
    return graph.compile(checkpointer=saver)


class Task(BaseModel):
    job: str


def helper(name: str, about: str, model: Callable[[str, str], str], tools: Sequence[Tool]) -> Tool:
    """A second agent as a tool of the first, for work that takes much reading. It hands back only its result, and it can't change anything."""
    if any(t.changes or t.dear for t in tools):  # Nobody is there to say yes.
        raise ValueError("A helper only reads, and nothing dear.")

    def work(given: Task) -> str:
        out = build(model, tools, lambda key: True, None).invoke({"job": given.job, "run": name}, {"recursion_limit": 100})
        if out.get("end") != "done":
            raise RuntimeError(f"{name} didn't finish: {out.get('said')}")
        return str(out["said"])

    return Tool(name, about, Task, work)
