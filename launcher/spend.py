"""What cloud models cost, and a limit that the next answer can't pass.

A person sets a limit for a month: for everything, or for one app. Before an answer starts, its share is set aside, and the Rattle
kernel refuses that when it is more than what is left. The model's own program is told to stop at that share. What the answer really
cost then takes its place. An answer that never said what it cost keeps its whole share, so a crash can't make room.
"""

from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import time

from infra.core import Port
from .bounds import alone

UNIT = 1_000_000  # Everything is kept in millionths of a dollar.
LEAST = UNIT // 100  # With less than a cent left, no answer starts.
MOST = 1_000_000 * UNIT
EVERYTHING = ""
REPORTS = "http://127.0.0.1:4181/v1/logs"  # Where a session in a terminal says what it took. See meter.py.
TABLES = """
CREATE TABLE IF NOT EXISTS spent(id TEXT PRIMARY KEY, at INTEGER NOT NULL, app TEXT NOT NULL, model TEXT NOT NULL,
    held INTEGER NOT NULL CHECK(held>=0), cost INTEGER CHECK(cost>=0));
CREATE TABLE IF NOT EXISTS limits(app TEXT PRIMARY KEY, amount INTEGER NOT NULL CHECK(amount>=0));
"""


def month(now=None):
    """When this month began here, in milliseconds."""
    return int((now or datetime.now()).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)


def used(db, app, since):
    return db.execute("SELECT coalesce(sum(coalesce(cost, held)), 0) FROM spent WHERE at>=? AND (?='' OR app=?)", (since, app, app)).fetchone()[0]


class Spend:
    def __init__(self, home, policy, apps):
        self.file, self.policy, self.apps = home / "spend.sqlite", policy, apps if callable(apps) else lambda: apps
        if self.file.is_file():  # Whatever was still running when RattleOS stopped never said what it cost.
            with closing(self.open()) as db, db:
                db.execute("UPDATE spent SET cost=held WHERE cost IS NULL")

    def open(self):
        self.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file.touch(mode=0o600)
        db = sqlite3.connect(self.file, timeout=10, isolation_level=None)
        db.executescript(TABLES)
        return db

    def view(self):
        if not self.file.is_file():
            return {"rows": [{"app": EVERYTHING, "limit": None, "used": 0, "held": 0}], "since": month()}
        since = month()
        with closing(self.open()) as db:
            limits = dict(db.execute("SELECT app, amount FROM limits"))
            apps = {a for a, in db.execute("SELECT DISTINCT app FROM spent WHERE at>=?", (since,))} | set(limits) | {EVERYTHING}
            held = dict(db.execute("SELECT app, sum(held) FROM spent WHERE at>=? AND cost IS NULL GROUP BY app", (since,)))
            return {"since": since, "rows": [{"app": a, "limit": limits.get(a) and limits[a] / UNIT if a in limits else None, "used": used(db, a, since) / UNIT,
                                              "held": (sum(held.values()) if a == EVERYTHING else held.get(a, 0)) / UNIT} for a in sorted(apps)]}

    def limit(self, body):
        """Set a limit for a month in dollars, or take it away with null."""
        app, amount = body.get("app", EVERYTHING), body.get("limit")
        if app != EVERYTHING and app not in self.apps():
            raise ValueError("There is no such app.")
        if amount is not None and (type(amount) not in (int, float) or not 0 <= amount <= MOST // UNIT):
            raise ValueError("Enter an amount in dollars, or nothing for no limit.")
        with closing(self.open()) as db:
            if amount is None:
                db.execute("DELETE FROM limits WHERE app=?", (app,))
            else:
                db.execute("INSERT INTO limits VALUES(?,?) ON CONFLICT(app) DO UPDATE SET amount=excluded.amount", (app, round(amount * UNIT)))
        return self.view()

    def hold(self, app, model, most=None):
        """Set aside what the next answer may cost. `most` is that in dollars, if it is known. Returns its number, and its share in dollars if
        there is a limit. Raises when not enough is left."""
        ident, since = secrets.token_hex(16), month()
        with closing(self.open()) as db:
            db.execute("BEGIN IMMEDIATE")  # Two answers at once never get the same money.
            try:
                limits = [(a, n, n - used(db, a, since)) for a, n in db.execute("SELECT app, amount FROM limits WHERE app IN (?, ?) ORDER BY app DESC", (EVERYTHING, app))]
                share = 0 if most is None else round(most * UNIT)
                if limits:
                    name, amount, left = min(limits, key=lambda x: x[2])
                    share = min(max(left, 0), max(UNIT // 2, amount // 4)) if most is None else share
                    if not self.fits(max(left, 0), max(share, LEAST)):
                        whose = "all cloud models" if name == EVERYTHING else "this program" if name.startswith("program ") else name.capitalize()
                        why = "is used up" if most is None or left < LEAST else f"has ${left / UNIT:,.2f} left, and this can cost ${share / UNIT:,.2f}"
                        raise ValueError(f"The limit of ${amount / UNIT:,.2f} a month for {whose} {why}. Raise it in AI cost and speed, or pick a model on this computer.")
                db.execute("INSERT INTO spent VALUES(?,?,?,?,?,NULL)", (ident, int(time.time() * 1000), app, model, share))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return ident, share / UNIT if limits else None

    def note(self, app, model, cost):
        """Something that has cost money already, such as a call of a session in a terminal."""
        with closing(self.open()) as db:
            db.execute("INSERT INTO spent VALUES(?,?,?,?,0,?)", (secrets.token_hex(16), int(time.time() * 1000), app, model, round(cost * UNIT)))

    def fits(self, left, share):
        """The kernel's own rule for money: a share can only be set aside while what is left covers it."""
        with closing(Port(self.policy.binary, secrets.randbits(63) + 1, left)) as port:
            return port.call(65, 0, 1, share) == 1

    def settle(self, ident, cost):
        """What an answer really cost, in dollars, or None if it never said. This also holds if another RattleOS that started on the same
        folder meanwhile took it for one that had stopped."""
        with closing(self.open()) as db:
            db.execute("UPDATE spent SET cost=coalesce(?, cost, held) WHERE id=?", (None if cost is None else max(0, round(cost * UNIT)), ident))


def room(home, policy):
    """For a session that a person starts in a terminal: whether it may ask a model elsewhere at all, and the limit for everything leaves any room."""
    alone(home)
    spend = Spend(home, policy, ())
    row = next(r for r in spend.view()["rows"] if r["app"] == EVERYTHING)
    if row["limit"] is None:
        return
    if not spend.fits(max(0, round((row["limit"] - row["used"]) * UNIT)), LEAST):
        sys.exit(f"The limit of ${row['limit']:,.2f} a month for cloud models is used up, so nothing was started. Raise it in Tools, or make a setup with a model on this computer.")
    counted = os.environ.get("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT") == REPORTS
    print(f"Your spending limit still has room. {'Mellobell counts what this session costs while it is open. The limit is looked at when a session starts, so it does not stop one that runs.' if counted else 'Mellobell cannot see what this session costs, so the limit does not count it.'}", file=sys.stderr)


def estimate(row, price):
    """What an answer cost by its tokens, when it was stopped before it could say so. Everything read counts at the full price."""
    if row["input"] is None or not price:
        return None
    return (row["input"] * price[0] + (row["output"] or 0) * price[1]) / 1e6


if __name__ == "__main__":
    from .policy import Policy
    room(Path(sys.argv[1]), Policy(False))
