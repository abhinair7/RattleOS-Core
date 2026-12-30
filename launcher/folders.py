"""Folders that RattleOS reads along: notes, manuals or recordings that a person keeps somewhere else.

A person picks a folder in the computer's own dialog. Its files stay where they are. They are only read, never copied, moved or changed.
Each time somebody looks for something, or an assistant is asked, the folder is looked through first: what changed is read again, what is
new is added, and what is gone is forgotten. A file that can't be read is named, with the reason.
"""

from contextlib import closing, contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time

REST = 5  # Seconds after a look during which the next question doesn't look again.
FILES = 5000
NEVER = {"node_modules", "__pycache__", "venv", "Library"}
PACKED = re.compile(r"\.(app|bundle|framework|xcodeproj|photoslibrary|musiclibrary|tvlibrary|aplibrary|fcpbundle|imovielibrary|logicx|band)$", re.I)  # These look like one file to a person.
AWAY = 0x40000000  # macOS marks a file so whose content is still in iCloud. To read it would fetch it.
DIALOG = ["activate", 'POSIX path of (choose folder with prompt "Mellobell reads the files in this folder and never changes them.")']
TABLES = """
CREATE TABLE IF NOT EXISTS folders(id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL UNIQUE, stays INTEGER NOT NULL DEFAULT 1, apps TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS placed(document INTEGER PRIMARY KEY, folder INTEGER NOT NULL, path TEXT NOT NULL UNIQUE, size INTEGER NOT NULL, changed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS passed(path TEXT PRIMARY KEY, folder INTEGER NOT NULL, size INTEGER NOT NULL, changed INTEGER NOT NULL, why TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS forget_placed AFTER DELETE ON documents BEGIN DELETE FROM placed WHERE document=OLD.id; END;
"""


def files(folder, kinds):
    """The files in a folder that can be read, as {path: (size, changed)}. Links, hidden files and what programs keep are left out."""
    out = {}
    for here, inside, names in os.walk(folder, followlinks=False):
        inside[:] = sorted(d for d in inside if not d.startswith(".") and d not in NEVER and not PACKED.search(d) and not os.path.islink(os.path.join(here, d)))
        for name in sorted(names):
            path = os.path.join(here, name)
            if name.startswith((".", "~$")) or os.path.splitext(name)[1].lower() not in kinds:
                continue
            try:
                found = os.lstat(path)
            except OSError:
                continue
            if os.path.isfile(path) and not os.path.islink(path) and found.st_size:
                out[path] = (found.st_size, found.st_mtime_ns, bool(getattr(found, "st_flags", 0) & AWAY))
                if len(out) > FILES:
                    raise ValueError(f"This folder has more than {FILES:,} files to read. Choose one inside it.")
    return out


def straight(path):
    """A file could have been swapped for a link to something outside since the folder was looked through."""
    if os.path.realpath(path) != str(path) or not os.path.isfile(path):
        raise ValueError("This file isn't where it was. Look for it again.")


def opened(path, found=None):
    """The file, opened once and then looked at. Its name can be pointed at something else at any moment, but an open file stays the same."""
    file = open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK))
    try:
        straight(path)
        now = os.fstat(file.fileno())
        if not stat.S_ISREG(now.st_mode) or not os.path.samestat(now, os.lstat(path)) or found and found != (now.st_size, now.st_mtime_ns):
            raise ValueError("This file changed while it was being read. It is read again at the next look.")
        return file
    except BaseException:
        file.close()
        raise


@contextmanager
def apart(path, found):
    """A private copy of the open file, for the programs that want a name to read. On a Mac's own disk that takes no time and no room,
    because both share their content until one changes."""
    with opened(path, found) as file, tempfile.TemporaryDirectory(prefix="rattleos-") as place:
        copy = Path(place) / ("file" + os.path.splitext(path)[1].lower())
        if not (sys.platform == "darwin" and ctypes.CDLL(None).fclonefileat(file.fileno(), -2, os.fsencode(copy), 0) == 0):
            if shutil.disk_usage(place).free < found[0] * 2:
                raise ValueError("There isn't enough room on this computer to read it.")
            with open(copy, "xb") as to:
                shutil.copyfileobj(file, to, 1 << 20)
        yield copy


class Folders:
    def __init__(self, documents):
        self.documents, self.asking, self.guard = documents, threading.Lock(), threading.Lock()
        self.looked, self.busy, self.trouble = -REST, None, {}

    def view(self, db):
        told = {}
        for r in db.execute("SELECT folder, path, why FROM passed ORDER BY path"):
            told.setdefault(r["folder"], []).append({"name": os.path.basename(r["path"]), "why": r["why"]})
        return [{"id": f["id"], "path": f["path"].replace(str(Path.home()), "~", 1), "name": os.path.basename(f["path"]), "stays": bool(f["stays"]), "apps": json.loads(f["apps"]), "files": f["files"], "passed": told.get(f["id"], []),
                 "trouble": self.trouble.get(f["id"])} for f in db.execute("SELECT f.*, (SELECT count(*) FROM placed WHERE folder=f.id) AS files FROM folders f ORDER BY f.path")]

    def do(self, body):
        what = body.get("do")
        if what == "choose":
            return self.choose()
        with closing(self.documents.open()) as db:
            folder = db.execute("SELECT * FROM folders WHERE id=?", (body.get("id") if type(body.get("id")) is int else 0,)).fetchone()
        if not folder:
            raise ValueError("Mellobell doesn't read that folder any more.")
        if what == "leave":
            return self.leave(folder["id"])
        if what == "rule":
            return self.rule(folder["id"], *self.documents.rules(body))
        raise ValueError("Unknown request")

    def choose(self):
        """A person picks the folder in the computer's own dialog, so no page and no AI can name one."""
        if sys.platform != "darwin":
            raise ValueError("Folders can only be chosen on a Mac so far. Add the files themselves instead.")
        if not self.asking.acquire(blocking=False):
            raise ValueError("The dialog for a folder is already open. It may be behind this window.")
        try:
            said = subprocess.run(["/usr/bin/osascript", *(w for line in DIALOG for w in ("-e", line))], capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired:
            return self.documents.view()
        finally:
            self.asking.release()
        if said.returncode:
            if "-128" in said.stderr:  # The person closed it.
                return self.documents.view()
            raise ValueError("The dialog for a folder couldn't be opened.")
        return self.add(said.stdout.rstrip("\n"))

    def add(self, path):
        path, home, own = Path(path).resolve(), Path.home().resolve(), self.documents.home.resolve()
        if not path.is_dir():
            raise ValueError("That folder isn't there.")
        if path in (home, *home.parents):
            raise ValueError("That is everything on this computer. Choose one folder inside it.")
        if path == own or own in path.parents or path in own.parents:
            raise ValueError("Mellobell keeps its own files there. Choose another folder.")
        with self.documents.lock, closing(self.documents.open()) as db:
            for f in db.execute("SELECT path FROM folders"):
                other = Path(f["path"])
                if path == other or other in path.parents or path in other.parents:
                    raise ValueError(f"Mellobell already reads {other.name}, and one lies in the other.")
            files(path, self.documents.kinds())  # Too many files are refused before anything is kept.
            db.execute("INSERT INTO folders(path, apps) VALUES(?, ?)", (str(path), '["assistant"]'))
        self.looked = -REST
        self.look(1.5)
        return self.documents.view()

    def leave(self, ident):
        """Read it no longer. The files themselves aren't touched."""
        with self.guard:
            with self.documents.lock, closing(self.documents.open()) as db:
                db.execute("BEGIN IMMEDIATE")
                try:  # All at once. A file that is being read right now finds its folder gone and isn't added.
                    db.execute("DELETE FROM folders WHERE id=?", (ident,))
                    db.execute("DELETE FROM passed WHERE folder=?", (ident,))
                    gone = self.drop(db, [r[0] for r in db.execute("SELECT document FROM placed WHERE folder=?", (ident,)).fetchall()])
                    db.execute("COMMIT")
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
            self.gone(gone)
            self.documents.interrupt("a folder isn't read any more")
            self.trouble.pop(ident, None)
        return self.documents.view()

    def rule(self, ident, apps, stays):
        """Who may read what is in it, now and later."""
        with self.documents.lock, closing(self.documents.open()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE folders SET apps=?, stays=? WHERE id=?", (apps, stays, ident))
            db.execute("UPDATE documents SET apps=?, stays=? WHERE id IN (SELECT document FROM placed WHERE folder=?)", (apps, stays, ident))
            db.execute("COMMIT")
        self.documents.interrupt("the rules of a folder changed")
        return self.documents.view()

    # Looking through them

    def look(self, wait=0.0):
        """Look for what changed, and wait a moment for it, so that a note from a minute ago is found. A long recording is read on in the background."""
        with self.guard:
            if not (self.busy and self.busy.is_alive()):
                if time.monotonic() - self.looked < REST or not self.documents.file.is_file():
                    return
                self.busy = threading.Thread(target=self.go, daemon=True)
                self.busy.start()
            busy = self.busy
        if wait:
            busy.join(wait)

    def go(self):
        try:
            with closing(self.documents.open()) as db:
                held = db.execute("SELECT id, path FROM folders ORDER BY id").fetchall()
                lost = [r[0] for r in db.execute("SELECT document FROM placed WHERE folder NOT IN (SELECT id FROM folders)")]
            self.forget(lost)
            for f in held:
                try:
                    self.one(f["id"], f["path"])
                    self.trouble.pop(f["id"], None)
                except (OSError, ValueError) as error:
                    self.trouble[f["id"]] = str(error) if isinstance(error, ValueError) else "This folder can't be read. macOS may not allow it: System Settings, Privacy & Security, Files and Folders."
                except Exception as error:  # One folder never keeps the others from being read, and it says that something is wrong.
                    self.trouble[f["id"]] = f"This folder couldn't be read to its end ({type(error).__name__}). It is tried again at the next look."
        finally:
            self.looked = time.monotonic()

    def one(self, ident, folder):
        docs = self.documents
        if not os.path.isdir(folder):  # A stick that was pulled out, or a drive of another computer: what was read stays searchable.
            raise ValueError("This folder isn't there right now. What was read of it can still be searched.")
        os.listdir(folder)  # os.walk would keep it to itself that a folder may not be read, and everything in it would look gone.
        now = files(folder, docs.kinds())
        with closing(docs.open()) as db:
            placed = {r["path"]: r for r in db.execute("SELECT * FROM placed WHERE folder=?", (ident,))}
            passed = {r["path"]: (r["size"], r["changed"]) for r in db.execute("SELECT * FROM passed WHERE folder=?", (ident,))}
        gone = [p for p in placed if p not in now]
        self.forget([placed[p]["document"] for p in gone])
        todo = [p for p, (size, changed, _) in now.items() if (size, changed) != (passed[p] if p in passed else (placed[p]["size"], placed[p]["changed"]) if p in placed else None)]
        if set(passed) - set(now):
            with docs.lock, closing(docs.open()) as db:
                db.executemany("DELETE FROM passed WHERE path=?", [(p,) for p in set(passed) - set(now)])
        token = object()
        try:
            for n, path in enumerate(sorted(todo, key=lambda p: now[p][0])):  # The small ones first: they are found soonest.
                row = docs.reading[token] = {"name": os.path.basename(folder), "what": f"{n + 1} of {len(todo)}: {os.path.basename(path)}", "share": n / len(todo)}
                self.file(ident, path, now[path], placed.get(path), lambda what, share: row.update(share=(n + share) / len(todo)))
        finally:
            docs.reading.pop(token, None)

    def file(self, folder, path, found, before, tell):
        """Read one file, new or changed. Its rules stay as they are, so an answer that is being written can go on."""
        docs, (size, changed, away) = self.documents, found
        name, kind = os.path.basename(path)[:200], os.path.splitext(path)[1].lower()
        try:
            if away:
                raise ValueError("Its content is still in iCloud. Open it once, so that it is on this computer.")
            docs.fits(kind, size)
            sha = hashlib.sha256(path.encode())
            with apart(path, (size, changed)) as copy:
                pages, scanned, beside = docs.read(copy, kind, "", changed // 1_000_000, tell)
                with open(copy, "rb") as f:
                    while part := f.read(1 << 20):
                        sha.update(part)
        except Exception as error:  # Whatever a damaged file does to its reader, it is named and the next one is read.
            if before:
                self.forget([before["document"]])
            with docs.lock, closing(docs.open()) as db:
                if db.execute("SELECT 1 FROM folders WHERE id=?", (folder,)).fetchone():
                    db.execute("INSERT OR REPLACE INTO passed VALUES(?,?,?,?,?)", (path, folder, size, changed, str(error) if type(error) is ValueError else "It can't be opened." if isinstance(error, OSError) else "It can't be read. It may be damaged."))
            return
        with docs.lock, closing(docs.open()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                rules = db.execute("SELECT apps, stays FROM folders WHERE id=?", (folder,)).fetchone()
                if not rules:  # The person has just let go of the folder.
                    db.execute("ROLLBACK")
                    return
                if before:
                    ident = before["document"]
                    own = db.execute("SELECT caption, wrote FROM pictures WHERE document=? AND caption<>''", (ident,)).fetchone()
                    docs.empty(db, ident)
                    if own and "pictures" in beside:
                        from .documents import described
                        # What a person said about a picture outlives a new version of its file.
                        beside["pictures"].update(caption=own["caption"], wrote=own["wrote"])
                        pages = [(1, described(pages[0][1][:beside["pictures"]["words"]], own["caption"], json.loads(beside["pictures"]["looks"])), pages[0][2])]
                    db.execute("UPDATE documents SET sha=?, bytes=?, scanned=? WHERE id=?", (sha.hexdigest(), size, scanned, ident))
                    db.execute("UPDATE placed SET size=?, changed=? WHERE document=?", (size, changed, ident))
                else:
                    ident = docs.enter(db, name, kind, sha.hexdigest(), size, scanned, rules["apps"], rules["stays"])
                    db.execute("INSERT INTO placed VALUES(?,?,?,?,?)", (ident, folder, path, size, changed))
                db.execute("DELETE FROM passed WHERE path=?", (path,))
                docs.fill(db, ident, pages, beside)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def forget(self, idents):
        """Take documents out of the search. Their files stay as they are."""
        docs, gone = self.documents, []
        for ident in idents:
            with docs.lock, closing(docs.open()) as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    gone += self.drop(db, [ident])
                    db.execute("COMMIT")
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
        self.gone(gone)

    def drop(self, db, idents):
        gone = []
        for ident in idents:
            row = db.execute("SELECT d.name, p.path FROM documents d JOIN placed p ON p.document=d.id WHERE d.id=?", (ident,)).fetchone()
            if row:
                self.documents.empty(db, ident)
                db.execute("DELETE FROM documents WHERE id=?", (ident,))
                gone.append((ident, row["name"], row["path"]))
        return gone

    def gone(self, documents):
        for ident, name, path in documents:
            self.documents.player.forget(Path(path))  # An address for playing it ends with it.
            self.documents.removed(ident, name)
