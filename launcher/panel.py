"""The panel in the browser: what somebody sees on any page, looked up in the company's own records.

A panel is paired once with a code that RattleOS shows, and gets a key of its own. It can look things up and ask, and it can change nothing,
start no agent, and read nothing about people. The text of a page, and what somebody types, is only compared with the names and numbers in the records. It never
reaches a model, so a page can't tell one what to do.
"""

from pathlib import Path
import re
import secrets
import threading
import time

from apps import business
from . import beside, office, ontology
from .browsers import Browsers

LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # Without those that look alike.
LASTS, TRIES, USUAL = 300, 5, 4180
ORIGIN = re.compile(r"chrome-extension://[a-p]{32}")


class Panel:
    def __init__(self, desk):
        self.desk, self.lock, self.code = desk, threading.Lock(), None  # The code, until when it counts, and how many wrong ones may still come.
        self.keys = Browsers(desk.profile / "panel")
        self.held = None, {}  # Orders and invoices by number, until the records change.

    # What a person does in RattleOS
    def do(self, body, port):
        what = body.get("do")
        if what == "code":
            with self.lock:
                word = "".join(secrets.choice(LETTERS) for _ in range(8))
                self.code = [word, time.monotonic() + LASTS, TRIES]
            return {"code": f"{word[:4]}-{word[4:]}" + ("" if port == USUAL else f":{port}"), "minutes": LASTS // 60}
        if what == "out" and isinstance(body.get("which"), str):
            self.keys.out("", body["which"])
        elif what != "view":
            raise ValueError("Unknown request")
        return {"panels": self.keys.view()}

    # What a panel does
    def pair(self, given, agent, port):
        with self.lock:
            if not self.code or time.monotonic() > self.code[1]:
                self.code = None
                raise ValueError("That code has run out. Get a new one in Mellobell.")
            if not isinstance(given, str) or not secrets.compare_digest(given.encode(), self.code[0].encode()):
                self.code[2] -= 1
                self.code = self.code if self.code[2] else None
                raise ValueError("That isn’t the code that Mellobell shows.")
            self.code = None  # It works once.
        return self.keys.let(agent, port, "panel")

    def answer(self, body):
        what, text = body.get("do"), body.get("text")
        if not self.desk.ready():
            raise ValueError("Set up the company in Mellobell first.")
        if what == "write":
            return {"things": beside.look(text, self.one, office.money(self.desk)) if isinstance(text, str) else []}
        read = office.reader(self.desk)
        if what == "around":
            return {"say": None, **self.things([(body.get("kind"), ontology.one(body.get("kind"), body.get("id"), read))], read)}
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Select some text, or ask something.")
        if what == "look":
            found = ontology.look(text, read)
            return self.things(found, read) if found else {"say": "Nothing in your records goes by that."}
        if what != "ask":
            raise ValueError("Unknown request")
        return self.ask(text[:4000], read)

    def one(self, kind, number):
        """An order or an invoice by its number. Somebody who writes pauses often, so the records are read again only after they changed."""
        files = [Path(f"{self.desk.file}{end}") for end in ("", "-wal")]
        stamp = [(s.st_mtime_ns, s.st_size) for s in (f.stat() for f in files if f.exists())]
        with self.lock:
            if self.held[0] != stamp:
                self.held = stamp, {(k, r["id"]): r for k in ("order", "invoice") for r in business.run(self.desk.file, f"{k}s", {})}
            return self.held[1].get((kind, number))

    def ask(self, text, read):
        rooms = {r["id"]: r for r in office.view(self.desk)["rooms"]}
        by = lambda room: {"who": rooms[room]["who"], "room": rooms[room]["name"]} if room in rooms else {}  # noqa: E731
        if (plan := office.do(self.desk, {"do": "plan", "text": text}))["plan"]:
            p = plan["plan"]
            return {**by(plan["room"]), "say": f"I’d start with “{p['name']}”." if p.get("name") else p["say"], "how": p.get("why", ""), "open": True}
        to = (office.where(self.desk, text, read=read) or {}).get("room")
        if to and set(office.STAFF) & {d["id"] for d in rooms[to]["drawers"]}:
            return {**by(to), "say": "I talk about people only inside Mellobell.", "open": True}
        if (a := office.known.answer(self.desk, text, read, office.money(self.desk))):
            home = next((i for i, r in rooms.items() if a["drawer"] in {d["id"] for d in r["drawers"]}), None)
            return {**by(home), **{k: a[k] for k in ("say", "rows", "how")}}
        if found := ontology.look(text, read):
            if len(text.split()) <= 6:
                return self.things(found, read)
        meant = self.desk.say({"text": text})
        if meant["kind"] == "answer":
            return {**by(to), "say": meant["say"]}
        if meant["kind"] == "do":
            return {**by(to), "say": "Here I only look things up. Do that in Mellobell.", "open": True}
        return {**by(to), "say": "That takes more than looking it up. Ask it in Mellobell.", "open": True, **({"things": self.things(found, read)["things"]} if found else {})}

    def things(self, found, read):
        money = office.money(self.desk)
        out = [{**{k: v for k, v in office.around(self.desk, kind, r["id"], read).items() if k in ("kind", "id", "name", "links")}, "line": line(kind, r, money)} for kind, r in found]
        return {"say": f"{len(out)} things of yours are in this text." if len(out) > 1 else "This is in your records.", "things": out}


def line(kind, r, money):
    """What matters about a record, in one line."""
    if kind == "invoice":
        return f"{money(r['total'])}, {'paid' if r['status'] == 'paid' else ('overdue, due ' if r['status'] in ('late', 'overdue') else 'due ') + ontology.near(r['due'])}. {r['customer']}."
    if kind == "order":
        return f"{money(r['total'])}, {r['status']}, ordered {ontology.near(r['day'])}. {r['customer']}."
    if kind == "purchase":
        return f"{money(r['total'])}, {'late' if r['late'] else r['status']}, ordered {ontology.near(r['day'])}."
    if kind == "job":
        return f"{r['product']}, {'finished' if r['finished'] else 'still open'}."
    if kind == "machine":
        return f"Stands still: {r['stopped'].rstrip('.')}." if r["stopped"] else "Running."
    if kind == "product":
        return f"{r['stock']:,} in stock, {money(r['price'])} each."
    if kind == "material":
        return f"{r['stock']:,g} {r['unit']} in stock{', running low' if r['low'] else ''}."
    return "A customer of yours." if kind == "customer" else "A supplier of yours."
