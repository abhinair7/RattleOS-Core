"""Work that nobody should wait for: put it in line, and a worker does it. The line is a small database file, so nothing is lost when a program stops.

A job can come twice, if a program stops between doing it and saying so. So give it a `key`, and make the second time harmless. With several computers,
take Pub/Sub or another queue instead (pipelines/google_cloud.py). What a job does stays the same."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable, Mapping, NamedTuple, Optional


class Job(NamedTuple):
    id: int
    kind: str
    given: Any
    tries: int


class Line:
    def __init__(self, file: Path, lasts: float = 300, tries: int = 5, wait: float = 10) -> None:
        self.file, self.lasts, self.tries, self.wait = file, lasts, tries, wait
        with closing(self.open()) as db:
            db.executescript("""PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS line(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, given TEXT NOT NULL, key TEXT UNIQUE, due REAL NOT NULL, tries INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'waiting', why TEXT);
                CREATE INDEX IF NOT EXISTS next ON line(state, due);""")

    def open(self) -> sqlite3.Connection:
        return sqlite3.connect(self.file, timeout=30, isolation_level=None)

    def put(self, kind: str, given: Any, key: Optional[str] = None) -> bool:
        """False if this key is in line already, or was done."""
        with closing(self.open()) as db:
            return db.execute("INSERT OR IGNORE INTO line(kind, given, key, due) VALUES(?, ?, ?, ?)", (kind, json.dumps(given), key, time.time())).rowcount == 1

    def take(self) -> Optional[Job]:
        """The next one, for this worker alone. If the worker stops, the job comes back after `lasts` seconds."""
        now = time.time()
        with closing(self.open()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id, kind, given, tries FROM line WHERE state = 'waiting' AND due <= ? ORDER BY due LIMIT 1", (now,)).fetchone()
            if row:
                db.execute("UPDATE line SET due = ?, tries = tries + 1 WHERE id = ?", (now + self.lasts, row[0]))
            db.execute("COMMIT")
        return Job(row[0], row[1], json.loads(row[2]), row[3] + 1) if row else None

    def close(self, job: Job, why: Optional[str] = None) -> None:
        """Done, or once more after a pause that doubles. After the last try it goes aside, with the reason."""
        with closing(self.open()) as db:
            if why is None:
                db.execute("UPDATE line SET state = 'done', why = NULL WHERE id = ?", (job.id,))
            elif job.tries >= self.tries:
                db.execute("UPDATE line SET state = 'aside', why = ? WHERE id = ?", (why, job.id))
            else:
                db.execute("UPDATE line SET due = ?, why = ? WHERE id = ?", (time.time() + self.wait * 2 ** (job.tries - 1), why, job.id))

    def work(self, how: Mapping[str, Callable[[Any], None]]) -> bool:
        """Does one job, if there is one. A worker is a loop around this, with a short sleep when nothing waits."""
        job = self.take()
        if job is None:
            return False
        try:
            if job.tries > self.tries:
                raise RuntimeError("Its worker stopped each time.")
            how[job.kind](job.given)
        except Exception as error:  # Whatever went wrong belongs to this job, and the next one still gets its turn.
            self.close(job, f"{type(error).__name__}: {error}"[:500])
        else:
            self.close(job)
        return True

    def view(self) -> Mapping[str, float]:
        """What to watch: how many wait, how many were put aside, and how long the oldest has been due."""
        with closing(self.open()) as db:
            count = dict(db.execute("SELECT state, count(*) FROM line GROUP BY state"))
            oldest = db.execute("SELECT min(due) FROM line WHERE state = 'waiting'").fetchone()[0]
        return {"waiting": count.get("waiting", 0), "aside": count.get("aside", 0), "oldest": max(0.0, time.time() - oldest) if oldest else 0.0}
