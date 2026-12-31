"""What no AI may do here, whatever the rules of a single app say: send something out of this computer, or work at all if a person
turned it off.

Both are kept in one file beside the company's records. A file that can't be read counts as the strict answer, so breaking it opens
nothing. Here is also the list of everything else that a person decided about AI, one sentence for each, which goes into the change log.
"""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import shlex
import sqlite3
import sys
import threading
from urllib.parse import urlsplit

from apps import business
from .workbench import replace

MOST = 500  # Models with a rule of their own.
NAMED = 12  # Tools of a connection that a sentence names. For the others it has a fingerprint, so that a change to them shows too.
OUT = "AI sends nothing out of this computer"
BROKEN = "bounds.json can't be read. Until you set these rules again, nothing leaves this computer and no AI works here."


class Bounds:
    def __init__(self, home):
        self.file, self.lock = Path(home) / "bounds.json", threading.RLock()

    def read(self):
        try:
            held = json.loads(self.file.read_text())
            if set(held) != {"sealed", "fresh", "models"} or not all(type(v) is bool for v in (held["sealed"], held["fresh"], *held["models"].values())):
                raise ValueError("These aren't rules.")
            return {**held, "trouble": None}
        except FileNotFoundError:
            return {"sealed": False, "fresh": True, "models": {}, "trouble": None}
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            return {"sealed": True, "fresh": False, "models": {}, "trouble": BROKEN}

    def sealed(self):
        return self.read()["sealed"]

    @staticmethod
    def on(model, held):
        """Whether a person let this model in. One of an outside company never is by itself, not even if its program is on this computer."""
        return held["models"].get(model["id"], held["fresh"] and not model.get("cloud"))

    def against(self, model, held=None):
        """Why this model may not work here, in words, or None."""
        held = held or self.read()
        if held["trouble"]:
            return held["trouble"]
        name = model.get("label") or model["id"]
        if held["sealed"] and model["remote"]:
            return f"{OUT}, and {name} runs elsewhere. Pick a model here, or change that in Permissions."
        if not self.on(model, held):
            if model.get("cloud") and model["id"] not in held["models"]:
                return f"{name} isn’t part of Mellobell. What you ask it would leave this computer. If you want that, let it in, in Permissions."
            return f"{name} is turned off. Turn it on in Permissions." if model["id"] in held["models"] else f"{name} is new. It waits until you let it in, in Permissions."
        return None

    def change(self, body, models):
        """Set one rule. `models` are the ones that are there. Returns whether AI may do less than before."""
        with self.lock:
            held = self.read()
            held.pop("trouble")
            was = json.loads(json.dumps(held))
            what = set(body)
            if what == {"sealed"} and type(body["sealed"]) is bool:
                held["sealed"] = body["sealed"]
            elif what == {"fresh"} and type(body["fresh"]) is bool:
                if held["fresh"] and not body["fresh"]:  # What is here now goes on working. Only what comes later waits.
                    held["models"] = {**{m["id"]: True for m in models if not m.get("cloud")}, **held["models"]}
                held["fresh"] = body["fresh"]
            elif what == {"model", "on"} and type(body["on"]) is bool and body["model"] in {m["id"] for m in models} | set(held["models"]):
                held["models"][body["model"]] = body["on"]
            else:
                raise ValueError("That isn't a rule.")
            if len(held["models"]) > MOST:
                raise ValueError(f"Mellobell keeps rules for at most {MOST} models.")
            self.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            replace(self.file, held)
            return held["sealed"] > was["sealed"] or held["fresh"] < was["fresh"] or any(self.on(m, was) and not self.on(m, held) for m in models)


def alone(home):
    """For a session that a person starts in a terminal. It would talk to others without any gate, so while nothing may leave it doesn't start."""
    if Bounds(home).sealed():
        sys.exit(f"{OUT}, and a session in the terminal can do that by itself. Change that in Permissions, then start it again.")


def carry(desk, to):
    """Fill the folder of a company that takes the place of the example. What a person forbade goes along, and nothing that they allowed does."""
    desk.allow([name for name in desk.allowed() if not business.OPERATIONS[name][1]])  # Kept outside of the company's folder, so it would stay in force.
    to.mkdir(mode=0o700)

    def whole(file):  # As it is. One that can't be read counts as the strict answer there too.
        if file.is_file():
            (to / file.name).touch(mode=0o600)
            (to / file.name).write_bytes(file.read_bytes())
    whole(desk.bounds.file)
    try:
        held = desk.links.load()
        replace(to / desk.links.file.name, {"apps": {app: {"private": True} for app in held["apps"] if desk.links.own(app, held)["private"]}})
    except ValueError:
        whole(desk.links.file)
    if desk.spend.file.is_file():  # The limits, and what this month has cost already.
        (to / desk.spend.file.name).touch(mode=0o600)
        with closing(sqlite3.connect(desk.spend.file)) as old, closing(sqlite3.connect(to / desk.spend.file.name)) as new:
            old.backup(new)
    replace(to / "stays.json", [kind for kind, much in desk.holds_back().items() if much == "all"])


def stay(home):
    """Which kinds of records stayed on this computer in the example, so that they do from the first moment of the company that follows it."""
    try:
        held = json.loads((home / "stays.json").read_text())
        return sorted({"customer", "supplier"} & set(held)) if type(held) is list and set(held) <= {"customer", "supplier"} else ["customer", "supplier"]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError):  # Nobody can say what it was, so all of them stay.
        return ["customer", "supplier"]


# Every decision about AI, in words


def both(names):
    names = list(names)
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def where(c):
    """Where a connection goes: the computer or the program, and nothing else of its address, because that can hold a key."""
    if c["kind"] == "ready":
        return c.get("folder") or (urlsplit(c["target"]).hostname if c.get("target") else None)
    if c["kind"] == "program":
        try:
            return Path(shlex.split(c["target"])[0]).name
        except (ValueError, IndexError):
            return "a program"
    return urlsplit(c["target"]).hostname


def unasked(c):
    """The tools of a connection that work without asking."""
    names = sorted(n for n, t in c["tools"].items() if t["mode"] == "allow")
    more = len(names) - NAMED
    return f"These work without asking: {', '.join(names[:NAMED])}{f', and {more} more ({hashlib.sha256(chr(10).join(names).encode()).hexdigest()[:8]})' if more > 0 else ''}." if names else "It asks before everything."


def decided(desk):
    """Everything that a person decided about AI here, as {rule: what it says}. What is as RattleOS comes isn't in it."""
    held, out, app = desk.bounds.read(), {}, lambda name: name.capitalize()
    if desk.halted():
        out["stopped"] = "All AI is stopped."
    if held["trouble"]:
        out["broken"] = "The file with these rules can't be read, so the strictest hold."
    if held["sealed"]:
        out["leaves"] = f"{OUT}."
    if not held["fresh"]:
        out["fresh"] = "A new AI model waits until a person lets it in."
    out.update({f"model/{ident}": f"{ident} may {'' if on else 'not '}work here." for ident, on in held["models"].items()})
    allowed = desk.allowed()
    for name, (_, changes, label, *_) in business.OPERATIONS.items():
        if changes and name in allowed:
            out[f"do/{name}"] = f"AI may do this without asking: {label}."
        elif not changes and name not in allowed:
            out[f"do/{name}"] = f"AI may not do this: {label}."
    try:
        links = desk.links.load()
    except ValueError:
        links = {"apps": {}, "connections": [], "servers": []}
        out["links"] = "connections.json can't be read, so no connection is used."
    for name in links["apps"]:
        rule = desk.links.own(name, links)
        if rule["private"]:
            out[f"private/{name}"] = f"The data of {app(name)} stays on this computer."
        if rule["consent"]:
            out[f"agreed/{name}"] = f"{app(name)} may send its data to a model elsewhere without asking each time."
        if rule["place"]:
            place = {"here": "a model on this computer", "cloud": "a model of Claude", "server": "a model on your own server or in a connected account", "mix": "a model on this computer, or elsewhere when it doesn’t fit"}[rule["place"]]
            out[f"uses/{name}"] = f"{app(name)} uses {' or '.join(m for m in (rule['model'], rule['fallback']) if m) or place}."
    for c in links["connections"]:
        at = where(c)
        out[f"link/{c['id']}"] = f"{c['name']} is connected{f' ({at})' if at else ''}. {both(map(app, c['apps'])) or 'No app'} may use it. {unasked(c)}"
    for s in links["servers"]:
        out[f"server/{s['id']}"] = f"Models on {s['name']} ({urlsplit(s['url']).hostname}) can be used."
    for d in desk.documents.view()["rows"]:
        if not d["replaced"] and (d["apps"] != ["assistant"] or not d["stays"]):
            out[f"document/{d['id']}"] = f"“{d['name']}” may be read by {both(map(app, d['apps'])) or 'no AI'}{'' if d['stays'] else ', also with a model elsewhere'}."
    for file in sorted(desk.bases.folder.glob("*/data.sqlite")):
        about = desk.bases.about(file)
        if "moved" not in about:  # On a server, the database's own log says who kept what from AI.
            out.update({f"column/{file.parent.name}/{t['name']}/{c['name']}": f"No AI gets to see {c['name']} of {t['name']} in {about['name']}." for t in about.get("tables", []) for c in t["columns"] if c.get("apart")})
    names = desk.meter.names()
    for row in desk.spend.view()["rows"]:
        if row["limit"] is not None:
            out[f"spend/{row['app']}"] = f"{names.get(row['app']) or app(row['app']) if row['app'] else 'All AI together'} may cost at most ${row['limit']:,.2f} a month."
    try:
        meter = desk.meter.settings()
        out.update({f"program/{p['id']}": f"The program {p['name']} may ask {both(p['models'])}." for p in meter["programs"]})
        out.update({f"price/{m}": f"{m} counts with ${p[0]:g} for a million tokens read and ${p[1]:g} for a million written." for m, p in meter["prices"].items()})
    except ValueError as error:
        out["programs"] = str(error)
    out.update({f"skill/{mark}": f"A skill was read and agreed to (its fingerprint begins with {mark[:12]})." for mark in desk.shield.agreements_held()["files"]})
    return out


if __name__ == "__main__":
    alone(sys.argv[1])
