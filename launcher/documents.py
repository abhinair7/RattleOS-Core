"""A company's private documents: added by a person, read on this computer, and shown to an assistant only as far as the rules let it.

A document is anything with words in it: a PDF, a Word file, a note, a photo, a sound recording or a video. A recording's page is a few
minutes of what was said, and every word knows its second (launcher/recordings.py).

Each document has two rules, which apps' assistants may read it and whether it stays on this computer. The kernel's
`release_data` decides the second for every question, so a model somewhere else never gets a document that stays here.
What may be read is fixed before the model starts. The tool server that it reaches knows of no other document.
"""

from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from xml.etree import ElementTree
from xml.parsers import expat
import zipfile
import zlib

from apps import intake, outline, search, store
from infra.cell import database, ours
from .connections import APPS
from . import folders, recordings
from .policy import PROJECT
import launch

READER = launch.PREBUILT / launch.PLATFORM / "read"
MOST, LARGEST, PAGES, LETTERS = 5000, 100_000_000, 2000, 20_000_000
LONG, ROOM = 8_000_000_000, 500_000_000  # Bytes of a recording at most, and what stays free on the disk.
PICTURES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".heic", ".webp"}
WORDS = {".txt", ".md", ".csv"}
KINDS = {".pdf", ".docx", *PICTURES, *WORDS, *recordings.CAPTIONS, *recordings.MEDIA}
# A file from outside is read by a program that can neither reach the network nor write to the disk.
CAGE = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)(deny file-write*)"]
TABLES = """
CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, sha TEXT NOT NULL UNIQUE,
    added INTEGER NOT NULL, bytes INTEGER NOT NULL, scanned INTEGER NOT NULL, stays INTEGER NOT NULL DEFAULT 1, apps TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_memory(document INTEGER, page INTEGER, note TEXT NOT NULL, saved REAL NOT NULL,
    expires REAL NOT NULL, PRIMARY KEY(document,page));
CREATE TRIGGER IF NOT EXISTS forget_removed AFTER DELETE ON documents BEGIN
    DELETE FROM agent_memory WHERE document=OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS forget_revoked AFTER UPDATE OF apps ON documents WHEN instr(NEW.apps, '"agents"')=0 BEGIN
    DELETE FROM agent_memory WHERE document=OLD.id;
END;
CREATE TABLE IF NOT EXISTS versions(old INTEGER PRIMARY KEY, newer INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS intake(document INTEGER, page INTEGER, fields TEXT NOT NULL, PRIMARY KEY(document, page));
CREATE TABLE IF NOT EXISTS recordings(document INTEGER PRIMARY KEY, seconds REAL NOT NULL, spoken INTEGER NOT NULL, language TEXT NOT NULL,
    missing TEXT NOT NULL, made TEXT NOT NULL, loud TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pictures(document INTEGER PRIMARY KEY, words INTEGER NOT NULL, looks TEXT NOT NULL, caption TEXT NOT NULL, wrote TEXT NOT NULL, made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS smalls(document INTEGER PRIMARY KEY, image TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes(document INTEGER PRIMARY KEY, link TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS summaries(document INTEGER PRIMARY KEY, points TEXT NOT NULL, stopped INTEGER NOT NULL, model TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TRIGGER IF NOT EXISTS forget_beside AFTER DELETE ON documents BEGIN
    DELETE FROM recordings WHERE document=OLD.id;
    DELETE FROM pictures WHERE document=OLD.id;
    DELETE FROM smalls WHERE document=OLD.id;
    DELETE FROM notes WHERE document=OLD.id;
    DELETE FROM summaries WHERE document=OLD.id;
END;
CREATE TABLE IF NOT EXISTS pages(document INTEGER NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, places TEXT, PRIMARY KEY(document, page));
"""


def connect(file):
    db = sqlite3.connect(file, timeout=10, isolation_level=None)
    for setting in ("secure_delete=ON", "synchronous=FULL", "trusted_schema=OFF"):
        db.execute(f"PRAGMA {setting}")
    return db


class Documents:
    def __init__(self, home, policy, interrupt, removed=lambda ident, name: None):
        self.home, self.policy, self.interrupt, self.removed = home, policy, interrupt, removed
        self.file, self.kept = home / "documents.sqlite", home / "documents"
        self.lock, self.reading, self.player = threading.Lock(), {}, recordings.Player()
        self.folders = folders.Folders(self)

    def open(self):
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file.touch(mode=0o600)
        db = connect(self.file)
        db.row_factory = sqlite3.Row
        db.executescript(TABLES + folders.TABLES + search.SCHEMA)
        return db

    # What a person does

    def view(self):
        if not self.file.is_file():
            return {"rows": [], "reading": list(self.reading.values()), "kinds": sorted(KINDS), "folders": []}
        with closing(self.open()) as db:
            rows = db.execute("""SELECT d.*, (SELECT newer FROM versions WHERE old=d.id) AS replaced, (SELECT count(*) FROM pages WHERE document=d.id) AS pages, r.seconds, r.spoken,
                coalesce(r.made, p.made, '') AS made, p.looks, p.caption, p.words, n.document IS NOT NULL AS note, s.document IS NOT NULL AS small, f.folder, f.path FROM documents d LEFT JOIN placed f ON f.document=d.id LEFT JOIN recordings r ON r.document=d.id LEFT JOIN pictures p ON p.document=d.id
                LEFT JOIN notes n ON n.document=d.id LEFT JOIN smalls s ON s.document=d.id ORDER BY replaced IS NOT NULL, d.name COLLATE NOCASE""")
            return {"rows": [{**dict(r), "sha": r["sha"][:12], "apps": json.loads(r["apps"]), "looks": json.loads(r["looks"] or "[]"), "what": sort(r["kind"], r["note"])} for r in rows], "reading": list(self.reading.values()), "kinds": sorted(KINDS),
                    "folders": self.folders.view(db)}

    def seen(self):
        """What the window shows. When it opens, the folders are looked through, without waiting for them."""
        self.folders.look()
        return self.view()

    @staticmethod
    def kinds():
        """What can be read here. Pictures and recordings need programs that only macOS has."""
        return KINDS if sys.platform == "darwin" else KINDS - PICTURES - set(recordings.MEDIA)

    @staticmethod
    def fits(kind, size):
        if not 0 < size <= (LONG if kind in recordings.MEDIA else LARGEST):
            raise ValueError("A recording can have at most 8 GB, and can't be empty." if kind in recordings.MEDIA else "A file can have at most 100 MB, and can't be empty.")

    def add(self, name, stream, size, replaces=None, language="", made=None):
        """Read a file that a person chose. It counts only once all of it was read and can be searched. `language` is what is spoken in a
        recording, such as en-US, and `made` the day that the file is from."""
        name = re.sub(r"[\x00-\x1f\x7f/\\]", " ", str(name)).strip()[:200]
        kind = Path(name).suffix.lower()
        if kind not in KINDS:
            raise ValueError(f"{name or 'This file'} can't be read. Use a PDF, a Word file (docx), a picture, a text file, a recording or a video.")
        self.fits(kind, size)
        added = self.take(name, kind, stream, size, replaces, language, made)
        return {**self.view(), "added": added}

    def take(self, name, kind, stream, size, replaces=None, language="", made=None, link=None):
        self.kept.mkdir(mode=0o700, parents=True, exist_ok=True)
        if shutil.disk_usage(self.kept).free < size + ROOM:
            raise ValueError("There isn't enough room for this file here.")
        handle, place = tempfile.mkstemp(prefix="new-", suffix=kind, dir=self.kept)
        place, sha, token = Path(place), hashlib.sha256(), object()
        whole_size, now = size, {"name": name, "what": "Arriving", "share": 0.0}
        self.reading[token] = now

        def tell(what, share):
            now.update(what=what, share=round(min(1.0, share), 3))
        try:
            with os.fdopen(handle, "wb") as out:
                while size:
                    part = stream.read(min(size, 1 << 20))
                    if not part:
                        raise ValueError("The file didn't arrive completely. Add it again.")
                    out.write(part)
                    sha.update(part)
                    size -= len(part)
                    now["share"] = round(1 - size / whole_size, 3)
                out.flush()
                os.fsync(out.fileno())
                length = out.tell()
            with closing(self.open()) as db:
                if same := db.execute("SELECT name FROM documents WHERE sha=?", (sha.hexdigest(),)).fetchone():
                    raise ValueError(f"This file is already here, as {same[0]}.")
            pages, scanned, beside = self.read(place, kind, language, made, tell)
            if link is not None:
                beside["notes"] = {"link": link}
            with self.lock, closing(self.open()) as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    ident = self.enter(db, name, kind, sha.hexdigest(), length, scanned, '["assistant"]')
                    if replaces is not None:
                        old = db.execute("SELECT apps,stays,name FROM documents WHERE id=? AND id NOT IN (SELECT old FROM versions)",
                                         (whole(replaces),)).fetchone()
                        if not old or ident == replaces or db.execute("SELECT 1 FROM placed WHERE document=?", (replaces,)).fetchone():
                            raise ValueError("The previous version is no longer current.")
                        db.execute("UPDATE documents SET apps=?, stays=? WHERE id=?", (old["apps"], old["stays"], ident))
                        db.execute("UPDATE documents SET apps='[]', stays=1 WHERE id=?", (replaces,))
                        db.execute("INSERT INTO versions VALUES(?,?)", (replaces, ident))
                        search.forget(db, replaces)
                    self.fill(db, ident, pages, beside)
                    os.replace(place, self.own(ident, kind))
                    db.execute("COMMIT")
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
        finally:
            self.reading.pop(token, None)
            place.unlink(missing_ok=True)
        if replaces is not None:
            self.interrupt("a new document version arrived")
            self.removed(replaces, old["name"])
        return ident

    @staticmethod
    def enter(db, name, kind, sha, length, scanned, apps, stays=1):
        if db.execute("SELECT count(*) FROM documents").fetchone()[0] >= MOST:
            raise ValueError(f"Mellobell keeps at most {MOST} documents. Remove one first.")
        return db.execute("INSERT INTO documents(name,kind,sha,added,bytes,scanned,apps,stays) VALUES(?,?,?,?,?,?,?,?)",
                          (name, kind, sha, int(time.time() * 1000), length, scanned, apps, stays)).lastrowid

    @staticmethod
    def fill(db, ident, pages, beside):
        """What was read of a document, and its place in the search."""
        db.executemany("INSERT INTO pages VALUES(?,?,?,?)", [(ident, n, text, places) for n, text, places in pages])
        # What is said aloud has no part numbers and forms in it.
        db.executemany("INSERT INTO intake VALUES(?,?,?)",
                       ((ident, n, json.dumps([] if "recordings" in beside else intake.extract(text, bool(places)))) for n, text, places in pages))
        for table, values in beside.items():
            db.execute(f"INSERT INTO {table}(document,{','.join(values)}) VALUES(?{',?' * len(values)})", (ident, *values.values()))
        search.index(db, ident)

    @staticmethod
    def empty(db, ident):
        """Forget what was read of a document, before it is read anew or goes."""
        search.forget(db, ident)
        for table in ("pages", "intake", "recordings", "pictures", "smalls", "summaries", "agent_memory"):
            db.execute(f"DELETE FROM {table} WHERE document=?", (ident,))

    def read(self, place, kind, language, made, tell):
        """The pages of a file, how many were recognized from a picture, and what is kept beside them."""
        if kind in recordings.MEDIA:
            if sys.platform != "darwin":
                raise ValueError("What is said can only be heard on a Mac. Add the captions as a .vtt or .srt file instead.")
            parts_, spoken, facts, missing = recordings.heard(place, program, language or "en-US", self.names(), tell)
            tell("Drawing", 0.98)
            loud = program(recordings.LISTENER, "loud", place, 600, limit=600 + facts["seconds"])[0]["loud"] if facts["sound"] else []
            beside = {"recordings": {"seconds": facts["seconds"], "spoken": spoken, "language": language or "en-US", "missing": missing, "made": facts.get("made") or day(made), "loud": json.dumps(loud)}}
            if facts["wide"]:
                try:
                    beside["smalls"] = {"image": program(recordings.LISTENER, "frame", place, min(3, facts["seconds"] / 3), 360)[0]["image"]}
                except (ValueError, IndexError):
                    pass  # It is found and played without a picture as well.
            return fit([(n, text, json.dumps(places)) for n, (text, places) in enumerate(parts_, 1)]), 0, beside
        if kind in recordings.CAPTIONS or kind in WORDS:
            text = plain(place.read_bytes())
            phrases = recordings.captions(text) if kind in recordings.CAPTIONS else recordings.pasted(text)
            if phrases:
                parts_ = recordings.parts(phrases)
                return (fit([(n, text, json.dumps(places)) for n, (text, places) in enumerate(parts_, 1)]), 0,
                        {"recordings": {"seconds": phrases[-1]["to"], "spoken": len(parts_), "language": language, "missing": "", "made": day(made), "loud": "[]"}})
        if kind in PICTURES and sys.platform == "darwin":
            seen = program(READER, "text", place)[0]
            text = seen["text"].replace("\0", " ")
            beside = {"pictures": {"words": len(text), "looks": json.dumps(seen["looks"]), "caption": "", "wrote": "", "made": seen["made"] or day(made)}, "smalls": {"image": seen["small"]}}
            return [(1, described(text, "", seen["looks"]), json.dumps(seen["places"]))], int(bool(text)), beside
        return *read(place, kind), {}

    def names(self):
        """The company's own names, so that they are spelled right in what was heard."""
        file, out = self.home / "company.sqlite", []
        if file.is_file():
            with closing(store.reading(file)) as db:
                for table in ("customers", "suppliers", "products", "materials", "machines"):
                    out += [name for name, in db.execute(f"SELECT name FROM {table} LIMIT 5000")]
        return out

    def note(self, body):
        """Something that a person writes or pastes, new or changed. A transcript that was pasted with its times keeps them."""
        name, text, link = (body.get(k) or "" for k in ("name", "text", "link"))
        if not all(isinstance(v, str) for v in (name, text, link)) or not text.strip() or len(text) > 2_000_000:
            raise ValueError("Write or paste the text first, at most 2 million letters.")
        if link and not re.fullmatch(r"https?://[^\s\"'<>]{4,500}", link):
            raise ValueError("The address has to begin with https://")
        name = re.sub(r"[\x00-\x1f\x7f/\\]", " ", name).strip()[:200] or re.sub(r"^\W+", "", next(line for line in text.splitlines() if line.strip()))[:60].strip() or "Note"
        raw, old = text.replace("\r\n", "\n").encode(), body.get("id")
        if old is None:
            added = self.take(name, ".md", io.BytesIO(raw), len(raw), link=link)
            return {**self.view(), "added": added}
        old, sha = whole(old), hashlib.sha256(raw).hexdigest()
        handle, place = tempfile.mkstemp(prefix="new-", suffix=".md", dir=self.kept)
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
            pages, _, beside = self.read(Path(place), ".md", "", None, lambda *_: None)
            with self.lock, closing(self.open()) as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    if not db.execute("SELECT 1 FROM notes WHERE document=?", (old,)).fetchone():
                        raise ValueError("Only a note that was written here can be changed. Add a new version of the file instead.")
                    if same := db.execute("SELECT name FROM documents WHERE sha=? AND id<>?", (sha, old)).fetchone():
                        raise ValueError(f"This text is already here, as {same[0]}.")
                    db.execute("UPDATE documents SET name=?, sha=?, bytes=? WHERE id=?", (name, sha, len(raw), old))
                    db.execute("UPDATE notes SET link=? WHERE document=?", (link, old))
                    self.empty(db, old)
                    self.fill(db, old, pages, beside)
                    os.replace(place, self.own(old, ".md"))
                    db.execute("COMMIT")
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
        finally:
            Path(place).unlink(missing_ok=True)
        self.interrupt("a note changed")
        return {**self.view(), "added": old}

    def written(self, body):
        """A note as it was written, to go on with it."""
        ident = whole(body.get("id"))
        with closing(self.open()) as db:
            row = db.execute("SELECT link FROM notes WHERE document=?", (ident,)).fetchone()
        if not row:
            raise ValueError("That note isn't here any more.")
        return {"text": self.own(ident, ".md").read_text(errors="replace"), "link": row[0]}

    def caption(self, body, wrote="you"):
        """What a picture shows, in a person's words or a model's. It is found by them from then on."""
        ident, caption = whole(body.get("id")), body.get("text")
        if not isinstance(caption, str) or len(caption) > 2000:
            raise ValueError("Describe the picture in at most 2,000 letters.")
        with self.lock, closing(self.open()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT p.words, p.looks, s.text FROM pictures p JOIN pages s ON s.document=p.document WHERE p.document=?", (ident,)).fetchone()
                if not row:
                    raise ValueError("That picture isn't here any more.")
                db.execute("UPDATE pictures SET caption=?, wrote=? WHERE document=?", (caption.strip(), wrote if caption.strip() else "", ident))
                db.execute("UPDATE pages SET text=? WHERE document=?", (described(row["text"][:row["words"]], caption.strip(), json.loads(row["looks"])), ident))
                search.index(db, ident)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self.view()

    def smalls(self, body):
        """Small pictures of photos and videos, for a list."""
        wanted = body.get("ids")
        if not isinstance(wanted, list) or len(wanted) > 200:
            raise ValueError("Unknown document")
        with closing(self.open()) as db:
            return dict(db.execute("SELECT document, image FROM smalls WHERE document IN (SELECT value FROM json_each(?))", (json.dumps([whole(n) for n in wanted]),)).fetchall())

    def recording(self, body):
        """A whole recording: what was said and shown and when, its subjects, what is to be done, and where it can be played."""
        from .bases import ask as engine

        ident = whole(body.get("id"))
        with closing(self.open()) as db:
            db.execute("BEGIN")
            row = db.execute("""SELECT d.name, d.kind, d.added, r.*, coalesce(n.link, '') AS link FROM recordings r JOIN documents d ON d.id=r.document
                LEFT JOIN notes n ON n.document=d.id WHERE d.id=?""", (ident,)).fetchone()
            if not row:
                raise ValueError("That recording isn't here any more.")
            pages = db.execute("SELECT page, text, places FROM pages WHERE document=? ORDER BY page", (ident,)).fetchall()
        all_ = [{"text": p["text"], "places": json.loads(p["places"])} for p in pages]
        found = engine("-", {"do": "gist", "parts": all_, "spoken": row["spoken"], "day": row["made"], "people": []})
        file = self.original(ident, row["kind"])
        return {"id": ident, "name": row["name"], "seconds": row["seconds"], "made": row["made"], "language": row["language"], "missing": row["missing"], "link": row["link"], "film": row["kind"] in recordings.FILM,
                "play": self.player.address(file, row["kind"], file != self.own(ident, row["kind"])) if row["kind"] in recordings.MEDIA else "", "loud": json.loads(row["loud"]), "spoken": all_[:row["spoken"]],
                "shown": [{"text": p["text"], "at": p["places"][0][2], "to": p["places"][-1][3]} for p in all_[row["spoken"]:]], "todo": found["todo"], "chapters": found["chapters"]}

    def original(self, ident, kind):
        """Where the file itself is: kept here, or in a folder that is read along."""
        with closing(self.open()) as db:
            placed = db.execute("SELECT path FROM placed WHERE document=?", (ident,)).fetchone()
        if placed:
            folders.straight(placed[0])
        return Path(placed[0]) if placed else self.own(ident, kind)

    def own(self, ident, kind):
        return self.kept / f"{ident}{kind}"

    @staticmethod
    def rules(body):
        apps, stays = body.get("apps"), body.get("stays")
        if not isinstance(apps, list) or not set(map(str, apps)) <= set(APPS) or type(stays) is not bool:
            raise ValueError("Say which apps may read it, and whether it stays on this computer.")
        return json.dumps(sorted(set(apps))), stays

    def govern(self, body):
        """Who may read a document, and whether it stays here. An answer that is being written has the old rules, so it ends."""
        apps, stays = self.rules(body)
        with self.lock, closing(self.open()) as db:
            if db.execute("SELECT 1 FROM placed WHERE document=?", (whole(body.get("id")),)).fetchone():  # Else a file that goes and comes back would lose its own rule.
                raise ValueError("This file is in a folder that Mellobell reads along, and the folder's rules hold for it. Change them there.")
            if not db.execute("UPDATE documents SET apps=?, stays=? WHERE id=? AND id NOT IN (SELECT old FROM versions)", (apps, stays, whole(body.get("id")))).rowcount:
                raise ValueError("That document isn't here any more.")
        self.interrupt("the rules of a document changed")
        return self.view()

    def remove(self, body):
        ident = whole(body.get("id"))
        with self.lock, closing(self.open()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT kind, name FROM documents WHERE id=?", (ident,)).fetchone()
                if not row:
                    raise ValueError("That document isn't here any more.")
                if db.execute("SELECT 1 FROM placed WHERE document=?", (ident,)).fetchone():
                    raise ValueError("This file is in a folder that Mellobell reads along. Delete it there, or stop reading the folder.")
                self.empty(db, ident)
                db.execute("DELETE FROM versions WHERE old=?", (ident,))
                db.execute("DELETE FROM documents WHERE id=?", (ident,))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
            here = self.own(ident, row["kind"])
            here.unlink(missing_ok=True)
            self.player.forget(here)
        self.interrupt("a document was removed")
        self.removed(ident, row["name"])
        return self.view()

    def find(self, body):
        """A person's own search. No AI is involved, and a person sees every document."""
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 1000:
            raise ValueError("Write what to look for, in at most 1,000 characters.")
        if not self.file.is_file():
            return []
        self.folders.look(1.5)
        many, per, kept = body.get("many", 12), {}, []
        many = many if type(many) is int and 0 < many <= 60 else 12
        with closing(self.open()) as db:
            here = [r[0] for r in db.execute("SELECT id FROM documents ORDER BY id")]
            swaps = search.meant(db, text, here)
            for typed, found in swaps:
                text = re.sub(rf"(?<!\w){re.escape(typed)}(?!\w)", found, text)
            for hit in search.search(db, text, here, 4 * many):
                per[hit["document"]] = per.get(hit["document"], 0) + 1
                if per[hit["document"]] <= max(6, many // 4) and len(kept) < many:  # An hour of talk would push everything else off the list.
                    kept.append(hit)
            return [{**p, **({"instead": swaps} if swaps else {})} for p in located(db, kept, text)]

    def answer(self, body):
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 1000:
            raise ValueError("Ask a question of at most 1,000 characters.")
        self.folders.look(1.5)
        with closing(self.open()) as db:
            db.execute("BEGIN")
            names = dict(db.execute("SELECT id,name FROM documents WHERE id NOT IN (SELECT old FROM versions)"))
            said, near = search.answer(db, text, names), search.near(db, text, names)
            return {**said, "sources": located(db, said["sources"]), "near": located(db, near)}

    def section(self, body):
        document = whole(body.get("document"))
        with closing(self.open()) as db:
            db.execute("BEGIN")
            if body.get("passage") is None:
                return outline.headings(db, document, [document])
            return outline.section(db, document, whole(body["passage"]), [document])

    def source(self, body):
        """The page that a passage is on, as it looks in the document, with the passage marked."""
        with closing(self.open()) as db:
            if body.get("passage") is not None:
                found = search.passage(db, whole(body["passage"]), [r[0] for r in db.execute("SELECT id FROM documents")])
                if not found:
                    raise ValueError("That document isn't here any more.")
            else:
                found = {"document": whole(body.get("document")), "page": whole(body.get("page")), "start": 0, "end": 0}
            row = db.execute("""SELECT d.name, d.kind, p.text, p.places, (SELECT count(*) FROM pages WHERE document=d.id) AS pages
                FROM documents d JOIN pages p ON p.document=d.id WHERE d.id=? AND p.page=?""", (found["document"], found["page"])).fetchone()
            fields = db.execute("SELECT fields FROM intake WHERE document=? AND page=?", (found["document"], found["page"])).fetchone()
            [found] = located(db, [found])
        if not row:
            raise ValueError("That page isn't there.")
        out = {**{k: found[k] for k in ("document", "page", "start", "end", "what", "at", "to")}, "name": row["name"], "pages": row["pages"], "text": row["text"]}
        if row["kind"] in recordings.FILM and found["at"] is not None:
            try:
                out["image"] = program(recordings.LISTENER, "frame", self.original(found["document"], row["kind"]), found["at"], 1600)[0]["image"]
            except (ValueError, RuntimeError, IndexError):
                pass
        values = json.loads(fields[0]) if fields else intake.extract(row["text"], bool(row["places"]))
        out["fields"] = intake.link(values, self.home / "company.sqlite", row["text"])
        if row["kind"] == ".pdf" or row["kind"] in PICTURES:
            try:
                where = (found["start"], found["end"])
                if row["places"]:  # A scan. Its pieces of text were found when it was added.
                    where = (json.dumps([p[2:] for p in json.loads(row["places"]) if p[0] < where[1] and p[1] > where[0]]),)
                out["image"] = program(READER, "page", self.original(found["document"], row["kind"]), found["page"], *where)[0]["image"]
            except (ValueError, RuntimeError, IndexError):
                pass  # The text of the page is still shown.
        return out

    # What an assistant may do

    def readable(self, app, remote):
        """The documents that this app's assistant may read with this model. The person agreed to the model before this."""
        if not self.file.is_file():
            return []
        with closing(self.open()) as db:
            mine = [(r["id"], r["stays"]) for r in db.execute("SELECT id, stays, apps FROM documents ORDER BY id") if app in json.loads(r["apps"])]
        if not mine:
            return []
        with self.policy.port() as port:
            released = {stays: port.call("release_data", int(stays), int(remote), 1) == 1 for stays in {s for _, s in mine}}
        return [ident for ident, stays in mine if released[stays]]

    def left_out(self, app, visible):
        """How many documents an answer couldn't use, and why. Only the person is told, never the model."""
        if not self.file.is_file():
            return {}
        with closing(self.open()) as db:
            hidden = [app in json.loads(r["apps"]) for r in db.execute("SELECT id, apps FROM documents WHERE id NOT IN (SELECT old FROM versions)") if r["id"] not in visible]
        return {why: n for why, n in (("stays", sum(hidden)), ("app", len(hidden) - sum(hidden))) if n}

    def route(self, app, visible):
        argv = [sys.executable, str(PROJECT / "apps/library.py"), str(self.file), json.dumps(visible)]
        return {"argv": argv, "env": {}, "allow": [{"name": name, "arguments": "*"} for name in ("search_documents", "read_page")],
                "apps": [APPS[app]], "private": [], "consent": [APPS[app]], "remote": 0,
                "cell": ours(write=database(self.file))}

    def sources(self, given, visible):
        """The passages that an assistant was given, read again from the documents rather than from what it was told."""
        if not given:
            return []
        with closing(self.open()) as db:
            return located(db, [p for p in (search.passage(db, ident, visible) for ident in dict.fromkeys(given)) if p])


    def traced(self, sources):
        """The sources of an agent or a workflow, with the second of those that were said or shown in a recording."""
        with closing(self.open()) as db:
            for s in sources:
                row = db.execute("SELECT text FROM pages WHERE document=? AND page=?", (s["document"], s["page"])).fetchone()
                at = max(0, row["text"].find(s["text"])) if row else 0
                for found in located(db, [{**s, "start": at, "end": at + len(s["text"])}]):
                    s.update({k: found[k] for k in ("what", "at", "shown")})
        return sources


def sort(kind, note=0):
    """What a document is to a person."""
    return ("note" if note else "sound" if kind in recordings.SOUND else "film" if kind in recordings.FILM else "captions" if kind in recordings.CAPTIONS
            else "picture" if kind in PICTURES else "text")


SENTENCE = re.compile(r"\S.*?(?:[.!?…](?=\s|$)|\n|$)", re.S)


def closest(text, query):
    """Where the sentence begins and ends that has most of the words that were looked for."""
    words, best = set(search._terms(query)), (0, 0, len(text))
    for m in SENTENCE.finditer(text):
        same = len(words & set(search._terms(m[0])))
        if same > best[0]:
            best = same, m.start(), m.end()
    return best[1:]


def located(db, found, query=None):
    """Passages with their document's name and kind, and with their second if they were said or shown in a recording. For a search they
    begin with the sentence that fits best."""
    out, places = [], {}
    for p in found:
        key = (p["document"], p["page"])
        if key not in places:
            places[key] = db.execute("""SELECT d.name, d.kind, n.document IS NOT NULL AS note, s.places, r.document, r.spoken FROM documents d JOIN pages s ON s.document=d.id AND s.page=?
                LEFT JOIN notes n ON n.document=d.id LEFT JOIN recordings r ON r.document=d.id WHERE d.id=?""", (key[1], key[0])).fetchone()
        row = places[key]
        if row:
            a, b, more = p["start"], p["end"] if p["end"] > p["start"] else None, {}
            if query is not None:
                x, y = closest(p["text"], query)
                a, b, more = p["start"] + x, p["start"] + y, {"lead": p["text"][x:x + 300]}
            at, to = recordings.when(json.loads(row[3]), a, b) if row[4] else (None, None)
            out.append({**p, **more, "name": row[0], "what": sort(row[1], row[2]), "at": at, "to": to, "shown": bool(row[4] and p["page"] > row[5])})
    return out


def described(words, caption, looks):
    """The text of a picture: the words in it first, so that their places stay right, then what it shows."""
    return "\n\n".join(filter(None, (words, caption, recordings.shows(looks))))


def day(made):
    """The day that a file is from, as its owner's computer said it in milliseconds."""
    return time.strftime("%Y-%m-%d", time.localtime(made / 1000 if type(made) is int and 0 < made < 2**43 else None))


def whole(value):
    if type(value) is not int or not 0 < value < 2**53:
        raise ValueError("Unknown document")
    return value


# Reading files


def read(place, kind):
    """The text of each page, and how many pages had to be recognized from a picture. A file without pages is cut into parts."""
    if kind == ".pdf" or kind in PICTURES:
        found = program(READER, "text", place) if sys.platform == "darwin" else elsewhere(place, kind)
        pages = [(p["page"], p["text"].replace("\0", " "), json.dumps(p["places"]) if p.get("places") else None) for p in found]
        scanned = sum(places is not None for *_, places in pages)
    else:
        text = word(place) if kind == ".docx" else plain(place.read_bytes())
        pages, scanned = [(n, part, None) for n, part in enumerate(parts(text), 1)], 0
    if not any(text.strip() for _, text, _ in pages):
        raise ValueError("No text could be read in this file.")
    return fit(pages), scanned


def fit(pages):
    if len(pages) > PAGES or sum(len(text) for _, text, _ in pages) > LETTERS:
        raise ValueError("This file is too long. Split it first.")
    return pages


def program(tool, *words, limit=600, each=None):
    """What one of the Mac programs reads in a file. It gets no network and can't write, because the file could be built to attack it.
    `each` hears of every line as it comes."""
    if not tool.is_file():
        raise ValueError("This computer can read Word and text files, but the program for this kind of file is missing.")
    cage = CAGE if Path(CAGE[0]).is_file() else []
    lines = []

    def take(line):
        lines.append(json.loads(line))
        if each:
            each(lines[-1])

    code, _ = bounded([*cage, str(tool), *map(str, words)], limit, take)
    if cage and code == 71 and not lines:
        raise ValueError("The isolated reader could not run. Check whether macOS allows it to start.")
    if code or any("error" in line for line in lines):
        raise ValueError(next((line["error"] for line in lines if "error" in line), "This file can't be read. It may be damaged."))
    return lines


def bounded(command, limit=600, take=None):
    """What a reader prints, up to a length and for so many seconds at most. `take` gets each line as it comes."""
    child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={"PATH": os.defpath, "HOME": tempfile.gettempdir()})
    timer = threading.Timer(limit, child.kill)
    try:
        timer.start()
        said, size = b"", 0
        while piece := child.stdout.readline(LETTERS * 6 + 1) if take else child.stdout.read(LETTERS * 6 + 1):
            size += len(piece)
            if size > LETTERS * 6:  # A small file can unfold into a huge one.
                raise ValueError("This file is too long. Split it first.")
            if take:
                take(piece)
            else:
                said += piece
        child.wait()
    finally:
        timer.cancel()
        child.kill()
        child.stdout.close()
        child.wait()
    return child.returncode, said


def elsewhere(place, kind):
    """Linux has no reader of its own here, but most have pdftotext."""
    tool = shutil.which("pdftotext")
    if kind != ".pdf" or not tool:
        raise ValueError("Pictures can only be read on a Mac." if kind != ".pdf" else "Reading a PDF here needs pdftotext. Install poppler-utils.")
    code, said = bounded([tool, "-layout", "-enc", "UTF-8", "-l", str(PAGES + 1), str(place), "-"])
    if code:
        raise ValueError("This PDF can't be read. It may be damaged or have a password.")
    return [{"page": n, "text": text} for n, text in enumerate(said.decode("utf-8", "replace").split("\f")[:-1], 1)]


def plain(raw):
    for code in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(code).replace("\r\n", "\n").replace("\0", " ")
        except UnicodeDecodeError:
            continue
    raise ValueError("The text in this file can't be read.")


def unsafe(*_):
    raise ValueError("This Word file can't be read safely.")


def word(place):
    """The paragraphs and tables of a Word file, in their order."""
    space = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(place) as box, box.open("word/document.xml") as part:
            raw = part.read(LETTERS * 3 + 1)
        if len(raw) > LETTERS * 3:
            raise ValueError("This file is too long. Split it first.")
        # A Word file never declares entities, and a small file that does can grow without end. The parser itself looks for
        # them, since it also knows encodings in which a search through the bytes would miss them.
        check = expat.ParserCreate()
        check.StartDoctypeDeclHandler = check.EntityDeclHandler = unsafe
        check.Parse(raw, True)
        body = ElementTree.fromstring(raw).find(space + "body")
    except (zipfile.BadZipFile, zlib.error, EOFError, KeyError, ElementTree.ParseError, expat.ExpatError, RuntimeError):
        raise ValueError("This isn't a Word file, or it is damaged.") from None
    def said(node):
        return "".join({"t": n.text or "", "tab": "\t", "br": "\n", "p": "\n"}.get(n.tag[len(space):], "") for n in node.iter() if n.tag.startswith(space)).strip("\n")
    def inside(node, tag):  # A table in a cell belongs to that cell, so its rows aren't counted again. Word may wrap rows and cells.
        for child in node:
            if child.tag == space + tag:
                yield child
            elif child.tag in (space + "sdt", space + "sdtContent"):
                yield from inside(child, tag)
    out = []
    for block in body if body is not None else ():
        if block.tag == space + "tbl":
            out.append("\n".join("\t".join(said(cell).replace("\n", " ") for cell in inside(row, "tc")) for row in inside(block, "tr")))
        else:
            out.append(said(block))
    return "\n\n".join(text for text in out if text.strip())


def parts(text, size=3000):
    """Cut a text without pages at paragraph breaks, or at a line's end where a paragraph is very long."""
    out = [""]
    for block in re.split(r"(?<=\n)\n+", text):
        for piece in [block] if len(block) <= size * 2 else re.findall(r"(?s).{1,%d}(?:\n|$)|.{1,%d}" % (size, size), block):
            if out[-1] and len(out[-1]) + len(piece) > size:
                out.append("")
            out[-1] += ("\n" if out[-1] else "") + piece
    return [part for part in out if part.strip()]
