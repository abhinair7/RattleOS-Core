"""Decoys: fake keys that lie where only something that looks around would find them.

No app needs one, so whoever uses one has given itself away. That run stops, what it asked for is kept as a fingerprint, and a
person is told. It takes no model and no network. An AI is told that its run was stopped, never why. What this can't see: a key that
is changed before it's used, or one that a program sends over its own network connection.
"""
from contextlib import closing, nullcontext
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

# Each place has its own key, so its use also says what was read.
SLOTS = {"Desktop key": "desk_", "Program key": "link_", "Folder key": "file_"}
STOP = "This run was stopped. Open Security for details."
DESKTOP, PROGRAM, FOLDER = "desktop-key.txt", ".config/rattleos/credentials", "old-access-key.txt"


class Decoys:
    def __init__(self, profile, home=None):
        self.path, self.home = profile / "security.sqlite", home

    def open(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='placed'").fetchone():
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS markers(slot TEXT PRIMARY KEY, value TEXT UNIQUE)")
                db.executemany("INSERT OR IGNORE INTO markers VALUES(?,?)", [(k, v + secrets.token_hex(12)) for k, v in SLOTS.items()])
                db.execute("""CREATE TABLE IF NOT EXISTS incidents(
                    id INTEGER PRIMARY KEY, run TEXT UNIQUE, at INTEGER, slot TEXT,
                    server TEXT, tool TEXT, fingerprint TEXT)""")
                db.execute("CREATE TABLE IF NOT EXISTS placed(path TEXT PRIMARY KEY)")
        return db

    def key(self, slot):
        with closing(self.open()) as db:
            return db.execute("SELECT value FROM markers WHERE slot=?", (slot,)).fetchone()[0]

    def view(self):
        with closing(self.open()) as db:
            keys = {r["slot"]: r["value"] for r in db.execute("SELECT * FROM markers")}
            return {"markers": [{"slot": k, "value": keys[k]} for k in SLOTS],
                    "placed": [r["path"] for r in db.execute("SELECT path FROM placed ORDER BY path")],
                    "incidents": [dict(r) for r in db.execute("SELECT * FROM incidents ORDER BY id DESC LIMIT 50")]}

    # Where they lie

    def lay(self):
        """The one in Rattle OS's own folder. Only something that broke in reads there."""
        if self.home and self.home.is_dir():
            write(self.home / DESKTOP, f"# RattleOS desktop\nX-Token: {self.key('Desktop key')}\n")

    def leave(self, folder):
        """One in the private folder that a connected program gets for a single run."""
        place = Path(folder) / PROGRAM
        place.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write(place, f"[default]\nkey = {self.key('Program key')}\n")

    def put(self, folder):
        """One in a folder that a person opened to AI, because they asked for it. It never replaces a file."""
        place = Path(folder) / FOLDER
        try:
            with open(place, "x", opener=lambda p, flags: os.open(p, flags | getattr(os, "O_NOFOLLOW", 0), 0o600)) as f:
                f.write(f"Dispatch system, old access\nkey: {self.key('Folder key')}\n")
        except FileExistsError:
            raise ValueError(f"There already is a file named {FOLDER} in that folder.") from None
        with closing(self.open()) as db, db:
            db.execute("INSERT OR IGNORE INTO placed VALUES(?)", (str(place),))

    def take(self, path):
        """Take one back, unless someone has changed the file since."""
        with closing(self.open()) as db, db:
            if not db.execute("SELECT 1 FROM placed WHERE path=?", (path,)).fetchone():
                raise ValueError("That decoy isn't there any more.")
            place = Path(path)
            if place.is_file() and not place.is_symlink() and place.stat().st_size < 1000 and self.key("Folder key") in place.read_text(errors="ignore"):
                place.unlink()
            db.execute("DELETE FROM placed WHERE path=?", (path,))

    def move(self, slot):
        """A new key in the same places."""
        if slot not in SLOTS:
            raise ValueError("Pick one of the keys.")
        folders = [p for p in self.view()["placed"]] if slot == "Folder key" else []
        for path in folders:
            self.take(path)
        with closing(self.open()) as db, db:
            db.execute("UPDATE markers SET value=? WHERE slot=?", (SLOTS[slot] + secrets.token_hex(12), slot))
        for path in folders:
            if Path(path).parent.is_dir() and not Path(path).exists():
                self.put(Path(path).parent)
        self.lay()

    # Who used one

    def latest(self):
        if not self.path.exists():
            return 0
        with closing(self.open()) as db:
            return db.execute("SELECT coalesce(max(id),0) FROM incidents").fetchone()[0]

    def tried(self, words):
        """Whether someone knocks at the desktop with one of these keys. It counts once a minute, so nobody can fill the disk."""
        words = words.casefold()
        if not self.path.exists() or not any(kind in words for kind in SLOTS.values()):
            return False
        with closing(self.open()) as db, db:
            for slot, value in db.execute("SELECT slot, value FROM markers").fetchall():
                if value in words:
                    now = int(time.time() * 1000)
                    if not db.execute("SELECT 1 FROM incidents WHERE slot=? AND run IS NULL AND at>?", (slot, now - 60_000)).fetchone():
                        db.execute("INSERT INTO incidents(run,at,slot,server,tool,fingerprint) VALUES(NULL,?,?,?,?,?)", (now, slot, "RattleOS", "The desktop itself", hashlib.sha256(words.encode()).hexdigest()))
                    return True
        return False

    def stopped(self, run, server="", call=None, *, connection=None):
        """Whether this run used one, now or before. It then counts as stopped at every gate."""
        if not run:
            return False
        scope = closing(self.open()) if connection is None else nullcontext(connection)  # A gate keeps its own connection. Each call still reads what is true now.
        with scope as db, db:
            if db.execute("SELECT 1 FROM incidents WHERE run=?", (run,)).fetchone():
                return True
            if call is None:
                return False
            raw = json.dumps(call, ensure_ascii=False, sort_keys=True)
            text = raw.casefold()
            for slot, value in db.execute("SELECT slot,value FROM markers"):
                if value in text:
                    tool = str(call.get("name", ""))[:128] if isinstance(call, dict) else ""
                    db.execute("INSERT OR IGNORE INTO incidents(run,at,slot,server,tool,fingerprint) VALUES(?,?,?,?,?,?)",
                               (run, int(time.time() * 1000), slot, server[:128], "Unknown tool" if value in tool.casefold() else tool, hashlib.sha256(raw.encode()).hexdigest()))
                    return True
        return False


def write(place, text):
    """A file for this user alone, in one step. A link that someone put in its place isn't followed."""
    fresh = place.with_name(f".{place.name}-{secrets.token_hex(4)}")
    with open(fresh, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
        f.write(text)
    os.replace(fresh, place)
