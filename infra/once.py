"""What is known about calls that change something.

A call that was sent and got no answer may have happened or not, and sending it again could do it twice. So nothing of its kind is
sent until someone knows: the company's records, which write each call's number down with the change, or a person who looked.
kernel/proofs/Once.antt proves the rule for every order of tries, answers and restarts. This code follows it, and is tested.
"""

from contextlib import closing
import json
import os
import time

ASK = "rattleos/happened"  # Only the gate asks this, and only the company's own records answer it.
CALL = "rattleos/call"
UNKNOWN = "rattleos/unknown"
LONGEST = 150_000  # Milliseconds. A gate gives up on an answer before that.
SCHEMA = """
CREATE TABLE IF NOT EXISTS unsure(uid TEXT PRIMARY KEY, call TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS open_calls ON intents(phase) WHERE phase IN (2,6);
"""


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, TypeError, OverflowError):
        pass
    return True


def lost(started, phase, facts):
    """It was sent, it changes something, and no answer will come any more."""
    held = json.loads(facts or "{}")
    if not held.get("changes"):
        return False
    return phase == 6 or time.time() * 1000 - started > LONGEST or not alive(held.get("gate"))


def waiting(db, server=None, tool=None):
    """The calls that nobody knows about, oldest first. What was sent is kept until someone does, since a person has to know what to look for."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='unsure'").fetchone():
        return []
    rows = db.execute("""SELECT c.uid, c.started, c.server, c.tool, c.app, c.run, i.phase, c.facts, u.call FROM intents i JOIN gateway_calls c ON c.uid=i.id
        LEFT JOIN unsure u ON u.uid=c.uid WHERE i.phase IN (2,6) AND c.admitted=1 AND (?1 IS NULL OR c.server=?1) AND (?2 IS NULL OR c.tool=?2) ORDER BY c.started""", (server, tool)).fetchall()
    return [{"id": uid, "started": started, "server": where, "tool": what, "app": app, "run": run, "phase": phase, "call": call and json.loads(call)}
            for uid, started, where, what, app, run, phase, facts, call in rows if lost(started, phase, facts)]


def keep(journal, uid, call):
    with journal.txn() as db:
        db.execute("INSERT OR REPLACE INTO unsure VALUES(?,?)", (uid, json.dumps(call)))


def settle(journal, uid, happened):
    """Someone knows now. What was sent isn't kept any longer."""
    one = next((w for w in waiting(journal.db) if w["id"] == uid), None)
    if one is None:
        raise ValueError("That has already been settled.")
    journal.db.execute("PRAGMA secure_delete=ON")
    if one["phase"] == 2:
        journal.transition(uid, 2, 6)
    journal.transition(uid, 6, 3 if happened else 4)
    with closing(journal.db.cursor()) as db:
        db.execute("DELETE FROM unsure WHERE uid=?", (uid,))
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
