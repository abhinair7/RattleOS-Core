"""A company's private documents: added by a person, read on this computer, and shown to an assistant only as far as the rules let it.

Each document has two rules, which apps' assistants may read it and whether it stays on this computer. The kernel's
`release_data` decides the second for every question, so a model somewhere else never gets a document that stays here.
What may be read is fixed before the model starts. The tool server that it reaches knows of no other document.
"""

from contextlib import closing
import hashlib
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

from apps import intake, outline, search
from infra.cell import database, ours
from .connections import APPS
from .policy import PROJECT
import launch

READER = launch.PREBUILT / launch.PLATFORM / "read"
MOST, LARGEST, PAGES, LETTERS = 500, 100_000_000, 2000, 20_000_000
PICTURES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".heic"}
WORDS = {".txt", ".md", ".csv"}
KINDS = {".pdf", ".docx", *PICTURES, *WORDS}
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
        self.lock, self.reading = threading.Lock(), {}

    def open(self):
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file.touch(mode=0o600)
        db = connect(self.file)
        db.row_factory = sqlite3.Row
        db.executescript(TABLES + search.SCHEMA)
        return db

    # What a person does

    def view(self):
        if not self.file.is_file():
            return {"rows": [], "reading": list(self.reading.values()), "kinds": sorted(KINDS)}
        with closing(self.open()) as db:
            rows = db.execute("SELECT d.*, (SELECT newer FROM versions WHERE old=d.id) AS replaced, count(p.page) AS pages FROM documents d LEFT JOIN pages p ON p.document=d.id GROUP BY d.id ORDER BY replaced IS NOT NULL, d.name COLLATE NOCASE")
            return {"rows": [{**dict(r), "sha": r["sha"][:12], "apps": json.loads(r["apps"])} for r in rows], "reading": list(self.reading.values()), "kinds": sorted(KINDS)}

    def add(self, name, stream, size, replaces=None):
        """Read a file that a person chose. It counts only once all of it was read and can be searched."""
        name = re.sub(r"[\x00-\x1f\x7f/\\]", " ", str(name)).strip()[:200]
        kind = Path(name).suffix.lower()
        if kind not in KINDS:
            raise ValueError(f"{name or 'This file'} can't be read. Use a PDF, a Word file (docx), a picture or a text file.")
        if not 0 < size <= LARGEST:
            raise ValueError("A file can have at most 100 MB, and can't be empty.")
        self.kept.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle, place = tempfile.mkstemp(prefix="new-", dir=self.kept)
        place, sha, token = Path(place), hashlib.sha256(), object()
        self.reading[token] = name
        try:
            with os.fdopen(handle, "wb") as out:
                while size:
                    part = stream.read(min(size, 1 << 20))
                    if not part:
                        raise ValueError("The file didn't arrive completely. Add it again.")
                    out.write(part)
                    sha.update(part)
                    size -= len(part)
                out.flush()
                os.fsync(out.fileno())
                length = out.tell()
            with closing(self.open()) as db:
                if same := db.execute("SELECT name FROM documents WHERE sha=?", (sha.hexdigest(),)).fetchone():
                    raise ValueError(f"This file is already here, as {same[0]}.")
            pages, scanned = read(place, kind)
            with self.lock, closing(self.open()) as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    if db.execute("SELECT count(*) FROM documents").fetchone()[0] >= MOST:
                        raise ValueError(f"RattleOS keeps at most {MOST} documents. Remove one first.")
                    ident = db.execute("INSERT INTO documents(name,kind,sha,added,bytes,scanned,apps) VALUES(?,?,?,?,?,?,?)",
                                       (name, kind, sha.hexdigest(), int(time.time() * 1000), length, scanned, '["assistant"]')).lastrowid
                    if replaces is not None:
                        old = db.execute("SELECT apps,stays,name FROM documents WHERE id=? AND id NOT IN (SELECT old FROM versions)",
                                         (whole(replaces),)).fetchone()
                        if not old or ident == replaces:
                            raise ValueError("The previous version is no longer current.")
                        db.execute("UPDATE documents SET apps=?, stays=? WHERE id=?", (old["apps"], old["stays"], ident))
                        db.execute("UPDATE documents SET apps='[]', stays=1 WHERE id=?", (replaces,))
                        db.execute("INSERT INTO versions VALUES(?,?)", (replaces, ident))
                        search.forget(db, replaces)
                    db.executemany("INSERT INTO pages VALUES(?,?,?,?)", [(ident, n, text, places) for n, text, places in pages])
                    db.executemany("INSERT INTO intake VALUES(?,?,?)",
                                   ((ident, n, json.dumps(intake.extract(text, bool(places)))) for n, text, places in pages))
                    search.index(db, ident)
                    os.replace(place, self.original(ident, kind))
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
        return {**self.view(), "added": ident}

    def original(self, ident, kind):
        return self.kept / f"{ident}{kind}"

    def govern(self, body):
        """Who may read a document, and whether it stays here. An answer that is being written has the old rules, so it ends."""
        apps, stays = body.get("apps"), body.get("stays")
        if not isinstance(apps, list) or not set(map(str, apps)) <= set(APPS) or type(stays) is not bool:
            raise ValueError("Say which apps may read it, and whether it stays on this computer.")
        with self.lock, closing(self.open()) as db:
            if not db.execute("UPDATE documents SET apps=?, stays=? WHERE id=? AND id NOT IN (SELECT old FROM versions)", (json.dumps(sorted(set(apps))), stays, whole(body.get("id")))).rowcount:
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
                search.forget(db, ident)
                db.execute("DELETE FROM versions WHERE old=?", (ident,))
                db.execute("DELETE FROM intake WHERE document=?", (ident,))
                db.execute("DELETE FROM pages WHERE document=?", (ident,))
                db.execute("DELETE FROM documents WHERE id=?", (ident,))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
            self.original(ident, row["kind"]).unlink(missing_ok=True)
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
        with closing(self.open()) as db:
            names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM documents")}
            return [{**p, "name": names[p["document"]]} for p in search.search(db, text, sorted(names), 12)]

    def answer(self, body):
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 1000:
            raise ValueError("Ask a question of at most 1,000 characters.")
        with closing(self.open()) as db:
            db.execute("BEGIN")
            names = dict(db.execute("SELECT id,name FROM documents WHERE id NOT IN (SELECT old FROM versions)"))
            return {**search.answer(db, text, names), "near": search.near(db, text, names)}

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
        if not row:
            raise ValueError("That page isn't there.")
        out = {**{k: found[k] for k in ("document", "page", "start", "end")}, "name": row["name"], "pages": row["pages"], "text": row["text"]}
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
            names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM documents")}
            found = [search.passage(db, ident, visible) for ident in dict.fromkeys(given)]
        return [{**p, "name": names[p["document"]]} for p in found if p]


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
    if len(pages) > PAGES or sum(len(text) for _, text, _ in pages) > LETTERS:
        raise ValueError("This file is too long. Split it first.")
    return pages, scanned


def program(tool, *words):
    """What one of the Mac programs reads in a file. It gets no network and can't write, because the file could be built to attack it."""
    if not tool.is_file():
        raise ValueError("This computer can read Word and text files, but the program for this kind of file is missing.")
    cage = CAGE if Path(CAGE[0]).is_file() else []
    code, said = bounded([*cage, str(tool), *map(str, words)])
    lines = [json.loads(line) for line in said.splitlines()]
    if code or any("error" in line for line in lines):
        raise ValueError(next((line["error"] for line in lines if "error" in line), "This file can't be read. It may be damaged."))
    return lines


def bounded(command):
    """What a reader prints, up to a limit and for ten minutes at most."""
    child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={"PATH": os.defpath, "HOME": tempfile.gettempdir()})
    timer = threading.Timer(600, child.kill)
    try:
        timer.start()
        said = child.stdout.read(LETTERS * 6 + 1)  # A small file can unfold into a huge one.
        if len(said) > LETTERS * 6:
            raise ValueError("This file is too long. Split it first.")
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
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, expat.ExpatError, RuntimeError):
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
