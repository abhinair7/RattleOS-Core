"""Databases that people make themselves. The Rust engine in engine/ does the work: this starts it, and keeps the copies and models."""

import atexit
from contextlib import closing
import json
import os
from pathlib import Path
import random
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request

from apps import clean, store
from . import placement
from .policy import PROJECT
from .servers import Servers, name as server_name
from .workbench import replace

ENGINE = PROJECT / ".build/engine/release/rattleos-engine"
PORT = 4180
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
MODEL = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
# What the engine may be asked for a database that exists.
# What it may be asked about where a database lives.
HOMES = {"where", "speed", "copy", "move", "copy back", "move back", "forget"}
ASKS = {"rows", "asked", "daily", "add", "edit", "remove", "import", "undo", "table", "column", "code", "keys"}
PLAN = {"type": "object", "required": ["name", "tables"], "properties": {"name": {"type": "string"}, "tables": {"type": "array", "minItems": 1, "maxItems": 5, "items": {
    "type": "object", "required": ["name", "columns"], "properties": {"name": {"type": "string"}, "columns": {"type": "array", "minItems": 1, "maxItems": 14, "items": {
        "type": "object", "required": ["name", "kind"], "properties": {"name": {"type": "string"}, "kind": {"enum": ["text", "number", "whole", "date", "yes", "choice"]},
                                                                      "choices": {"type": "array", "items": {"type": "string"}}}}}}}}}}


def ask(file, body, seconds=600):
    if not ENGINE.is_file():
        raise ValueError("The data engine isn't built here. Run make engine.")
    done = subprocess.run([str(ENGINE), str(file)], input=json.dumps(body).encode(), capture_output=True, timeout=seconds)
    try:
        said = json.loads(done.stdout)
    except ValueError:
        raise RuntimeError(f"The data engine stopped. {done.stderr.decode(errors='replace')[-300:]}") from None
    if done.returncode:
        raise ValueError(said["error"])
    return said


def readings(count=2000):
    """Made-up readings of machines, in which heat, vibration and overdue service lead to stops, with some chance."""
    dice, lines = random.Random(7), ["Day,Machine,Shift,Material,Temperature,Vibration,Hours since service,Stopped next day"]
    start = time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))
    for i in range(count):
        machine, shift = dice.choice(["Mill 1", "Mill 2", "Lathe 3", "Oven 6"]), dice.choice(["Morning", "Evening", "Night"])
        material, hours = dice.choice(["Aluminium", "Steel", "Titanium"]), dice.randint(0, 900)
        heat = dice.gauss(58 + 8 * (material == "Titanium") + hours / 60, 6)
        shake = max(.2, dice.gauss(2 + hours / 400 + .8 * (machine == "Mill 2"), .6))
        risk = 1 / (1 + 2.718 ** -(.35 * (heat - 76) + 2.2 * (shake - 4) + .8 * (shift == "Night")))
        day = time.strftime("%Y-%m-%d", time.localtime(start + i * 86400 * 355 / count))
        lines.append(f"{day},{machine},{shift},{material},{heat:.1f},{shake:.2f},{hours},{'yes' if dice.random() < risk else 'no'}")
    return "\n".join(lines) + "\n"


def castings(heats=60):
    """Made-up castings from 60 heats, in which each melt has a strength of its own, and magnesium and silicon work together."""
    dice, lines = random.Random(11), ["Heat,Alloy,Pour temperature,Magnesium,Cooling rate,Silicon,Degassing,Strength,Passed"]
    for heat in range(heats):
        own = dice.gauss(0, 10)
        for _ in range(dice.randint(8, 16)):
            pour, magnesium, cooling, silicon, gas = dice.gauss(720, 14), dice.gauss(.35, .03), dice.gauss(40, 8), dice.uniform(6.5, 7.5), dice.uniform(2, 12)
            alloy = dice.choice(["A", "B", "C"])
            strength = 300 + own - 10 * ((pour - 720) / 20) ** 2 - 15_000 * (magnesium - .35 - .032 * (silicon - 7)) ** 2 - .033 * (cooling - 42) ** 2 + 7 * (alloy == "B") + dice.gauss(0, 5)
            lines.append(f"H{heat + 1:03},{alloy},{pour:.0f},{magnesium:.3f},{cooling:.1f},{silicon:.2f},{gas:.1f},{strength:.0f},{'yes' if strength > 290 else 'no'}")
    return "\n".join(lines) + "\n"


SAMPLES = {"machines": ("Machine readings (made up)", "Readings", readings), "castings": ("Castings (made up)", "Castings", castings)}
MAY = ("find", "add", "edit", "remove")
VERSION = re.compile(r"\d{8}-\d{6}")


class Bases:
    def __init__(self, home, kernel, barred=lambda name: None, think=None):
        """`barred` says why a model on this computer may not work here, or None. `think` puts a question to one (see meter.py)."""
        self.barred, self.think = barred, think
        self.home, self.folder, self.removed, self.exports, self.kernel = home, home / "bases", home / "bases-removed", home.parent / "Exports", kernel
        self.lock, self.api, self.trouble, self.servers, self.down = threading.RLock(), None, None, Servers(home), {}
        atexit.register(self.stop)
        if (self.folder / "api-on").is_file():  # Apps that use it go on working after a restart.
            threading.Thread(target=self.resume, daemon=True).start()

    def file(self, ident):
        if not isinstance(ident, str) or not ID.fullmatch(ident) or not (self.folder / ident / "data.sqlite").is_file():
            raise ValueError("That database isn't there any more.")
        return self.folder / ident / "data.sqlite"

    @staticmethod
    def about(file):
        """The name of the database in this file, and where it lives if it moved."""
        try:
            with closing(store.reading(file)) as db:
                return json.loads(db.execute("SELECT held FROM about").fetchone()[0])
        except (sqlite3.Error, TypeError, ValueError):
            return {}  # The engine says what is wrong with the file.

    def away(self, file):
        """The server that this database lives on, or None if its rows are in the file."""
        return self.about(file).get("moved", {}).get("server")

    def homes(self, idents):
        """Passwords and ways to the servers of these databases, for the engine only."""
        out = {}
        for place in filter(None, (self.away(self.folder / i / "data.sqlite") for i in idents)):
            try:
                out.update(self.servers.known(place))
            except ValueError:
                pass  # The engine says that nobody is signed in there.
        return out

    def ask(self, file, body, place=None, seconds=600):
        """Ask the engine about a database, wherever it lives. `place` is a server that it doesn't live on yet."""
        place = place or self.away(file)
        try:
            return ask(file, {**body, "homes": self.servers.known(place) if place else {}}, seconds)
        except ValueError as error:
            why = place and self.servers.trouble(place)  # The engine only sees that the way is closed. The tunnel knows why.
            raise ValueError(why or str(error)) from None

    def seen(self, file):
        """What the list of databases says about one."""
        held = self.about(file)
        place = held.get("moved", {}).get("server")
        key = server_name(place) if place else None
        base = {"id": file.parent.name, "server": place}
        try:
            until, why = self.down.get(key, (0, ""))
            if time.monotonic() < until:  # One server that is gone must not hold up every window.
                raise ValueError(why)
            return {**base, **self.ask(file, {"do": "view"}, seconds=60), "models": self.models(file), "app": self.app(file)}
        except (ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
            if key and time.monotonic() >= until:
                self.down[key] = time.monotonic() + 15, str(error)
            return {**base, "name": held.get("name") or file.parent.name, "tables": [], "error": str(error)}

    def view(self):
        out = sorted((self.seen(place) for place in sorted(self.folder.glob("*/data.sqlite"))), key=lambda b: bool(b.get("kept")))  # What RattleOS writes itself comes last.
        gone = sorted(self.removed.glob("*/data.sqlite"), key=lambda p: p.parent.name.rsplit("-", 1)[-1], reverse=True)
        return {"bases": out, "removed": [p.parent.name for p in gone[:20]], "api": self.address(), "exports": str(self.exports), "trouble": self.trouble}

    # Making one

    def create(self, body):
        """From tables that a person described, from a CSV file, or with made-up readings to try things on."""
        csv, wanted = body.get("csv"), {"name": body.get("name"), "tables": body.get("tables")}
        sample = SAMPLES.get("machines" if body.get("sample") is True else body.get("sample"))
        if sample:
            csv, wanted = sample[2](), {"name": sample[0], "tables": None}
        if csv and not wanted["tables"]:
            wanted["tables"] = [{"name": sample[1] if sample else body.get("table") or body.get("name"), "columns": ask("-", {"do": "look", "csv": csv})["columns"]}]
        base = re.sub(r"[^a-z0-9]+", "-", str(wanted["name"] or "").lower()).strip("-")[:36] or "database"
        with self.lock:
            def make(file):
                ask(file, {"do": "create", **wanted})
                if csv:
                    ask(file, {"do": "import", "table": wanted["tables"][0]["name"].strip(), "csv": csv})
            ident = self.place(base, make)
        return {**self.view(), "id": ident}

    def place(self, base, make):
        """A folder for a new database. It gets its name only once it is whole."""
        ident = next(n for n in (base, *(f"{base}-{i}" for i in range(2, 9999))) if not (self.folder / n).exists() and not list(self.removed.glob(f"{n}-*")))
        draft = self.folder / f".{ident}"
        shutil.rmtree(draft, ignore_errors=True)
        draft.mkdir(mode=0o700, parents=True)
        try:
            make(draft / "data.sqlite")
            os.chmod(draft / "data.sqlite", 0o600)
            draft.rename(self.folder / ident)
        except BaseException:
            shutil.rmtree(draft, ignore_errors=True)
            raise
        return ident

    # Where one lives

    def sign_in(self, body):
        """Look at a server before anything is moved there. What it says is shown to the person. The password goes into the keychain."""
        place = Servers.place(body, "public")
        password, before = body.get("password") or "", self.servers.held.get(server_name(place))
        if password or not before:
            self.servers.sign_in(place, password, (body["server"].get("authority") or "").strip() or None)
        self.down.pop(server_name(place), None)
        try:
            said = self.ask("-", {"do": "try", "server": place}, place, 60)
        except ValueError:
            if password and not before:
                self.servers.forget(place)
            raise
        self.tell_api()
        return {**said, "server": place}

    def attach(self, body):
        """Use a database that a colleague put on a server."""
        place = Servers.place(body, "")
        with self.lock:
            ident = self.place(re.sub(r"[^a-z0-9]+", "-", place["schema"].replace("rattleos_", "", 1)).strip("-")[:36] or "database",
                               lambda file: self.ask(file, {"do": "attach", "server": place}, place))
        self.tell_api()
        return {**self.view(), "id": ident}

    def house(self, file, what, body):
        """Copy a database to a server or back, and after a yes, move it."""
        given = {"do": what}
        if what in ("copy", "move"):
            given["server"] = Servers.place(body, ("rattleos_" + file.parent.name.replace("-", "_"))[:59])
        if what in ("move", "move back", "forget"):
            self.copy(file)  # Whatever happens next, today's rows are in the backups.
        said = self.ask(file, given, given.get("server"))
        if what in ("move", "move back"):
            self.tell_api()
        return said

    def copy(self, file):
        """A backup, wherever the rows are."""
        if not self.away(file):
            return store.backup(file)
        draft = file.with_name("snapshot.sqlite")
        draft.unlink(missing_ok=True)
        try:
            self.ask(file, {"do": "snapshot", "to": str(draft)})
            return store.backup(file, draft)
        finally:
            draft.unlink(missing_ok=True)

    def copy_due(self, file):
        """A backup, if something changed since the last one."""
        if not self.away(file):
            return store.due(file)
        last = self.ask(file, {"do": "last"}, seconds=60)["last"]
        for held in store.backups(file)[:3]:  # Several can be from one second.
            with closing(store.reading(store.folder(file) / held["name"])) as db:
                if db.execute("SELECT hash FROM changes ORDER BY id DESC LIMIT 1").fetchone()[0] == last:
                    return None
        return self.copy(file)

    def apart(self, body):
        """Keep a column from every AI and workflow, or let them see it again."""
        file = self.file(body.get("id"))
        if self.about(file).get("kept"):
            raise ValueError("Mellobell writes this list itself, and what it holds about AI is there for AI too.")
        return self.ask(file, {"do": "apart", "table": body.get("table"), "column": body.get("column"), "yes": body.get("yes") is True})

    def kept_apart(self, file):
        """The columns that no AI gets to see, as (table, column). If they can't be read, that is an error and never an empty list."""
        return [(t["name"], c["name"]) for t in self.ask(file, {"do": "view"}, seconds=60)["tables"] for c in t["columns"] if c.get("apart")]

    def go_back(self, file, wanted):
        """Restore a copy. What a person has kept from AI since then stays kept, or an old copy would open it without a word. A column that
        the tables of today don't have, and that was kept when they last had it, is in `apart.json` beside them: a list, or null if nobody knows."""
        failed, beside = (ValueError, RuntimeError, subprocess.TimeoutExpired), file.with_name("apart.json")
        try:
            live = {(t["name"], c["name"]): bool(c.get("apart")) for t in self.ask(file, {"do": "view"}, seconds=60)["tables"] for c in t["columns"]}
        except failed:
            if self.away(file):  # The server doesn't answer, so nothing can be restored there either.
                raise
            live = None  # Too damaged to say. Then every column is kept from AI, until a person opens it again.
        try:
            gone = {(t, c) for t, c in json.loads(beside.read_text())} if beside.exists() else set()
        except (OSError, ValueError, TypeError):
            gone = None
        left = None if live is None or gone is None else {k for k, apart in live.items() if apart} | (gone - set(live))
        note = lambda names: replace(beside, None if names is None else sorted(names))

        def ready(draft):
            """In the copy itself, before anyone can read from it."""
            try:
                there = [(t["name"], c["name"], c.get("apart")) for t in ask(draft, {"do": "view"}, 60)["tables"] for c in t["columns"]]
                for table, column, apart in there:
                    if not apart and (live is None or live.get((table, column), gone is None or (table, column) in gone)):
                        ask(draft, {"do": "apart", "table": table, "column": column, "yes": True})
            except failed as error:
                raise ValueError(f"The copy wasn't brought back, because the columns that are kept from AI couldn't be kept from it there: {error}") from None
            note(left)  # All of them, in case this ends halfway.
            if left is not None:
                left.difference_update((t, c) for t, c, _ in there)
        said = self.restore(file, wanted, ready)
        note(left)
        return {**said, **({"closed": True} if live is None else {})}

    def restore(self, file, wanted, ready):
        if not self.away(file):
            return store.restore(file, wanted, ready)
        if not isinstance(wanted, str) or not store.NAME.fullmatch(wanted) or not (store.folder(file) / wanted).is_file():
            raise ValueError("There is no such backup.")
        store.verify(store.folder(file) / wanted)
        chosen = file.with_name("chosen.sqlite")  # Making room for today's copy may remove the one that was chosen.
        shutil.copyfile(store.folder(file) / wanted, chosen)
        try:
            ready(chosen)
            kept = self.copy(file).name
            self.ask(file, {"do": "refill", "from": str(chosen)})
            clean.start(store.folder(file), wanted if (store.folder(file) / wanted).is_file() else self.copy(file).name)
        finally:
            chosen.unlink(missing_ok=True)
        return {"kept": kept}

    def tell_api(self):
        """Give the API the passwords of the servers that databases live on."""
        with self.lock:
            if self.address():
                self.api[0].stdin.write(json.dumps({"homes": self.homes([f.parent.name for f in self.folder.glob("[!.]*/data.sqlite")])}).encode() + b"\n")
                self.api[0].stdin.flush()

    def draft(self, body):
        """Tables for what someone described, from a model on this computer. A person looks at them before anything is made."""
        words = body.get("words")
        if not isinstance(words, str) or not 3 <= len(words.strip()) <= 2000:
            raise ValueError("Say what you want to keep track of.")
        model = self.local(body.get("model"))
        request = {"think": False, "format": PLAN, "options": {"temperature": 0}, "messages": [
            {"role": "system", "content": "Design a small database for what the user wants to keep track of. Use plain names that a person would put on a form. "
             "Kinds: text, number, whole (whole number), date, yes (yes or no), choice (list its choices). Don't add an ID column. Use one table unless more are clearly needed."},
            {"role": "user", "content": words.strip()}]}
        try:
            said = json.loads(self.think("bases", {"id": model, "label": model, "place": "here", "remote": False}, request))
        except (OSError, ValueError, KeyError) as error:
            raise ValueError(f"The model on this computer gave no usable answer ({type(error).__name__}). Describe the columns yourself, or start from a file.") from None
        return {"draft": said, "model": model}

    stays = staticmethod(placement.stays)

    def held(self):
        """Models on this computer that write."""
        try:
            with urllib.request.urlopen(f"{placement.OLLAMA}/api/tags", timeout=3) as answer:
                held = [m for m in json.loads(answer.read(4_000_000))["models"] if self.stays(m) and "embed" not in m["name"]]
                off = [why for m in held if (why := self.barred(m["name"]))]
                held = [m for m in held if not self.barred(m["name"])]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise ValueError("No model runs on this computer. Start Ollama, or describe the columns yourself.") from None
        if not held:
            raise ValueError(off[0] if off else "Download a model first, or describe the columns yourself.")
        return held

    def local(self, wanted=None):
        held = self.held()
        return wanted if wanted in [m["name"] for m in held] else min(held, key=lambda m: m.get("size", 0))["name"]

    # Everything else

    def do(self, body):
        what = body.get("do")
        if what == "create":
            return self.create(body)
        if what == "draft":
            return self.draft(body)
        if what == "look":
            return ask("-", {"do": "look", "csv": body.get("csv")})
        if what == "api":
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            if body.get("on") is not True:
                (self.folder / "api-on").unlink(missing_ok=True)
                return self.stop()
            said = self.start()
            (self.folder / "api-on").touch()
            return said
        if what == "back":
            return self.back(body)
        if what == "show":
            return self.show(body)
        if what == "sign in":
            return self.sign_in(body)
        if what == "attach":
            return self.attach(body)
        file = self.file(body.get("id"))
        if self.about(file).get("kept") and (what in ("delete", "make app") or what == "backups" and body.get("restore")):
            raise ValueError(f"Mellobell writes {self.about(file).get('name')} itself, so nothing in it can be changed by hand.")
        if what in HOMES:
            return self.house(file, what, body)
        if what in ASKS:
            if what in ("table", "column"):
                self.copy_due(file)
            # `id` names the database here, and a row in the engine. The page can't say who made a change, or when.
            return self.ask(file, {**{k: v for k, v in body.items() if k not in ("at", "day", "who", "by", "homes", "person")}, "id": body.get("row")})
        if what == "export":
            self.exports.mkdir(parents=True, exist_ok=True)
            return self.ask(file, {"do": "export", "format": body.get("format"), "location": body.get("location"), "folder": str(self.exports)})
        if what in ("make app", "open app", "keep app", "earlier app"):
            return {"make app": self.make_app, "open app": self.open_app, "keep app": self.keep_app, "earlier app": self.earlier_app}[what](file, body)
        if what == "backups":
            said = {}
            if body.get("make") is True:
                said = {"made": self.copy(file).name}
            elif body.get("ours") is True:  # A person says that what stood out was the company itself.
                clean.agree(store.folder(file), self.copy(file).name, body.get("seen"))
            elif body.get("restore"):
                said = self.go_back(file, body["restore"])
            copies = store.backups(file)
            return {**said, "copies": copies, **store.seen(store.odd(file) if not self.away(file) else copies and copies[0]["odd"] or []), "folder": str(store.folder(file))}
        if what == "delete":
            self.removed.mkdir(mode=0o700, exist_ok=True)
            file.parent.rename(self.removed / f"{file.parent.name}-{int(time.time())}")
            return self.view()
        if what == "train":
            return self.train(file, body)
        if what == "predict":
            return self.ask(file, {"do": "predict", "table": body.get("table"), "values": body.get("values"), "model": json.loads(self.model(file, body.get("model")).read_text())["model"]})
        if what == "drop model":
            self.model(file, body.get("model")).unlink()
            return {"models": self.models(file)}
        raise ValueError("A database can't do that.")

    def back(self, body):
        name = str(body.get("name"))
        found = re.fullmatch(r"([a-z0-9][a-z0-9-]{0,47})-\d{9,11}", name)
        if not found or not (self.removed / name).is_dir() or (self.folder / found[1]).exists():
            raise ValueError("That database can't be brought back.")
        (self.removed / name).rename(self.folder / found[1])
        return {**self.view(), "id": found[1]}

    def show(self, body):
        """Open the folder of exports, so that no path from the page is ever opened."""
        self.exports.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(self.exports)], check=False, timeout=10)
        return {}

    # The app on a database: a folder of plain files, which the engine serves and people change with any tool

    def app(self, file):
        try:
            held = json.loads((file.parent / "app.json").read_text())
        except (OSError, ValueError):
            return None
        earlier = sorted((p.name for p in (file.parent / "app-earlier").glob("*") if VERSION.fullmatch(p.name)), reverse=True)
        return {"name": held["name"], "table": held["table"], "may": held["may"], "folder": str(file.parent / "app"), "earlier": earlier[:20]}

    def make_app(self, file, body):
        shown = self.ask(file, {"do": "view"})
        table = next((t for t in shown["tables"] if t["name"] == body.get("table")), None)
        may = [m for m in MAY if m == "find" or m in (body.get("may") or [])]
        name = str(body.get("name") or "").strip() or shown["name"]
        if not table or len(name) > 60:
            raise ValueError("Pick a table, and a name of at most 60 characters.")
        if self.app(file):
            self.keep_app(file, body)
            old = json.loads((file.parent / "app.json").read_text()).get("id")
            if old:
                self.ask(file, {"do": "keys", "remove": old})
        made = self.ask(file, {"do": "keys", "make": {"name": f"App: {name}"[:40], "allow": {table["name"]: may}}})
        folder = file.parent / "app"
        shutil.copytree(PROJECT / "launcher/starter", folder, dirs_exist_ok=True)
        replace(folder / "app.json", {"name": name, "table": table["name"], "columns": table["columns"], "may": may})
        replace(file.parent / "app.json", {"name": name, "table": table["name"], "may": may, "key": made["made"], "id": made["keys"][-1]["id"]})
        return self.open_app(file, body)

    def open_app(self, file, body):
        """Its address, which no other app shares, with its key behind the # that a browser never sends anywhere."""
        if not self.app(file):
            raise ValueError("That database has no app yet.")
        self.do({"do": "api", "on": True})
        return {"address": f"{self.address().replace('127.0.0.1', file.parent.name + '.localhost')}/{file.parent.name}/app/#{json.loads((file.parent / 'app.json').read_text())['key']}", "app": self.app(file)}

    def keep_app(self, file, body):
        """Keep the files as they are now, before someone or some AI changes them."""
        if not self.app(file):
            raise ValueError("That database has no app yet.")
        name = time.strftime("%Y%m%d-%H%M%S")
        shutil.copytree(file.parent / "app", file.parent / "app-earlier" / name, dirs_exist_ok=True, symlinks=True, ignore=shutil.ignore_patterns("node_modules"))
        return {"kept": name, "app": self.app(file)}

    def earlier_app(self, file, body):
        name = body.get("version")
        held = file.parent / "app-earlier" / str(name)
        if not isinstance(name, str) or not VERSION.fullmatch(name) or not held.is_dir():
            raise ValueError("That version isn't there any more.")
        fresh = file.parent / "app-fresh"
        shutil.rmtree(fresh, ignore_errors=True)
        shutil.copytree(held, fresh, symlinks=True)
        while (file.parent / "app-earlier" / time.strftime("%Y%m%d-%H%M%S")).exists():
            time.sleep(.2)
        (file.parent / "app").rename(file.parent / "app-earlier" / time.strftime("%Y%m%d-%H%M%S"))
        fresh.rename(file.parent / "app")
        return {"app": self.app(file)}

    # Models that learned from a table

    def model(self, file, name):
        if not isinstance(name, str) or not MODEL.fullmatch(name) or not (file.parent / "models" / f"{name}.json").is_file():
            raise ValueError("That model isn't there any more.")
        return file.parent / "models" / f"{name}.json"

    def models(self, file):
        out = []
        for path in sorted((file.parent / "models").glob("*.json"), reverse=True):
            try:
                out.append({"id": path.stem, **json.loads(path.read_text())["report"]})
            except (OSError, ValueError, KeyError):
                continue
        return out

    def train(self, file, body):
        began = time.perf_counter()
        said = self.ask(file, {"do": "train", **{k: body.get(k) for k in ("table", "target", "skip", "way", "together")}})
        said["report"]["seconds"] = time.perf_counter() - began
        place = file.parent / "models"
        place.mkdir(mode=0o700, exist_ok=True)
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
        replace(place / f"{name}.json", said)
        return {"id": name, **said["report"], "models": self.models(file)}

    # Copies, and the API

    def due(self):
        """Copy each database that changed since its last copy."""
        self.trouble = None
        for file in self.folder.glob("[!.]*/data.sqlite"):
            try:
                self.copy_due(file)
            except Exception as error:  # One damaged database must not stop the copies of the others.
                self.trouble = f"The backup of {file.parent.name} failed. {error}"

    def resume(self):
        try:
            self.start()
        except (OSError, ValueError) as error:
            self.trouble = f"The API of your databases didn't start. {error}"

    def address(self):
        return f"http://127.0.0.1:{self.api[1]}" if self.api and self.api[0].poll() is None else None

    def start(self, port=PORT):
        with self.lock:
            if not self.address():
                self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                child = subprocess.Popen([str(ENGINE), "serve", str(self.folder), str(port), str(Path(self.kernel).resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                said = json.loads(child.stdout.readline() or b'{"error": "It didn\'t start."}')
                if "error" in said:
                    child.wait(5)
                    child.stdout.close(), child.stdin.close()
                    raise ValueError(said["error"])
                self.api = child, said["port"]
                self.tell_api()
        return {"api": self.address()}

    def stop(self):
        with self.lock:
            if self.api:
                self.api[0].kill()
                self.api[0].wait()
                self.api[0].stdout.close(), self.api[0].stdin.close()
                self.api = None
        return {"api": None}
