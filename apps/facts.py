"""What people told RattleOS to remember: "Hartwell wants paper invoices now". A person reads, corrects and deletes every one of them.

A fact is kept as it was said, with its day, the day until which it holds, and the one that it took the place of. Which facts belong to a
question, and which older one a new sentence replaces, is worked out in engine/src/facts.rs, without a model. An assistant can suggest
one. It is kept once a person agrees, and models on other computers don't get it before a person allows that for this fact.

The change log can't be altered, so it names a fact by its number and never by its words. That way a forgotten fact is gone from here.
"""

from datetime import date, timedelta
from pathlib import Path
import json
import re
import subprocess

from .records import Refused, day, field, numbered, rows, text

SCHEMA = """
CREATE TABLE facts(id INTEGER PRIMARY KEY, text TEXT NOT NULL, day TEXT NOT NULL, until TEXT, stays INTEGER NOT NULL CHECK(stays IN (0,1)),
    took INTEGER REFERENCES facts, ended TEXT);
CREATE INDEX facts_took ON facts(took);
"""
VEIL = """
CREATE TEMP VIEW facts AS SELECT id, text, day, until, stays, NULL took, ended FROM main.facts WHERE stays=0 AND ended IS NULL AND NOT names_kept(text);
"""
MOST, LONG = 2000, 500
ALIKE = Path(__file__).resolve().parents[1] / ".build/alike"  # A Mac has a table of what words mean. Elsewhere, only the engine's own list helps.


def engine(**given):
    from .figures import ENGINE
    done = subprocess.run([str(ENGINE), "facts"], input=json.dumps(given), capture_output=True, text=True, timeout=20)
    said = json.loads(done.stdout or '{"error": "The engine gave no answer."}')
    if "error" in said:
        raise Refused(said["error"])
    return said


def alike(question, texts):
    """Words of the question and of the facts that mean nearly the same: fuel and diesel. Without the table, or if it fails, there are none."""
    if not ALIKE.is_file():
        return []
    words = lambda said: sorted(set(re.findall(r"[a-z]{3,}", said.lower())))  # noqa: E731
    try:
        done = subprocess.run([str(ALIKE)], input=json.dumps({"ask": words(question)[:200], "have": words(" ".join(texts))}), capture_output=True, text=True, timeout=5)
        return json.loads(done.stdout or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def called(db):
    """Who is a customer and who a supplier, since "the valve company" can be Ashgrove Valve."""
    return [[kind, name] for kind in ("customer", "supplier") for name, in db.execute(f"SELECT name FROM {kind}s")]


def read(said, today=None):
    """What a sentence wants from the memory: keep, forget, maybe or nothing. With its own words, and the last day on which it holds."""
    return engine(do="read", text=said, today=today or date.today().isoformat())


def holding(db):
    """The facts that nothing has replaced, the ones whose time has passed too."""
    return rows(db, "SELECT id, text, day, until, stays FROM facts WHERE ended IS NULL ORDER BY id")


def near(db, question, many=None, today=None):
    """The facts that a question is about, the closest first. `past` says that its time is over."""
    all_ = holding(db)
    if not all_:
        return []
    said = engine(do="near", question=question, today=today or date.today().isoformat(), facts=all_, names=called(db), alike=alike(question, [f["text"] for f in all_]), **({"many": many} if many else {}))
    by = {f["id"]: f for f in all_}
    return [{**by[f["id"]], "share": f["share"], "past": f["past"]} for f in said["facts"]]


def clash(db, said, today=None):
    """Older facts on the same matter, and the one that the new sentence replaces, as far as words tell."""
    today = today or date.today().isoformat()
    now = [f for f in holding(db) if not f["until"] or f["until"] >= today]
    if not now:
        return [], None
    found = engine(do="clash", text=said, facts=now)
    by = {f["id"]: f for f in now}
    return [by[f["id"]] for f in found["facts"]], by.get(found["likely"])


# Reading


def facts(db, search="", past=False):
    """All that holds now, the newest first. With `past` also what was replaced or has run out."""
    today, out = date.today().isoformat(), []
    for f in rows(db, "SELECT * FROM facts ORDER BY id DESC"):
        state = "replaced" if f["ended"] else "over" if f["until"] and f["until"] < today else "now"
        if (state == "now" or past) and (not search or str(search).lower() in f["text"].lower()):
            out.append({"id": f["id"], "text": f["text"], "day": f["day"], "until": f["until"], "state": state, "ended": f["ended"], "took": f["took"], "stays": bool(f["stays"])})
    return out


# Changing


def prepared(db, text_, until, replaces=None):
    said = text(text_, "What to remember", LONG)
    last = None if until in (None, "") else day(until)
    if last and last < date.today().isoformat():
        raise Refused("That day has passed. Leave it out if it still holds.")
    old = None
    if replaces is not None:
        old = numbered(db, "facts", replaces, "Fact")
        if old["ended"]:
            raise Refused("That one was already replaced.")
    if any(f["text"].casefold() == said.casefold() and f["until"] == last for f in holding(db)):
        raise Refused("Mellobell remembers that already.")
    return said, last, old


def remember(db, text, until=None, replaces=None):
    said, last, old = prepared(db, text, until, replaces)
    if db.execute("SELECT count(*) FROM facts").fetchone()[0] >= MOST:
        raise Refused(f"Mellobell keeps up to {MOST:,} facts. Forget some that no longer matter.")
    today = date.today().isoformat()
    if old:
        db.execute("UPDATE facts SET ended=? WHERE id=?", (today, old["id"]))
    ident = db.execute("INSERT INTO facts(text, day, until, stays, took) VALUES(?,?,?,?,?)", (said, today, last, 1, old and old["id"])).lastrowid
    return {"done": "Remembered, in place of an older one." if old else "Remembered.", "id": ident}


def correct_fact(db, fact, text=None, until=None):
    old = numbered(db, "facts", fact, "Fact")
    if text is None and until is None:
        raise Refused("Say what it should be.")
    said, last, _ = prepared(db, old["text"] if text is None else text, old["until"] if until is None else until)
    # New words were never shown to anyone who said that models elsewhere may read them.
    db.execute("UPDATE facts SET text=?, until=?, stays=max(stays, ?) WHERE id=?", (said, last, int(said != old["text"]), old["id"]))
    return {"done": "Corrected what is remembered.", "id": old["id"]}


def line(db, ident):
    """A fact with all that it took the place of, and what took its place: they speak of one matter."""
    out, todo = [], [ident]
    while todo:
        out += todo
        marks = ",".join("?" * len(todo))
        todo = [i for i, in db.execute(f"SELECT id FROM facts WHERE took IN ({marks}) UNION SELECT took FROM facts WHERE id IN ({marks}) AND took IS NOT NULL", (*todo, *todo)) if i not in out]
    return out


def forget(db, fact):
    """Gone for good, with what it had replaced. The log keeps that there was one, and none of its words."""
    all_ = line(db, numbered(db, "facts", fact, "Fact")["id"])
    db.execute("PRAGMA secure_delete=ON")  # The words are overwritten in the file, and not only no longer listed.
    for change, touched in db.execute("SELECT change, touched FROM ways_back WHERE touched LIKE '%\"facts\"%'").fetchall():
        if any(t[0] == "facts" and (t[1] or t[2])["id"] in all_ for t in json.loads(touched)):
            db.execute("DELETE FROM ways_back WHERE change=?", (change,))
    db.execute(f"UPDATE facts SET took=NULL WHERE id IN ({','.join('?' * len(all_))})", all_)
    db.execute(f"DELETE FROM facts WHERE id IN ({','.join('?' * len(all_))})", all_)
    return {"done": "Forgotten." if len(all_) == 1 else f"Forgotten, with {len(all_) - 1} that it had replaced.", "id": fact, "all": all_}


def share_fact(db, fact, stays):
    if type(stays) is not bool:
        raise Refused("It stays on this computer, or it doesn't.")
    row = numbered(db, "facts", fact, "Fact")
    db.execute("UPDATE facts SET stays=? WHERE id=?", (int(stays), row["id"]))
    return {"done": "That fact stays on this computer." if stays else "Models elsewhere may read that fact, once you agree to one.", "id": row["id"]}


def logged(name, arguments, result):
    """What the log keeps of a change here: the number of the fact, and none of its words."""
    return {"fact": result["id"], **{k: v for k, v in arguments.items() if k in ("until", "replaces", "stays")}}


FACT = field("integer", "The fact's number")
OPERATIONS = {
    "facts": (facts, False, "Read what is remembered", "What people here asked Mellobell to remember: how customers want things, who does what, agreements, places and house rules.",
              {"search": field("string", "A word in it"), "past": field("boolean", "Also what was replaced or has run out")}, []),
    "remember": (remember, True, "Remember this", "Keep one fact in a short sentence, as the person said it. For something that will still matter in weeks, not for a task.",
                 {"text": field("string", "One sentence that makes sense by itself"), "until": field("string", "The last day on which it holds, such as 2027-01-31. Leave out if it has no end"), "replaces": field("integer", "The number of the older fact that is no longer true")}, ["text"]),
    "correct_fact": (correct_fact, True, "Correct what is remembered", "Change the words of a fact, or until when it holds.",
                     {"fact": FACT, "text": field("string", "The whole sentence as it should be"), "until": field("string", "The last day on which it holds")}, ["fact"]),
    "forget": (forget, True, "Forget this", "Delete a fact for good.", {"fact": FACT}, ["fact"]),
}
PERSONAL = {
    "share_fact": (share_fact, True, "Change who may read this fact", "Keep a fact away from models on other computers, or let them read it.", {"fact": FACT, "stays": field("boolean", "Whether it stays here")}, ["fact", "stays"]),
}
LINES = {"remember": {"text": "Remember", "until": "Until", "replaces": "In place of"}, "correct_fact": {"fact": "Now", "text": "Then", "until": "Until"}, "forget": {"fact": "Forget"}}
ONLY = "Only this computer. You can let models elsewhere read it again in Memory"
FINAL = "It can’t be brought back. Backups that were made before still have it."


def details(db, name, arguments, show):
    if name == "remember":
        said, last, old = prepared(db, **{"text_": arguments["text"], "until": arguments.get("until"), "replaces": arguments.get("replaces")})
        show("Remember", said)
        if last:
            show("Until", last)
        if old:
            show("In place of", old["text"])
            if not old["stays"]:
                show("Who may read it", ONLY)
        return {**arguments, "text": said, **({"until": last} if last else {})}
    row = numbered(db, "facts", arguments["fact"], "Fact")
    if name == "correct_fact":
        said, last, _ = prepared(db, row["text"] if arguments.get("text") is None else arguments["text"], row["until"] if arguments.get("until") is None else arguments["until"])
        show("Now", row["text"])
        show("Then", said)
        if last:
            show("Until", last)
        if not row["stays"] and said != row["text"]:
            show("Who may read it", ONLY)
    elif name == "forget":
        show("Forget", row["text"])
        for older in line(db, row["id"])[1:]:
            show("And with it", db.execute("SELECT text FROM facts WHERE id=?", (older,)).fetchone()[0])
    else:
        show("Fact", row["text"])
        show("Who may read it", "Only this computer" if arguments["stays"] else "Any model you agree to")
    return {**arguments, "fact": row["id"]}


def invent(db, today):
    """What the people of the made-up company told it over the past months: some of it was replaced since, and one has run out."""
    said = {}
    for key, ago, words, long, took in (
        ("gate", 171, "Vanguard Radar takes deliveries at gate 2, never at the main entrance", None, None),
        ("crate", 158, "Halcyon Orbital wants the packing list on the outside of the crate", None, None),
        ("night", 133, "The clean room is closed for cleaning on the first Monday of every month", None, None),
        ("terms", 120, "Kestrel Drones pays within 45 days, Dana agreed to it", None, None),
        ("glass", 96, "Lindquist Glass answers mail only, nobody there picks up the phone", None, None),
        ("inside", 74, "Halcyon Orbital wants the packing list inside the crate now, on top", None, "crate"),
        ("drill", 61, "The large torque wrench is at the calibration lab, borrow the one of the test team", 20, None),
        ("bearing", 40, "Ostervik Bearings gives 4 percent off on orders above 2,000 pieces", None, None),
        ("dock", 19, "Vanguard Radar moved, deliveries go to dock 7 from now on", None, "gate"),
        ("audit", 9, "The yearly audit is on the third Thursday of next month, Priya leads it", 45, None),
    ):
        day_ = today - timedelta(days=ago)
        if took:
            db.execute("UPDATE facts SET ended=? WHERE id=?", (day_.isoformat(), said[took]))
        said[key] = db.execute("INSERT INTO facts(text, day, until, stays, took) VALUES(?,?,?,1,?)", (words, day_.isoformat(), long and (day_ + timedelta(days=long)).isoformat(), took and said[took])).lastrowid
