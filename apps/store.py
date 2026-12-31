"""The file that holds a company's records: how it is opened, upgraded, logged, backed up and restored.

A change is on the disk, and in the log, before anyone is told that it happened. The log is a chain: each entry's hash covers
the one before it, so an entry that is edited, removed or moved shows. A backup counts only after its copy was opened and checked,
and it is compared with the last clean one (apps/clean.py).
"""

from contextlib import closing
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile

from . import clean

LOG = """
CREATE TABLE changes(id INTEGER PRIMARY KEY, at TEXT NOT NULL, who TEXT NOT NULL CHECK(who IN ('person','assistant')),
    operation TEXT NOT NULL, arguments TEXT NOT NULL, result TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TRIGGER changes_stay BEFORE UPDATE ON changes BEGIN SELECT RAISE(ABORT, 'The change log can only grow.'); END;
CREATE TRIGGER changes_last BEFORE DELETE ON changes BEGIN SELECT RAISE(ABORT, 'The change log can only grow.'); END;
"""
NAME = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}\.sqlite")
RECENT, DAYS = 12, 30  # The newest copies that are kept, and for how many days one a day is.


class Damaged(ValueError):
    """The file can't be trusted. The text says what is wrong."""


def open_file(path, migrations):
    """Open the records, first bringing an older file up to date. Each step happens entirely or not at all."""
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        # EXTRA also flushes the folder, and fullfsync makes a Mac's drive empty its own cache. A commit then survives a power cut.
        for setting in ("foreign_keys=ON", "synchronous=EXTRA", "fullfsync=ON", "trusted_schema=OFF"):
            db.execute(f"PRAGMA {setting}")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(migrations):
            raise Damaged("A newer Mello made these records. Update Mello to open them.")
        if version < len(migrations):
            if db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
                backup(path)
            db.execute("BEGIN IMMEDIATE")
            try:
                for number in range(db.execute("PRAGMA user_version").fetchone()[0], len(migrations)):  # Someone else may have been first.
                    for statement in statements(migrations[number]):
                        db.execute(statement)
                    db.execute(f"PRAGMA user_version={number + 1}")
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        return db
    except BaseException:
        db.close()
        raise


def reading(path, timeout=10):
    """Open a file to read it. Not with SQLite's own read-only mode: on a Mac, another part of the same program that writes to the file
    then fails now and then with "disk I/O error" (tests/test_store.py shows it)."""
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=rw", uri=True, timeout=timeout)
    db.execute("PRAGMA query_only=ON")
    return db


def statements(script):
    """One statement at a time, since executescript would commit halfway."""
    part = ""
    for line in script.splitlines(True):
        part += line
        if sqlite3.complete_statement(part):
            yield part
            part = ""


# The change log


def link(before, at, who, operation, arguments, result):
    return hashlib.sha256(json.dumps([before, at, who, operation, arguments, result]).encode()).hexdigest()


def note(db, who, operation, arguments, result):
    """Add an entry, inside the transaction that makes the change."""
    last = db.execute("SELECT hash FROM changes ORDER BY id DESC LIMIT 1").fetchone()
    entry = (datetime.now().astimezone().isoformat(timespec="milliseconds"), who, operation, json.dumps(arguments, sort_keys=True), result)
    return db.execute("INSERT INTO changes(at, who, operation, arguments, result, hash) VALUES(?,?,?,?,?,?)", (*entry, link(last[0] if last else "", *entry))).lastrowid


def verify(path):
    """Check the whole file: SQLite's own check, links between records, and the log's chain. Returns the counts, or raises Damaged."""
    try:
        with closing(reading(path)) as db:
            said = db.execute("PRAGMA integrity_check(1)").fetchone()[0]
            if said != "ok":
                raise Damaged(f"Damaged: {said}")
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise Damaged("Damaged: a record points to one that is gone.")
            tables = [t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND substr(name, 1, 7) <> 'sqlite_' ORDER BY name")]
            if "changes" in tables:
                before = ""
                for number, (ident, *entry, held) in enumerate(db.execute("SELECT id, at, who, operation, arguments, result, hash FROM changes ORDER BY id"), 1):
                    if ident != number or link(before, *entry) != held:
                        raise Damaged(f"The change log was altered at entry {number}.")
                    before = held
            return {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}
    except sqlite3.DatabaseError as error:
        raise Damaged(f"Damaged: {error}") from None


# Backups


def flush(path):
    handle = os.open(path, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def folder(path):
    path = Path(path)  # What people told Mello lies beside the records, and has copies of its own.
    return path.parent / ("backups-heads" if path.name == "heads.sqlite" else "backups")


def backup(path, source=None):
    """Copy the records while they are in use, check the copy, and only then give it its name. `source` is a file with the same records, for those
    that live on a server."""
    place = folder(path)
    place.mkdir(mode=0o700, parents=True, exist_ok=True)
    final = place / f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}.sqlite"
    draft = final.with_suffix(".part")
    try:
        os.close(os.open(draft, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with closing(reading(source or path)) as live, closing(sqlite3.connect(draft)) as copy:
            live.backup(copy)
        verify(draft)
        findings = clean.judge(place, draft)
        flush(draft)
        os.replace(draft, final)
        clean.mark(place, final.name, findings)
        flush(place)
    finally:
        draft.unlink(missing_ok=True)
    thin(place)
    return final


def thin(place):
    """Keep the newest copies, the last one of each day for a month, and the last clean one for as long as it takes."""
    last = clean.held(place).get("last")
    held, days, cut = sorted((p for p in place.iterdir() if NAME.fullmatch(p.name)), reverse=True), set(), f"{datetime.now() - timedelta(days=DAYS):%Y%m%d}"
    for number, file in enumerate(held):
        day = file.name[:8]
        if number >= RECENT and (day in days or day < cut) and file.name != last:
            file.unlink()
        days.add(day)


def backups(path):
    place = folder(path)
    if not place.is_dir():
        return []
    now = clean.held(place)
    return [{"name": p.name, "at": datetime.strptime(p.name[:15], "%Y%m%d-%H%M%S").isoformat(), "size": p.stat().st_size, "odd": now.get("odd", {}).get(p.name), "clean": p.name == now.get("last")}
            for p in sorted(place.iterdir(), reverse=True) if NAME.fullmatch(p.name)]


def odd(path):
    """What stands out in the records as they are now, against the last clean copy."""
    try:
        return clean.judge(folder(path), path) if Path(path).is_file() else []
    except sqlite3.Error:
        return []  # A file that can't be read is damaged, and that is told elsewhere.


def seen(findings):
    """The findings, and the name that a person's yes to exactly these has to carry."""
    return {"odd": findings, "seen": clean.sign(findings)}


def due(path):
    """Make a copy if the records changed since the newest one."""
    held = backups(path)
    if Path(path).is_file() and (not held or Path(path).stat().st_mtime > (folder(path) / held[0]["name"]).stat().st_mtime):
        return backup(path)


def restore(path, name, ready=None):
    """Put a copy back. What was there before is kept: as a backup, or set aside if it is too damaged for that. `ready` may change a draft
    of the copy first. If it fails, nothing has happened."""
    if not isinstance(name, str) or not NAME.fullmatch(name) or not (folder(path) / name).is_file():
        raise ValueError("There is no such backup.")
    chosen, path = folder(path) / name, Path(path)
    verify(chosen)
    if ready:
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=".draft-") as aside:
            draft = Path(aside) / path.name
            with closing(sqlite3.connect(draft)) as new, closing(reading(chosen)) as source:
                source.backup(new)
            ready(draft)
            verify(draft)
            return put_back(path, name, draft)
    return put_back(path, name, chosen)


def put_back(path, name, chosen):
    # Copied first, since making room for the backup of today's records may remove the one that was chosen.
    with closing(sqlite3.connect(":memory:")) as held:
        with closing(reading(chosen)) as source:
            source.backup(held)
        kept = None
        if path.is_file():
            try:
                kept = backup(path).name
            except (Damaged, sqlite3.Error):
                aside = path.with_name(f"{path.stem}.damaged-{datetime.now():%Y%m%d-%H%M%S}{path.suffix}")
                os.replace(path, aside)
                kept = aside.name
        with closing(sqlite3.connect(path, timeout=10)) as live:
            live.execute("PRAGMA synchronous=EXTRA")
            live.execute("PRAGMA fullfsync=ON")
            held.backup(live)  # One transaction, so others see the old records or the new ones.
    os.chmod(path, 0o600)
    verify(path)
    clean.start(folder(path), name if chosen == folder(path) / name and chosen.is_file() else backup(path).name)
    return {"kept": kept}
