"""Supply chain: what to order, when each delivery will really come, and what waits for it.

The records are in `apps/supply.py` and the sums in `engine/src/supply.rs`. This only brings the two together, and keeps the last
answer until a record changes. Nothing is ordered here: a person writes a purchase order down, or an AI that the gate allows.
"""

from contextlib import closing
from datetime import date, timedelta
import hashlib
import json
import secrets
import subprocess
import threading

from apps import business, recall, store, supply
from .bases import ENGINE
from .workbench import replace

# What the company's records count anyway. It is tried without anyone asking, and used only if it helps.
OWN = (("orders", "Pieces ordered"), ("overdue", "Invoices that became overdue"), ("stops", "Machine stops"))
SILENT = 28  # Days without an entry after which a signal isn't trusted to say anything about today.
MOST = 12  # The more are tried, the more each has to show, so a long list would only hide the good ones.


class Supply:
    def __init__(self, file, home=None, bases=None, foresight=None):
        """`foresight` foretells better, if the owner has turned it on. See foresight.py."""
        self.foresight = foresight
        self.file, self.key, self.said, self.lock = file, None, None, threading.Lock()
        self.kept, self.bases, self.changing = home and home / "signals.json", bases, threading.Lock()

    # Early signals

    def chosen(self):
        """The person's own signals, and which ones they left out."""
        held = json.loads(self.kept.read_text()) if self.kept and self.kept.is_file() else {}
        return {"own": held.get("own", []), "out": held.get("out", [])}

    def counted(self, one):
        """What a table in Databases says for each day."""
        file = self.bases.file(one["base"])
        there = self.bases.seen(file)  # It remembers for a moment that a server is gone, so the plan doesn't wait for it every time.
        if there.get("error"):
            raise ValueError(there["error"])
        return self.bases.ask(file, {"do": "daily", "table": one["table"], "day": one["day"], "number": one.get("number")}, seconds=60)["days"]

    def signals(self, db):
        """What is shown about each signal, and what the engine gets of those that can be tried."""
        held, about, given, past = self.chosen(), [], [], supply.signals(db)
        for ident, name in OWN:
            about.append({"id": ident, "name": name, "from": "Company records", "out": ident in held["out"]})
            if past[ident] and ident not in held["out"]:
                given.append({"id": ident, "adds": True, "days": past[ident], "materials": None})
        for one in held["own"]:
            said = {**one, "own": True, "out": one["id"] in held["out"]}
            about.append(said)
            if said["out"]:
                continue
            try:
                days = self.counted(one)
                last = max((d[0] for d in days if d[0] <= date.today().isoformat()), default=None)
                if not last or last < (date.today() - timedelta(days=SILENT)).isoformat():
                    raise ValueError(f"It has no entry since {last}." if last else "It has no entry yet.")
                given.append({"id": one["id"], "adds": one["adds"], "days": [[d, n, n if not one.get("number") else s] for d, n, s in days], "materials": [one["material"]] if one.get("material") else None})
            except (ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                said["trouble"] = str(error)
        return about, given

    def listen(self, body):
        """Add a signal, take it away, or leave one out."""
        what = body.get("do")
        with self.changing:
            held = self.chosen()
            known, out = {ident for ident, _ in OWN} | {one["id"] for one in held["own"]}, set(held["out"])
            if what == "example":
                one, done = self.quotes(), "Added two years of made-up quote requests, and they are tried from now on."
                held["own"].append(one)
            elif what == "add":
                name = body.get("name")
                if not isinstance(name, str) or not name.strip() or len(name) > 60 or not name.isprintable():
                    raise ValueError("A signal needs a name of at most 60 characters.")
                if len(held["own"]) >= MOST:
                    raise ValueError(f"{MOST} signals are the most. Take one away that didn't help.")
                one = {"id": secrets.token_hex(4), "name": name.strip(), "adds": body.get("adds") is not False}
                for key in ("base", "table", "day"):
                    if not isinstance(body.get(key), str):
                        raise ValueError("Choose a table and its date column.")
                    one[key] = body[key]
                one["number"], one["material"] = body.get("number") or None, body.get("material") or None
                if not one["adds"] and not one["number"]:
                    raise ValueError("A level needs a column with its number.")
                with closing(business.connect(self.file)) as db:
                    if one["material"] is not None and (type(one["material"]) is not int or not db.execute("SELECT 1 FROM materials WHERE id=?", (one["material"],)).fetchone()):
                        raise ValueError("There is no such material.")
                self.counted(one)  # It says what is wrong with the table or the columns.
                held["own"].append(one)
                done = f"{one['name']} is tried from now on."
            elif what not in ("remove", "leave out", "try") or body.get("id") not in known:
                raise ValueError("There is no such signal.")
            elif what == "remove":
                held["own"] = [one for one in held["own"] if one["id"] != body["id"]]
                done = "Taken away. The table that it read is unchanged."
            elif what == "leave out":
                out.add(body["id"])
                done = "It is left out."
            else:
                out.discard(body["id"])
                done = "It is tried again."
            there = {ident for ident, _ in OWN} | {one["id"] for one in held["own"]}
            held["out"] = sorted(out & there)
            replace(self.kept, held)
        return {"done": done, "id": held["own"][-1]["id"] if what in ("add", "example") else body["id"]}

    def quotes(self):
        """A table of made-up quote requests for the example company, to see what a signal that helps looks like."""
        with closing(business.connect(self.file)) as db:
            if not business.company(db)["sample"]:
                raise ValueError("Example records only go into the example company.")
        name, table = "Quote requests (made up)", "Quote requests"
        if any(one["name"] == name for one in self.chosen()["own"]):
            raise ValueError("The example is there already.")
        base = self.bases.create({"name": name, "table": table, "csv": supply.quotes(date.today())})["id"]
        return {"id": secrets.token_hex(4), "name": name, "base": base, "table": table, "day": "Day", "number": "Requests", "adds": True, "material": None}

    # The plan

    def view(self):
        with closing(business.connect(self.file)) as db:
            given = supply.everything(db)
            about, given["signals"] = self.signals(db)
            given["orders"] = [{"order": o["order"], "total": o["total"], "jobs": sorted({job["work_order"] for wait in o["waits"] for job in wait["coming"]})} for o in business.pegged(db) if o["waits"]]
        there = bool(self.foresight and self.foresight.here())
        key = hashlib.sha256((json.dumps(given) + json.dumps(about) + str(there)).encode()).digest()
        with self.lock:
            if key != self.key:
                said = self.planned(given, there)
                weighed = {s["id"]: s for s in said["signals"]}
                said["signals"] = [{**one, **weighed.get(one["id"], {})} for one in about]
                said["offer"] = bool(self.foresight and not there and not self.foresight.fits())
                self.key, self.said = key, said
            return self.said

    def planned(self, given, there):
        """The engine's plan. If the owner wants better forecasts, it is made again as soon as they are known."""
        def run(**more):
            done = subprocess.run([str(ENGINE), "supply"], input=json.dumps({**given, **more}), capture_output=True, text=True, timeout=120)
            said = json.loads(done.stdout or '{"error": "The engine gave no answer."}')
            if "error" in said:
                raise ValueError(said["error"])
            return said.pop("asks"), said
        asks, said = run(**({"other": []} if there else {}))
        known = self.foresight.known(asks) if asks else None
        if known:
            said = run(other=known)[1]
        elif asks:
            self.foresight.tell(asks, self.anew)
        return {**said, "coming": bool(asks and not known)}

    def anew(self, good):
        with self.lock:
            self.said = {**self.said, "coming": False}
            if good:
                self.key = None

    def recall(self, body):
        """What came of a material, or who has something from one delivery or batch."""
        with closing(business.connect(self.file)) as db:
            if "came" in body:
                return {"came": recall.deliveries(db, body["came"])}
            return recall.trace(db, batch=body.get("batch", ""), delivery=body.get("delivery"))

    def example(self, body=None):
        """Suppliers and two years of buying for a made-up company that was set up before Rattle OS kept any."""
        with closing(business.connect(self.file)) as db:
            if not business.company(db)["sample"] or db.execute("SELECT (SELECT count(*) FROM materials) + (SELECT count(*) FROM suppliers)").fetchone()[0]:
                raise ValueError("Example records only go into the example company, and only while it has no suppliers.")
            db.execute("BEGIN IMMEDIATE")
            try:
                supply.invent(db, date.today())
                recall.invent(db, date.today())
                store.note(db, "person", "example_supply", {}, "Added made-up suppliers and two years of buying.")
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        return {"done": "Added seven made-up suppliers and two years of buying."}
