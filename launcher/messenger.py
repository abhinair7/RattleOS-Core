"""Mello in an app where people write to each other. It's the same Mello as on its own page: one message, a word for a yes, and "show me" for the rest.

What is written there goes through that app, so less is said there than here. Nothing about people, and nothing that a person keeps on this computer. A yes
there does only what can be taken back. For anything else Mello asks for a yes at the computer.
"""

import re
import time

from apps import business
from . import office, standing
from .reply import NO, SHOW, YES, plainly

HERE = "That stays on your computer, as you decided. Ask me there."
WHO = re.compile(r"(?i)\b(?:which|who|whom|list|what are|all)\b")
ROWS = 10


class Talk:
    """One conversation. `files` says whether the app takes a file."""

    def __init__(self, desk, files=False):
        self.desk, self.files = desk, files
        self.before = self.offer = self.rest = self.back = self.options = self.crew = None

    def say(self, text):
        """What Mello answers: {"text", "paper"}."""
        try:
            out = self.turn(" ".join(str(text).split())[:4000])
        except (ValueError, RuntimeError, business.Refused) as error:
            out = "That was too long ago. Say it once more, please." if "expired" in str(error) else str(error)
        return self.fit(out if isinstance(out, dict) else {"text": out})

    def fit(self, out):
        return {"text": HERE} if self.desk.names(out["text"]) else out

    def turn(self, text):
        t = plainly(text)
        if not t:
            return "I can only read text here."
        if not self.desk.ready():
            return "Set up your company at the computer first. Then ask me here."
        offer, rest, options = self.offer, self.rest, self.options
        if offer and YES.match(t):
            self.offer = None
            return offer()
        if offer and NO.match(t):
            self.offer = None
            return "All right."
        if SHOW.match(t) and rest:
            return rest
        if re.fullmatch(r"undo|take (?:it|that) back|take back", t):
            return self.undo()
        self.offer = self.rest = self.options = None
        return self.office(text) or self.records(text, options)

    # First what Mello does itself, as on its page.
    def office(self, text):
        a = self.desk.post("/api/desk/office", {"do": "ask", "text": text, "room": None, "job": None, "before": self.before and self.before["answer"]})
        if a.get("crew"):
            return "That’s something larger. Let’s go through it at your computer."
        return self.told(text, a) if a.get("say") else None

    def told(self, text, a):
        if a.get("private") or self.about_people(a.get("room")):
            return "I talk about people only at your computer."
        if a.get("mail") or a.get("specialist") or a.get("act") or a.get("erp") is not None or a.get("enter") or a.get("slack"):
            return "That needs your computer. Ask me there."
        self.before = {"ask": text, "answer": a["say"]}
        rows, letter = lined(a.get("rows") or []), a.get("letter")
        words = " ".join(filter(None, [a["say"], a.get("more")]))
        if rows and WHO.search(text):
            words, rows = f"{words}\n{rows}", ""
        self.rest = "\n\n".join(filter(None, [rows, a.get("how")])) or None
        if letter:
            words, self.rest = f"{words}\n\n{letter}", None
        if a.get("paper"):
            if a["paper"].get("kept"):
                return HERE
            if not self.files:
                return f"{words} The page itself is on your computer: ask me there."
            return {"text": words, "paper": a["paper"]}
        if change := a.get("change"):
            label = re.sub(r",? and open the answer$", "", change["label"])
            label = re.sub(r", (?=[^,]*$)", " and ", label)
            return self.ask(words, label, lambda: self.done(self.desk.confirm({"id": change["id"], "yes": True}), f"{change.get('done') or 'Done.'}{' The email above is ready for you to send.' if letter else ''}"))
        if a.get("next"):
            return self.ask(words, a["label"], lambda: self.turn(a["next"]))
        if a.get("asks"):
            words += "\n" + "\n".join(a["asks"][:4])
        return words

    def about_people(self, room):
        return bool(room) and any(r["id"] == room and set(office.STAFF) & {d if isinstance(d, str) else d["id"] for d in r["drawers"]} for r in office.rooms(self.desk))

    # Then the records and papers, a change, and last a model on this computer.
    def records(self, text, options):
        a = self.desk.say({"text": text, "context": {"waiting": False, "options": options, "before": self.before, "lean": None}})
        kind = a["kind"]
        if kind == "known":
            return self.told(text, a)
        if kind == "answer":
            self.before = {"ask": text, "answer": a["say"]}
            return " ".join(filter(None, [a["say"], a.get("more")]))
        if kind == "do":
            if not a.get("id"):
                return a["say"]
            if a.get("final") or not a.get("back", True):
                self.desk.confirm({"id": a["id"], "yes": False})
                return f"{a['label']}: that can’t be taken back, so I need your yes at the computer."
            what = ", ".join(f"{k}: {v}" for k, v in a["details"]) if len(a["details"]) > 1 else a["details"][0][1] if a["details"] else ""
            return self.ask(f"{a['label']}{f'. {what}' if what else ''}.", None, lambda: self.done(self.desk.confirm({"id": a["id"], "yes": True})))
        if kind in ("choose", "more") and a.get("options"):
            self.options, said = a["options"], a.get("question") or a["say"]
            self.before = {"ask": text, "answer": said}
            return said + "".join(f"\n{n}. {o['label']}" for n, o in enumerate(a["options"][:5], 1))
        if kind == "agent":
            return self.think(text, a)
        return str(a["say"]) if a.get("say") and kind == "help" else "That needs your computer. Ask me there."

    def think(self, text, a):
        """A model on this computer reads what the question needs. None elsewhere is asked from here."""
        near = "\n".join(a.get("near") or [])
        if not any(m["place"] == "here" for m in a.get("models") or []):
            return near or "Your records don’t say, and no model is set up on your computer that could tell."
        to = office.do(self.desk, {"do": "where", "text": text, "room": None})
        if self.about_people(to.get("room")):
            return "I talk about people only at your computer."
        for _ in range(40):  # Somebody at the computer may be waiting for an answer, and goes first.
            if not ((run := self.desk.post("/api/desk/agents", {"do": "run"})["run"]) and run["busy"]):
                break
            time.sleep(1)
        else:
            return "I’m still busy with another question. Ask me again in a moment."
        run = self.desk.post("/api/desk/agents", {"do": "spawn", "text": text, "before": self.before, "whole": True, **({"room": to["room"]} if to.get("room") else {})})["run"]
        mine, until = run["id"], time.monotonic() + 180
        while run and run["busy"] and run["id"] == mine and time.monotonic() < until:
            time.sleep(.3)
            run = self.desk.post("/api/desk/agents", {"do": "run"})["run"]
        if not run or run["id"] != mine or run["busy"] or run.get("failed"):
            return near or "I couldn’t work that out. Say it another way?"
        self.before, self.rest = {"ask": text, "answer": run["answer"][:1500]}, run.get("working") or None
        return run["answer"]

    def ask(self, words, label, go):
        self.offer = go
        gap = "\n\n" if "\n" in words else " "
        return f"{words}{gap}Shall I {label[0].lower()}{label[1:]}?" if label else f"{words}{gap}Yes or no?"

    def done(self, said, words=None):
        self.back = [r["change"] for r in said.get("all") or [] if "change" in r][::-1] or None
        return f"{words or said['done']}" + (" Say “undo” to take it back." if self.back else "")

    def undo(self):
        if not self.back:
            return "There is nothing to take back."
        held = business.propose_all(self.desk.file, [("take_back", {"change": c}) for c in self.back])
        said = self.desk.confirm({"id": self.desk.hold([(h[0], h[1], h[3]) for h in held], 60), "yes": True})
        self.back = None
        return said["done"] if len(held) == 1 else "Taken back."

    def due(self):
        """What somebody wanted to be told, when nobody looks at the page."""
        out = []
        for told in standing.due(self.desk):
            self.before, self.rest = {"ask": "", "answer": told["say"]}, "\n\n".join(filter(None, [lined(told["rows"]), told["how"]])) or None
            out.append(self.fit({"text": " ".join(filter(None, [told["say"], told["more"]]))})["text"])
        return out


def lined(rows):
    rows = [[str(c) for c in r if str(c)] for r in rows]
    return "\n".join(f"{r[0]}: {', '.join(r[1:])}" if len(r) > 1 else r[0] for r in rows[:ROWS]) + (f"\nand {len(rows) - ROWS} more" if len(rows) > ROWS else "")
