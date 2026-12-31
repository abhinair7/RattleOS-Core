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
DOES = {"ratio": "is", "sum": "comes to", "avg": "is on average", "max": "is at most", "min": "is at least"}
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
    if a.get("versus"):
        return compared(a, means, notes)
    if a.get("distinct") and not a.get("groups"):
        return f"{a['different']:,} different in {a['distinct']}, from {of} in {a['table']}{means}.{notes}"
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
        if few < a["count"]:
            out += f" Below {'is the one' if few == 1 else f'are the {few:,}'} with the {way} {a['sort']}."
        elif few > 1:  # All of them are there, so only their order is worth a word.
            out += f" The {way} {a['sort']} comes first."
    for gap in a["blind"] if not brief else ():
        out += f" {gap['count']:,} more {'has' if gap['count'] == 1 else 'have'} no {gap['column']}, so {'it isn’t' if gap['count'] == 1 else 'they aren’t'} counted."
    if brief and a["blind"]:
        out += " " + " ".join(f"{gap['count']:,} without {gap['column']}." for gap in a["blind"])
    return out


def named(who):
    """Up to three by their names, more by their number."""
    who = ["Empty" if w is None else str(w) for w in who]
    return who[0] if len(who) == 1 else f"{', '.join(who[:-1])} and {who[-1]}" if len(who) <= 3 else f"{len(who):,} of them"


def compared(a, means, notes):
    """The same figure in two times."""
    v, what = a["versus"], a["sum"]["column"] if a.get("sum") and a["what"] not in ("rows", "count") else "rows"
    first, then = v["said"]
    if a["by"] and v["more"] is not None:
        if not v["groups"]:
            return f"None in {a['by']} had {'more' if v['more'] else 'less'} {what} in {first} than in {then}, in {a['table']}{means}.{notes}"
        return f"{named([g[0] for g in v['groups']])} had {'more' if v['more'] else 'less'} {what} in {first} than in {then}, in {a['table']}{means}.{notes}"
    if a["by"]:
        return f"{what.capitalize()} in {first} and in {then} for each {a['by']}, in {a['table']}{means}.{notes}"
    _, x, y = v["groups"][0]
    x, y = x or 0, y or 0
    gap = f", {number(abs(x - y))} {'more' if x > y else 'less'}" + (f" ({abs(x - y) / abs(y):.0%})" if y else "") if x != y else ", the same"
    return f"{what.capitalize()} in {a['table']}: {number(x)} in {first} and {number(y)} in {then}{gap}{means.replace(': ', '. Counted where ', 1)}.{notes}"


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
    """An answer as a page shows it: a sentence, the rows, and how it was worked out."""
    if a.get("versus"):
        v = a["versus"]
        columns, kinds = [a["by"] or "", *(s.capitalize() for s in v["said"])], ["text", "number", "number"]
        rows, of = [["Empty" if a["by"] and g[0] is None else g[0] or "", *g[1:]] for g in v["groups"][:ROWS]] if a["by"] else [], len(v["groups"])
    elif a.get("groups") is not None:
        rows = [[g if g is not None else "Empty", n, *([v] if a.get("sum") else [])] for g, n, v in a["groups"][:min(a["few"] or ROWS, ROWS)]]
        columns, of = [a["step"].capitalize() if a["step"] else a["by"], "Rows", *([KIND.get(a["sum"]["is"], "") + a["sum"]["column"]] if a.get("sum") else [])], len(a["groups"])
        kinds = ["date" if not a["step"] and any(c["name"] == a["by"] and c["kind"] == "date" for c in a["columns"]) else "text", "whole", "number"]
    else:
        wanted = {"do": "rows", "table": a["table"], "where": a["where"], "sort": a["sort"], "down": a["down"], "limit": min(a["few"] or ROWS, ROWS)}
        said = bases.ask(file, wanted, seconds=20)
        columns, kinds = [c["name"] for c in said["columns"]], [c["kind"] for c in said["columns"]]
        rows, of = [r[1:] for r in said["rows"]], min(a["few"] or a["count"], a["count"])
    return {"text": sentence(a), "brief": sentence(a, True), "value": a["count"], "columns": columns, "kinds": kinds, "rows": rows, "of": of, "window": "bases", "kind": "table", "find": "", "apart": a["apart"], "go": {"id": file.parent.name, "table": a["table"], "question": question, **({"all": True} if a["path"] else {})}}


def plain(told):
    """What a query does, one thing at a time, in the words of the tables."""
    out = [f"{told['rows']}, with {named([t for t in told['of'] if t != told['rows']])}"] if told["rows"] and len(set(told["of"])) > 1 else [told["rows"]] if told["rows"] else []
    out += told["only"]
    if told["per"]:
        out.append(f"for each {' and '.join(told['per'])}")
    if told["having"]:
        out.append(f"only where {told['having']}")
    if told["order"]:
        by, down = told["order"][0]
        out.append(f"the {'highest' if down else 'lowest'} {by[4:] if by.startswith('the ') else by} first" + (f", {told['few']:,} of them" if (told["few"] or 0) > 1 else ", only that one" if told["few"] else ""))
    return out


def queried(file, a, question):
    """The answer of a query as a page shows it."""
    told, rows, of, titles = a["told"], a["rows"], a["of"], a["columns"]
    shown = lambda v: "Empty" if v is None else ("yes" if v else "no") if isinstance(v, bool) else number(v) if isinstance(v, (int, float)) else str(v)  # noqa: E731
    value = rows[0][-1] if rows else None
    if not rows:
        text = "None fit."
    elif len(rows) == 1 and len(titles) == 1 and told["summed"] and not told["per"]:
        text = f"{titles[0]}: {shown(value)}."
    elif told["few"] and told["per"] and len(titles) > 1:
        text = f"{named([shown(r[0]) for r in rows])}: {shown(value)}."
    elif len(rows) <= 3 and not told["summed"]:
        text = f"{named([' '.join(shown(v) for v in r[:2]) for r in rows])}."
    elif told["per"] and len(titles) > 1:
        text = f"{titles[-1]} for each {titles[0]}."
    elif len(rows) == 1:
        text = ", ".join(f"{t}: {shown(v)}" for t, v in zip(titles, rows[0])) + "."
    else:
        text = f"{of:,} fit."
    kinds = [k if k in ("date", "number", "whole", "yes") else "text" for k in a["kinds"]]
    return {"text": text, "brief": text, "value": value if isinstance(value, (int, float)) else of, "columns": titles, "kinds": kinds, "rows": rows[:ROWS], "of": of, "window": "bases", "kind": "table", "find": "", "apart": a["apart"],
            "go": {"id": file.parent.name, "table": told["rows"] or "", "question": question, "all": True, "sql": a["asked"], "was": a["day"]}}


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
                    if body.get("sql"):  # Written down once, by a model or by hand. So no model is needed for it again.
                        one |= {"sql": str(body["sql"])[:20_000], "was": str(body.get("was") or "")[:10]}
                    if body.get("list") is True:  # A list that was handed over. See given.py.
                        one |= {"list": True, **({"due": str(body["due"])[:200]} if body.get("due") else {}), **({"dates": body["dates"]} if body.get("dates") in ("day", "month") else {})}
                if isinstance(body.get("place"), dict):  # A table in the company's own database. See theirs.py, which checked the place. No password is in it.
                    one |= {"list": True, "place": body["place"], "table": str(body["table"])[:200], "schema": str(body.get("schema") or "")[:200]}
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
