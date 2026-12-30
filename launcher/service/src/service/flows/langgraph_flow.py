"""LangGraph, for steps that wait for a person and go on afterwards. Find, draft, ask a person, send. The draft waits as long as it has to, also over a
restart if the saver writes to a disk."""

from __future__ import annotations

from typing import Any, Callable, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .. import rag
from ..model import Model


class State(TypedDict, total=False):
    question: str
    draft: str
    known: bool
    sent: bool


def build(papers: rag.Papers, model: Model, send: Callable[[str], None], saver: Any = None) -> Any:
    def draft(state: State) -> State:
        answer = rag.ask(papers, model, state["question"])
        return {"draft": answer.text, "known": answer.known, "sent": False}

    def approve(state: State) -> Command:
        said = interrupt({"question": state["question"], "draft": state["draft"]})  # It stops here until a person answers.
        return Command(goto="send" if said is True else END)

    def out(state: State) -> State:
        send(state["draft"])
        return {"sent": True}

    graph = StateGraph(State)
    graph.add_node("draft", draft)
    graph.add_node("approve", approve, destinations=("send", END))
    graph.add_node("send", out)
    graph.add_edge(START, "draft")
    graph.add_conditional_edges("draft", lambda s: "approve" if s["known"] else END, ["approve", END])  # Nothing known, nothing sent.
    graph.add_edge("send", END)
    return graph.compile(checkpointer=saver or InMemorySaver())


# flow = build(papers, model, send)
# at = {"configurable": {"thread_id": "mail-17"}}
# flow.invoke({"question": "..."}, at)          stops, and shows the draft under "__interrupt__"
# flow.invoke(Command(resume=True), at)         goes on after a person said yes
