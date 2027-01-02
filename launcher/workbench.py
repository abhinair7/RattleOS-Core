"""What the desktop's technical apps ask for: capacity plans, load tests, machines, the records as SQL, proofs, and how the desktop looks."""

from contextlib import closing
import json
import os
import secrets
import sqlite3
import threading
import time
import urllib.request

from apps import business, store
from . import bench, capacity, nodes, placement, proofs, reports

PANELS = ("production", "dispatch", "stock", "stops", "invoices", "calls", "sales", "models", "bench", "health")
LOOK = {"theme": "light", "density": "compact", "overview": ["production", "dispatch", "stock", "stops", "invoices", "calls"]}
CHOICES = {"theme": ("dark", "light"), "density": ("compact", "comfortable")}
ROWS = 500
READS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, 33}  # 33 is SQLITE_RECURSIVE.


def look(value):
    """A complete and valid look, or a ValueError that names what is wrong."""
    value = {k: v for k, v in value.items() if k != "wallpaper"} if isinstance(value, dict) else value  # From the time when there was a desktop.
    if not isinstance(value, dict) or not set(value) <= set(LOOK):
        raise ValueError(f"The settings are {', '.join(LOOK)}.")
    whole = {**LOOK, **value}
    for key, allowed in CHOICES.items():
        if whole[key] not in allowed:
            raise ValueError(f"{key} has to be {' or '.join(allowed)}.")
    shown = whole["overview"]
    if not isinstance(shown, list) or not all(isinstance(p, str) for p in shown) or len(set(shown)) != len(shown) or not set(shown) <= set(PANELS):
        raise ValueError(f"overview is a list of {', '.join(PANELS)}, each at most once.")
    return whole


def replace(path, value):
    """Write a settings file so that after a crash it is either the old one or the new one."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fresh = path.with_suffix(f".{secrets.token_hex(4)}")
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        stream.write(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(fresh, path)


class Workbench:
    def __init__(self, home, records, policy, tools=None, known=None):
        self.file, self.records, self.policy = home / "desktop.json", records, policy
        self.models, self.load, self.lock, self.trouble = {}, None, threading.Lock(), None
        from .offsite import Offsite  # It writes its settings with replace(), above.

        self.offsite = Offsite(records, tools or records.parent / "tools", known=known)
        self.reports = reports.Reports(records, records.parent / "traces.sqlite")

    # How the desktop looks, in a file that people can also edit and copy to other computers.

    def look(self, body=None):
        if body is None:
            try:
                return {**look(json.loads(self.file.read_text())), "file": str(self.file)}
            except FileNotFoundError:
                return {**LOOK, "file": str(self.file)}
            except (OSError, ValueError) as error:
                return {**LOOK, "file": str(self.file), "error": f"desktop.json wasn't used: {error}"}
        whole = look({k: v for k, v in body.items() if k not in ("file", "error")})
        replace(self.file, whole)
        return {**whole, "file": str(self.file)}

    # The company's records, to read

    def open_records(self):
        if not self.records.is_file():
            raise ValueError("Set up the company first.")
        db = store.reading(self.records, 5)
        db.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in READS else sqlite3.SQLITE_DENY)
        return db

    def schema(self):
        with closing(self.open_records()) as db:
            tables = db.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND substr(name, 1, 7) <> 'sqlite_' ORDER BY name").fetchall()
            return {"file": str(self.records), "tables": [
                {"name": name, "sql": sql, "rows": db.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0],
                 "columns": [d[0] for d in db.execute(f'SELECT * FROM "{name}" LIMIT 0').description]} for name, sql in tables]}

    def sql(self, body):
        """Run one statement that only reads. SQLite refuses every other action, also the one that would allow it to write."""
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 20000:
            raise ValueError("Write one SELECT statement.")
        began = time.perf_counter()
        with closing(self.open_records()) as db:
            db.set_progress_handler(lambda: time.perf_counter() - began > 5, 10000)
            try:
                found = db.execute(text)
                rows = found.fetchmany(ROWS + 1)
            except (sqlite3.Error, sqlite3.Warning) as error:
                said = str(error)
                if "not authorized" in said or "prohibited" in said:
                    said = "This view only reads. Change records in the apps, or with rattleos records, so that every rule applies."
                elif said == "interrupted":
                    said = "Stopped after 5 seconds."
                raise ValueError(said) from None
            if not found.description:
                raise ValueError("This view only reads. Write a SELECT statement.")
            return {"columns": [d[0] for d in found.description], "rows": [[c if isinstance(c, (int, float, str, type(None))) else "(binary)" for c in r] for r in rows[:ROWS]],
                    "more": len(rows) > ROWS, "ms": (time.perf_counter() - began) * 1000}

    def backups(self, body=None):
        """List the copies. `make` adds one, `restore` puts one back after keeping what is there now, and `ours` takes the records as clean."""
        said = {}
        if body and body.get("make") is True:
            if not self.records.is_file():
                raise ValueError("Set up the company first.")
            said, self.trouble = {"made": store.backup(self.records).name}, None
        elif body and body.get("ours") is True:  # A person says that what stood out was the company itself.
            store.clean.agree(store.folder(self.records), store.backup(self.records).name, body.get("seen"))
        elif body:
            said = business.restore(self.records, body.get("restore"))
        return {**said, "folder": str(store.folder(self.records)), "copies": store.backups(self.records), **store.seen(store.odd(self.records)), "trouble": self.trouble}

    def changes(self):
        """The newest entries of the change log."""
        with closing(self.open_records()) as db:
            return [{**dict(zip(("id", "at", "who", "operation", "arguments", "result", "hash"), row)), "back": bool(row[7])}
                    for row in db.execute("SELECT id, at, who, operation, arguments, result, hash, EXISTS(SELECT 1 FROM ways_back WHERE change=changes.id) FROM changes ORDER BY id DESC LIMIT 200")]

    def keep(self, others=lambda: None):
        """Make a copy every hour in which something changed, for as long as Rattle OS runs. `others` copies the databases that people made."""
        while True:
            try:
                store.due(self.records)
                self.trouble = None
            except (OSError, ValueError, sqlite3.Error) as error:
                self.trouble = f"The last backup failed. {error}"  # Every desktop shows this until one works again.
            others()
            self.offsite.due()
            time.sleep(3600)

    # Models on hardware

    def model(self, repo):
        with self.lock:
            kept = self.models.get(repo)
        if not kept or time.monotonic() - kept[0] > 600:
            kept = (time.monotonic(), capacity.model(repo))
            with self.lock:
                self.models[repo] = kept
        return kept[1]

    def plan(self, body):
        with self.policy.port() as port:
            return capacity.plan(self.model(body.get("model")), body, port)

    def emit(self, body):
        with self.policy.port() as port:
            return capacity.emit(self.model(body.get("model")), body, body.get("hardware"), body.get("count"), port)

    def bench(self, body=None):
        if body is None:
            return self.load.view() if self.load else {"state": "idle"}
        with self.lock:
            if body.get("stop") is True:
                if self.load:
                    self.load.stopped.set()
            elif self.load and self.load.state in ("warming", "running"):
                raise ValueError("A test is still running.")
            else:
                self.load = bench.Load(body)
                threading.Thread(target=self.load.run, daemon=True).start()
        return self.load.view() if self.load else {"state": "idle"}

    def nodes(self, body=None):
        if body is None:
            return {"here": nodes.here(self.policy.devices()), "ssh": nodes.hosts()}
        return nodes.read(body.get("host"))

    def served(self):
        """The models that Ollama has on this computer, and which of them are in memory now."""
        def ask(path):
            with urllib.request.urlopen(f"{placement.OLLAMA}/api/{path}", timeout=3) as answer:
                return json.loads(answer.read(4_000_000)).get("models") or []
        try:
            held, live = ask("tags"), {m["name"]: m for m in ask("ps")}
        except (OSError, ValueError):
            return {"running": False, "models": []}
        return {"running": True, "models": [
            {"name": m["name"], "size": m.get("size"), "params": (m.get("details") or {}).get("parameter_size"), "precision": (m.get("details") or {}).get("quantization_level"),
             "memory": live[m["name"]].get("size") if m["name"] in live else None, "graphics": live[m["name"]].get("size_vram") if m["name"] in live else None,
             "context": live[m["name"]].get("context_length") if m["name"] in live else None} for m in sorted(held, key=lambda m: (m["name"] not in live, m["name"]))]}

    def pages(self):
        return {"look": self.look, "schema": self.schema, "offsite": self.offsite.do, "backups": self.backups, "changes": self.changes, "bench": self.bench, "nodes": self.nodes, "ways": capacity.ways, "served": self.served, "health": lambda: proofs.health(self.policy, self.records), "assurance": lambda: proofs.assurance(self.policy, self.records)}

    def actions(self):
        return {"look": self.look, "sql": self.sql, "report": self.reports.view, "offsite": self.offsite.do, "backups": self.backups, "capacity": self.plan, "emit": self.emit, "ways": capacity.ways, "bench": self.bench, "nodes": self.nodes}
