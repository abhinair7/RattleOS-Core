"""Databases that people make themselves. The Rust engine in engine/ does the work: this starts it, and keeps the copies and models."""

import atexit
import json
import os
from pathlib import Path
import random
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

from apps import store
from .policy import PROJECT
from .workbench import replace

ENGINE = PROJECT / ".build/engine/release/rattleos-engine"
PORT = 4180
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
MODEL = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
# What the engine may be asked for a database that exists.
ASKS = {"rows", "add", "edit", "remove", "import", "undo", "table", "column", "code", "keys"}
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
    def __init__(self, home, kernel):
        self.home, self.folder, self.removed, self.exports, self.kernel = home, home / "bases", home / "bases-removed", home.parent / "Exports", kernel
        self.lock, self.api, self.trouble = threading.RLock(), None, None
        atexit.register(self.stop)
        if (self.folder / "api-on").is_file():  # Apps that use it go on working after a restart.
            threading.Thread(target=self.resume, daemon=True).start()

    def file(self, ident):
        if not isinstance(ident, str) or not ID.fullmatch(ident) or not (self.folder / ident / "data.sqlite").is_file():
            raise ValueError("That database isn't there any more.")
        return self.folder / ident / "data.sqlite"

    def view(self):
        out = []
        for place in sorted(self.folder.glob("*/data.sqlite")):
            try:
                out.append({"id": place.parent.name, **ask(place, {"do": "view"}), "models": self.models(place), "app": self.app(place)})
            except (ValueError, RuntimeError) as error:
                out.append({"id": place.parent.name, "name": place.parent.name, "tables": [], "error": str(error)})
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
            ident = next(n for n in (base, *(f"{base}-{i}" for i in range(2, 9999))) if not (self.folder / n).exists() and not list(self.removed.glob(f"{n}-*")))
            draft = self.folder / f".{ident}"  # It gets its name only once it is whole.
            shutil.rmtree(draft, ignore_errors=True)
            draft.mkdir(mode=0o700, parents=True)
            try:
                ask(draft / "data.sqlite", {"do": "create", **wanted})
                if csv:
                    ask(draft / "data.sqlite", {"do": "import", "table": wanted["tables"][0]["name"].strip(), "csv": csv})
                os.chmod(draft / "data.sqlite", 0o600)
                draft.rename(self.folder / ident)
            except BaseException:
                shutil.rmtree(draft, ignore_errors=True)
                raise
        return {**self.view(), "id": ident}

    def draft(self, body):
        """Tables for what someone described, from a model on this computer. A person looks at them before anything is made."""
        words = body.get("words")
        if not isinstance(words, str) or not 3 <= len(words.strip()) <= 2000:
            raise ValueError("Say what you want to keep track of.")
        request = {"model": self.local(body.get("model")), "stream": False, "think": False, "format": PLAN, "options": {"temperature": 0}, "messages": [
            {"role": "system", "content": "Design a small database for what the user wants to keep track of. Use plain names that a person would put on a form. "
             "Kinds: text, number, whole (whole number), date, yes (yes or no), choice (list its choices). Don't add an ID column. Use one table unless more are clearly needed."},
            {"role": "user", "content": words.strip()}]}
        try:
            with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(request).encode(), {"Content-Type": "application/json"}), timeout=180) as answer:
                said = json.loads(json.loads(answer.read(4_000_000))["message"]["content"])
        except (OSError, ValueError, KeyError) as error:
            raise ValueError(f"The model on this computer gave no usable answer ({type(error).__name__}). Describe the columns yourself, or start from a file.") from None
        return {"draft": said, "model": request["model"]}

    @staticmethod
    def stays(row):
        """Does this model really run here? Ollama also lists cloud models, which send everything to its servers."""
        size = row.get("size")
        return not (row.get("remote_host") or row.get("remote_model") or re.search(r"[:-]cloud$", row["name"]) or type(size) is int and size < 1_000_000)

    def held(self):
        """Models on this computer that write."""
        try:
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as answer:
                held = [m for m in json.loads(answer.read(4_000_000))["models"] if self.stays(m) and "embed" not in m["name"]]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise ValueError("No model runs on this computer. Start Ollama, or describe the columns yourself.") from None
        if not held:
            raise ValueError("Download a model first, or describe the columns yourself.")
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
        file = self.file(body.get("id"))
        if what in ASKS:
            if what in ("table", "column"):
                store.due(file)
            # `id` names the database here, and a row in the engine. The page can't say who made a change, or when.
            return ask(file, {**{k: v for k, v in body.items() if k not in ("at", "who", "by")}, "id": body.get("row")})
        if what == "export":
            self.exports.mkdir(parents=True, exist_ok=True)
            return ask(file, {"do": "export", "format": body.get("format"), "folder": str(self.exports)})
        if what in ("make app", "open app", "keep app", "earlier app"):
            return {"make app": self.make_app, "open app": self.open_app, "keep app": self.keep_app, "earlier app": self.earlier_app}[what](file, body)
        if what == "backups":
            said = {}
            if body.get("make") is True:
                said = {"made": store.backup(file).name}
            elif body.get("restore"):
                said = store.restore(file, body["restore"])
            return {**said, "copies": store.backups(file), "folder": str(store.folder(file))}
        if what == "delete":
            self.removed.mkdir(mode=0o700, exist_ok=True)
            file.parent.rename(self.removed / f"{file.parent.name}-{int(time.time())}")
            return self.view()
        if what == "train":
            return self.train(file, body)
        if what == "predict":
            return ask(file, {"do": "predict", "table": body.get("table"), "values": body.get("values"), "model": json.loads(self.model(file, body.get("model")).read_text())["model"]})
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
        shown = ask(file, {"do": "view"})
        table = next((t for t in shown["tables"] if t["name"] == body.get("table")), None)
        may = [m for m in MAY if m == "find" or m in (body.get("may") or [])]
        name = str(body.get("name") or "").strip() or shown["name"]
        if not table or len(name) > 60:
            raise ValueError("Pick a table, and a name of at most 60 characters.")
        if self.app(file):
            self.keep_app(file, body)
            old = json.loads((file.parent / "app.json").read_text()).get("id")
            if old:
                ask(file, {"do": "keys", "remove": old})
        made = ask(file, {"do": "keys", "make": {"name": f"App: {name}"[:40], "allow": {table["name"]: may}}})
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
        said = ask(file, {"do": "train", **{k: body.get(k) for k in ("table", "target", "skip", "way", "together")}})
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
                store.due(file)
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
        return {"api": self.address()}

    def stop(self):
        with self.lock:
            if self.api:
                self.api[0].kill()
                self.api[0].wait()
                self.api[0].stdout.close(), self.api[0].stdin.close()
                self.api = None
        return {"api": None}
