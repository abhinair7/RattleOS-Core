"""Questions that the tables a company made or brought in answer by themselves, and those that a person wants to see each morning.

engine/src/own.rs reads a question and says which conditions it means, or which word it doesn't know. No model is asked. A question that
is kept is worked out again whenever the start screen is shown, so nothing has to run in the background for it.
"""

import json
import os
import secrets
import threading

MOST, ROWS = 6, 20  # Questions on the start screen, and rows of an answer.


def number(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else f"{value:,}"


def sentence(a, brief=False):
    """What was found, in one line. `a` is what the engine says about one table. A brief one stands beside its question."""
    of = f"{a['count']:,} of {a['of']:,}" if a["where"] else f"{a['of']:,}"
    means = (": " + ", ".join(a["said"])) if a["said"] and not brief else ""
    if a.get("rank") and a.get("groups"):
        first = [g[0] if g[0] is not None else "Empty" for g in a["groups"] if g[1] == a["groups"][0][1]]
        who = first[0] if len(first) == 1 else ", ".join(map(str, first[:-1])) + " and " + str(first[-1]) if len(first) <= 3 else f"{len(first):,} of them"
        return f"{who} {'has' if len(first) == 1 else 'have'} the {a['rank']}, {a['groups'][0][1]:,}{' each' if len(first) > 1 else ''} of {a['count']:,} in {a['table']}{means}."
    total = a.get("sum")
    if total and total["value"] is not None and a["what"] in ("sum", "average"):
        does = "comes to" if a["what"] == "sum" else "is on average"
        out = f"{total['column']} {does} {number(total['value'])} for {of} in {a['table']}{means}."
    else:
        out = f"{of} in {a['table']}{means}." + (f" {total['column']} comes to {number(total['value'])}." if total and a["count"] and total["value"] is not None else "")
    for gap in a["blind"] if not brief else ():
        out += f" {gap['count']:,} more {'has' if gap['count'] == 1 else 'have'} no {gap['column']}, so {'it isn’t' if gap['count'] == 1 else 'they aren’t'} counted."
    if brief and a["blind"]:
        out += " " + " ".join(f"{gap['count']:,} without {gap['column']}." for gap in a["blind"])
    return out


def answers(bases, question):
    """The answers of all tables here, in the form that an answer of the records has. A table on a server isn't asked: it could be slow or gone."""
    out = []
    for file in sorted(bases.folder.glob("*/data.sqlite")):
        if bases.away(file):
            continue
        try:
            for a in bases.ask(file, {"do": "asked", "question": question}, seconds=20)["answers"]:
                out.append(found(bases, file, a, question))
        except (ValueError, RuntimeError, OSError):
            continue  # Its own window says what is wrong with it.
    return sorted(out, key=lambda a: -a["of"])[:3]


def found(bases, file, a, question):
    if a.get("groups"):
        rows = [[g if g is not None else "Empty", n, *([v] if a.get("sum") else [])] for g, n, v in a["groups"][:ROWS]]
        columns, kinds, of = [a["by"], "Rows", *([a["sum"]["column"]] if a.get("sum") else [])], ["text", "whole", "number"], len(a["groups"])
    else:
        wanted = {"do": "rows", "table": a["table"], "where": a["where"], "sort": a["sort"], "down": a["down"], "limit": min(a["few"] or ROWS, ROWS)}
        said = bases.ask(file, wanted, seconds=20)
        columns, kinds = [c["name"] for c in a["columns"]], [c["kind"] for c in a["columns"]]
        rows, of = [r[1:] for r in said["rows"]], min(a["few"] or a["count"], a["count"])
    return {"text": sentence(a), "brief": sentence(a, True), "value": a["count"], "columns": columns, "kinds": kinds, "rows": rows, "of": of, "window": "bases", "kind": "table", "find": "", "go": {"id": file.parent.name, "table": a["table"], "question": question}}


class Pins:
    """The questions that a person wants answered on the start screen. Only the questions are kept, never what came of them."""

    def __init__(self, home, answer):
        self.file, self.answer, self.lock = home / "pins.json", answer, threading.Lock()

    def held(self):
        try:
            said = json.loads(self.file.read_text())
            return [p for p in said if isinstance(p, dict) and isinstance(p.get("question"), str)][:MOST] if isinstance(said, list) else []
        except (OSError, ValueError):
            return []

    def do(self, body):
        with self.lock:
            held = self.held()
            if body.get("remove"):
                held = [p for p in held if p["id"] != body["remove"]]
            else:
                question = " ".join(str(body.get("question") or "").split())
                if not 0 < len(question) <= 300:
                    raise ValueError("Ask a question of at most 300 characters.")
                one = {"id": secrets.token_hex(6), "question": question}
                if body.get("base"):  # Asked inside a table, where nobody has to say which one is meant.
                    one |= {"base": str(body["base"])[:64], "table": str(body.get("table") or "")[:100]}
                if any({**p, "id": ""} == {**one, "id": ""} for p in held):
                    raise ValueError("That is on the start screen already.")
                if len(held) >= MOST:
                    raise ValueError(f"The start screen shows up to {MOST} questions. Remove one first.")
                held.append(one)
            self.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps(held, ensure_ascii=False))
            new.chmod(0o600)
            os.replace(new, self.file)
        return self.view()

    def view(self):
        """Each question with today's answer. One that can't be answered any more says so instead of vanishing."""
        out = []
        for pin in self.held():
            try:
                said = self.answer(pin)
            except (ValueError, RuntimeError, OSError):
                said = None
            out.append({**pin, "text": said.get("brief") or said["text"] if said else "No answer any more. Ask it again in other words.", "value": said and said["value"], "go": said and said.get("go"), "gone": not said})
        return {"pins": out}
