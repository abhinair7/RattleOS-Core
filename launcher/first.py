"""The first minutes with a company: one question about the work, a few sign-ins and one key, and then Mellobell tries itself before it says that it is ready.

What is offered depends on the work. Nothing is asked twice, and everything can be left out: whoever has none of it hands over a file, or just begins.
"""

from datetime import date
import json
import re
import time

from apps import ask as records

from . import known, office, services
from .ontology import THINGS
from .parts import SOURCES
from .people import TRIES
from .workbench import replace

ERP = r"suppl|purchas|buyer|procure|logist|warehouse|operation|produc|plant|sales|financ|account|controller|cfo|ceo|coo|owner|founder|director|manager|service"
PARTS = r"suppl|purchas|buyer|procure|hardware|electronic|pcb|component"
WORK = re.compile(r"(?i)^(?:i(?:’|')?m (?:the |an? |in )?|i am (?:the |an? |in )?|i work (?:as |in )(?:the |an? )?|my (?:work|job) is )?(?P<work>[a-z][a-z ,&/-]{1,58}?)[.!]?$")
KNOWN = re.compile(rf"(?i)\b(?:{ERP}|{PARTS}|{'|'.join(s['work'] for s in services.ALL)}|hr\b|human|nurse|doctor|lawyer|teacher|technician|machinist|office)")
MOST = 3  # Services that are offered at first. All others can be asked for by name.


class First:
    def __init__(self, desk):
        self.desk, self.file = desk, desk.home / "first.json"

    def load(self):
        try:
            held = json.loads(self.file.read_text())
            return held if isinstance(held, dict) and isinstance(held.get("work"), str) else {}
        except (OSError, ValueError):
            return {}

    def view(self):
        held = self.load()
        return {"work": held.get("work"), "steps": self.steps(held["work"]) if held else [], "ready": held.get("ready")}

    def steps(self, work):
        """What this work usually rests on, and what of it is there already."""
        fits, erp, now = lambda words: re.search(rf"(?i)\b(?:{words})", work), self.desk.erp.view()["held"], self.desk.services.view()
        out = [{"kind": "erp", "name": erp["name"] if erp else "Your ERP", "about": "Orders, stock and purchases, with one key that may only read", "done": bool(erp and erp["on"])}] if erp or fits(ERP) else []
        out += [{"kind": "mail", "id": m["id"], "name": m["name"], "about": m["about"], "done": self.desk.mail.load() is not None} for m in self.desk.mail.view()["makers"] if m["ready"] or self.desk.mail.load()]  # Nothing is offered that can’t be done yet.
        held = self.desk.parts.load()
        out += [{"kind": "parts", "id": k, "name": s["name"], "about": "Stock, prices and replacements for a part", "keys": s["keys"], "where": s["where"], "done": k in held} for k, s in SOURCES.items()] if fits(PARTS) else []
        state = {s["id"]: s["state"] for s in now["services"]}
        likely = [s for s in services.ALL if state[s["id"]] != "out"] + [s for s in services.ALL if state[s["id"]] == "out" and fits(s["work"])]
        return out + [{"kind": "service", "id": s["id"], "name": s["name"], "about": f"{s['about']}, with your sign-in there", "done": state[s["id"]] == "ready"} for s in likely[:MOST]]

    def do(self, body):
        what = body.get("do", "view")
        if what == "begin":
            m = WORK.match(" ".join(str(body.get("work") or "").split()))
            if not m or not KNOWN.search(m["work"]):
                raise ValueError("Say it in a word or two, such as supply chain, finance or customer service.")
            replace(self.file, {"work": m["work"].strip(), "began": time.time(), "ready": None})
        elif what == "ready":
            return self.ready()
        elif what != "view":
            raise ValueError("Unknown action")
        return self.view()

    def ready(self):
        """It counts what it knows in two ways and compares. Only then does it say that it is ready, and what it couldn't settle."""
        held, read, knows, right, wrong = self.load(), office.reader(self.desk), [], 0, []
        for kind, (question, name, counts) in TRIES.items():
            if not name or not (rows := read(name)):
                continue
            knows.append(f"{len(rows):,} {(THINGS[kind].one if len(rows) == 1 else THINGS[kind].many).lower()}")
            said = records.READY.ask(self.desk.file, question)["answers"]
            if said and said[0]["value"] == sum(map(counts, rows)):
                right += 1
            else:
                wrong.append(THINGS[kind].many.lower())
        reach = [s["name"] for s in self.desk.services.view()["services"] if s["state"] == "ready"] + [SOURCES[k]["name"] for k in self.desk.parts.load()]
        took = max(1, round((time.time() - held.get("began", time.time())) / 60))
        more = [f"I know {known.listed(knows)}." if knows else "I know nothing of the company’s records yet, so tell me things, or hand me a file at any time.", f"I can look things up in {known.listed(reach)}." if reach else "",
                f"I asked myself {right + len(wrong)} questions and got {'all of them' if not wrong else right} right." if knows else "", f"I’m not sure yet about {known.listed(wrong)}." if wrong else ""]
        said = {"say": f"I’m ready. It took {took} {'minute' if took == 1 else 'minutes'}.", "more": " ".join(filter(None, more)), "knows": len(knows), "wrong": len(wrong)}
        if held:
            replace(self.file, {**held, "ready": date.today().isoformat()})
        return said
