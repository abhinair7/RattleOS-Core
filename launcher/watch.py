"""Questions that the tables a company made or brought in answer by themselves, and those that a person wants to see each morning.

engine/src/own.rs reads a question and says which conditions it means, or which word it doesn't know. No model is asked. A question that
is kept is worked out again whenever the start screen is shown, so nothing has to run in the background for it.
"""

import json
import math
import os
import secrets
import threading

MOST, ROWS = 6, 20  # Questions on the start screen, and rows of an answer.
DOES = {"sum": "comes to", "avg": "is on average", "max": "is at most", "min": "is at least"}
KIND = {"avg": "Average ", "max": "Highest ", "min": "Lowest "}


def number(value):
    """Two places, and for what is small as many as it takes to say something: 0.0042."""
    if not isinstance(value, float):
        return f"{value:,}"
    places = 2 if not value or abs(value) >= 1 else min(9, 1 - math.floor(math.log10(abs(value))))
    return f"{value:,.{places}f}".rstrip("0").rstrip(".")


def sentence(a, brief=False):
    """What was found, in one line. `a` is what the engine says about one table. A brief one stands beside its question."""
    of = f"{a['count']:,} of {a['of']:,}" if a["where"] else f"{a['of']:,}"
    means = (": " + ", ".join(a["said"])) if a["said"] and not brief else ""
    notes = "".join(" " + n for n in a["notes"]) if not brief else ""
    total = a.get("sum")
    if a.get("rank") and a.get("groups"):
        at = 2 if a["rank"] in ("highest", "lowest") else 1  # What the rows of each come to, or how many there are.
        best = a["groups"][0][at]
        if best is None:
            return f"No {total['column']} is known for {of} in {a['table']}{means}.{notes}"
        first = [g[0] if g[0] is not None else "Empty" for g in a["groups"] if g[at] == best]
        one = len(first) == 1
        who = first[0] if one else ", ".join(map(str, first[:-1])) + " and " + str(first[-1]) if len(first) <= 3 else f"{len(first):,} of them"
        if at == 1:
            return f"{who} {'has' if one else 'have'} the {a['rank']}, {best:,}{'' if one else ' each'} of {a['count']:,} in {a['table']}{means}.{notes}"
        whole = f" of {number(total['value'])}" if a["what"] == "sum" and total["value"] else " on average" if a["what"] == "average" else ""
        return f"{who} {'has' if one else 'have'} the {a['rank']} {total['column']}, {number(best)}{'' if one else ' each'}{whole}, in {a['table']}{means}.{notes}"
    if total and total["value"] is not None and a["what"] not in ("rows", "count"):
        more = "".join(f" and {t['column']} {'to' if t['is'] == 'sum' else DOES[t['is']]} {number(t['value'])}" for t in a["also"] if t["value"] is not None)
        out = f"{total['column']} {DOES[total['is']]} {number(total['value'])}{more} for {of} in {a['table']}{means}."
    else:
        out = f"{of} in {a['table']}{means}." + (f" {total['column']} comes to {number(total['value'])}." if total and a["count"] and total["value"] is not None else "")
    out += notes
    if a.get("sort") and a["count"] and not a.get("groups") and not brief:
        few, dated = min(a["few"] or ROWS, a["count"]), any(c["name"] == a["sort"] and c["kind"] == "date" for c in a["columns"])
        way = ("latest" if a["down"] else "earliest") if dated else "highest" if a["down"] else "lowest"
        out += f" Below {'is the one' if few == 1 else f'are the {few:,}'} with the {way} {a['sort']}."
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
        rows = [[g if g is not None else "Empty", n, *([v] if a.get("sum") else [])] for g, n, v in a["groups"][:min(a["few"] or ROWS, ROWS)]]
        columns, of = [a["step"].capitalize() if a["step"] else a["by"], "Rows", *([KIND.get(a["sum"]["is"], "") + a["sum"]["column"]] if a.get("sum") else [])], len(a["groups"])
        kinds = ["date" if not a["step"] and any(c["name"] == a["by"] and c["kind"] == "date" for c in a["columns"]) else "text", "whole", "number"]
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
