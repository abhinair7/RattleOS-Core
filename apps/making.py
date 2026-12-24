"""How things are made: the hours in which the company works, the steps of each product, every run of a step on a machine with what
came out of it, faults, and what is measured.

These are only the records. Which job runs next is worked out in `engine/src/schedule.rs`, where the time goes in `shop.rs`, and
whether a measured size has moved in `quality.rs`. `launcher/making.py` brings them together. Nobody's name is kept with a run or a
fault: this is about machines and steps, not about who stood there.
"""

from datetime import date, datetime, time, timedelta
import json
import random
import re

from . import supply
from .records import Refused, cents, day, field, find, moment, numbered, rows, text, whole

# `each` is in seconds, `setup` in minutes. `alike`: any machine of the same kind can do it. A step that is taken away stays for its runs.
# Of a run, `good` were right the first time, `rework` only after more work, and `scrap` never.
SCHEMA = """
CREATE TABLE shifts(id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, days TEXT NOT NULL, began TEXT NOT NULL, ended TEXT NOT NULL);
CREATE TABLE closed(id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, first TEXT NOT NULL, last TEXT NOT NULL CHECK(last>=first));
ALTER TABLE machines ADD COLUMN rate INTEGER;
CREATE TABLE steps(id INTEGER PRIMARY KEY, product INTEGER NOT NULL REFERENCES products, place INTEGER NOT NULL, name TEXT NOT NULL, machine INTEGER NOT NULL REFERENCES machines,
    setup INTEGER NOT NULL CHECK(setup>=0), each INTEGER NOT NULL CHECK(each>0), alike INTEGER NOT NULL DEFAULT 1, gone TEXT NOT NULL DEFAULT '');
CREATE TABLE runs(id INTEGER PRIMARY KEY, step INTEGER NOT NULL REFERENCES steps, job INTEGER REFERENCES jobs, machine INTEGER NOT NULL REFERENCES machines, began TEXT NOT NULL, ended TEXT,
    setup INTEGER NOT NULL DEFAULT 0 CHECK(setup>=0), good INTEGER NOT NULL DEFAULT 0 CHECK(good>=0), rework INTEGER NOT NULL DEFAULT 0 CHECK(rework>=0), scrap INTEGER NOT NULL DEFAULT 0 CHECK(scrap>=0));
CREATE TABLE faults(id INTEGER PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL, product INTEGER NOT NULL REFERENCES products, run INTEGER REFERENCES runs, step INTEGER REFERENCES steps,
    pieces INTEGER NOT NULL CHECK(pieces>0), outcome TEXT NOT NULL CHECK(outcome IN ('rework','scrap','customer')), cost INTEGER);
CREATE TABLE measures(id INTEGER PRIMARY KEY, step INTEGER NOT NULL REFERENCES steps, name TEXT NOT NULL COLLATE NOCASE UNIQUE, unit TEXT NOT NULL, low REAL, high REAL, since TEXT NOT NULL DEFAULT '');
CREATE TABLE readings(id INTEGER PRIMARY KEY, measure INTEGER NOT NULL REFERENCES measures, at TEXT NOT NULL, machine INTEGER REFERENCES machines, found TEXT NOT NULL);
ALTER TABLE recipes ADD COLUMN step INTEGER REFERENCES steps;
CREATE INDEX runs_by_day ON runs(began);
CREATE INDEX runs_by_job ON runs(job);
CREATE INDEX faults_by_day ON faults(day);
CREATE INDEX readings_of ON readings(measure, at);
"""
VEIL = """
CREATE TEMP VIEW shifts AS SELECT id, CASE WHEN names_kept(name) THEN 'Shift ' || id ELSE name END name, days, began, ended FROM main.shifts;
CREATE TEMP VIEW closed AS SELECT id, CASE WHEN names_kept(name) THEN 'Day off ' || id ELSE name END name, first, last FROM main.closed;
CREATE TEMP VIEW steps AS SELECT id, product, place, CASE WHEN names_kept(name) THEN 'Step ' || place ELSE name END name, machine, setup, each, alike, gone FROM main.steps;
CREATE TEMP VIEW measures AS SELECT id, step, CASE WHEN names_kept(name) THEN 'Measurement ' || id ELSE name END name, CASE WHEN names_kept(unit) THEN '' ELSE unit END unit, low, high, since FROM main.measures;
CREATE TEMP VIEW faults AS SELECT id, day, CASE WHEN names_kept(kind) THEN 'The reason stays on this computer' ELSE kind END kind, product, run, step, pieces, outcome, cost FROM main.faults;
"""
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
OUTCOMES = {"rework": "Reworked", "scrap": "Scrapped", "customer": "Came back from a customer"}
UNSAID = "Not said"


# Reading


def shifts(db):
    """When the company works."""
    return [dict(row, days=[DAYS[int(d) - 1] for d in row["days"]]) for row in rows(db, "SELECT * FROM shifts ORDER BY began, id")]


def closed(db):
    """The days on which nobody works, from last month on."""
    return rows(db, "SELECT * FROM closed WHERE last>=? ORDER BY first, id", (date.today() - timedelta(days=30)).isoformat())


def steps(db, product=""):
    """How each product is made, step by step."""
    return [dict(row, each=row["each"] / 60, alike=bool(row["alike"])) for row in rows(db, """SELECT s.id, p.name product, s.place, s.name, m.name machine, s.setup, s.each, s.alike FROM steps s
        JOIN products p ON p.id=s.product JOIN machines m ON m.id=s.machine WHERE s.gone='' AND instr(lower(p.name||' '||p.sku), lower(?)) ORDER BY p.name, s.place, s.id""", text(product, "Product", needed=False))]


def runs(db, search="", open_only=False):
    """Which step ran when on which machine, and what came out of it, newest first."""
    return rows(db, """SELECT r.id, r.job work_order, p.name product, s.name step, m.name machine, r.began, r.ended, r.setup, r.good, r.rework, r.scrap FROM runs r JOIN steps s ON s.id=r.step
        JOIN products p ON p.id=s.product JOIN machines m ON m.id=r.machine WHERE instr(lower(p.name||' '||s.name||' '||m.name||' '||coalesce(r.job, '')), lower(?)) AND (r.ended IS NULL OR NOT ?)
        ORDER BY r.ended IS NOT NULL, r.began DESC, r.id DESC LIMIT 200""", text(search, "Search", needed=False), bool(open_only))


def faults(db, search=""):
    """What went wrong with which pieces, newest first."""
    return rows(db, """SELECT f.id, f.day, f.kind, p.name product, s.name step, m.name machine, f.pieces, f.outcome, f.cost FROM faults f JOIN products p ON p.id=f.product LEFT JOIN steps s ON s.id=f.step
        LEFT JOIN runs r ON r.id=f.run LEFT JOIN machines m ON m.id=r.machine WHERE instr(lower(f.kind||' '||p.name||' '||coalesce(s.name, '')||' '||coalesce(m.name, '')), lower(?))
        ORDER BY f.day DESC, f.id DESC LIMIT 200""", text(search, "Search", needed=False))


def measures(db, search=""):
    """What is measured, what it has to stay within, and the last reading."""
    found = rows(db, """SELECT g.id, g.name, g.unit, g.low, g.high, g.since, s.name step, p.name product FROM measures g JOIN steps s ON s.id=g.step JOIN products p ON p.id=s.product
        WHERE instr(lower(g.name||' '||p.name||' '||s.name), lower(?)) ORDER BY g.name""", text(search, "Search", needed=False))
    for row in found:
        last = rows(db, "SELECT r.at, r.found, m.name machine FROM readings r LEFT JOIN machines m ON m.id=r.machine WHERE r.measure=? ORDER BY r.at DESC, r.id DESC LIMIT 1", row["id"])
        row["last"] = dict(last[0], found=json.loads(last[0]["found"])) if last else None
    return found


def to_do(db, job):
    """What is left of a work order: for each step how many pieces still have to go through it, and how many are ready for it."""
    out, later = [], 0
    done = {row["step"]: row for row in rows(db, "SELECT step, sum(good+rework) passed, sum(scrap) scrap FROM runs WHERE job=? AND ended IS NOT NULL GROUP BY step", job["id"])}
    for step in reversed(rows(db, "SELECT * FROM steps WHERE product=? AND gone='' ORDER BY place, id", job["product"])):
        seen = done.get(step["id"], {"passed": 0, "scrap": 0})
        # What was reported without its steps went through all of them.
        passed = max(seen["passed"], job["good"])
        out.insert(0, dict(step, passed=passed, left=max(0, job["quantity"] + later - passed)))
        later += seen["scrap"]
    for before_, step in zip([None, *out], out):
        step["ready"] = step["left"] if before_ is None else max(0, min(step["left"], before_["passed"] - step["passed"] - done.get(step["id"], {"scrap": 0})["scrap"]))
    return out


def open_hours(db, start, end):
    """The stretches between two moments in which the company works, in order and joined where shifts meet. None where nobody said."""
    found = rows(db, "SELECT * FROM shifts")
    if not found:
        return None
    out, at, off = [], start.date() - timedelta(days=1), rows(db, "SELECT first, last FROM closed")
    while at <= end.date():
        for shift in found if not any(o["first"] <= at.isoformat() <= o["last"] for o in off) else ():
            if str(at.isoweekday()) in shift["days"]:
                began, ended = (datetime.combine(at, time.fromisoformat(shift[k])) for k in ("began", "ended"))
                ended += timedelta(days=ended <= began)  # A night shift ends on the next day.
                out.append((max(began, start), min(ended, end)))
        at += timedelta(days=1)
    joined = []
    for began, ended in sorted(s for s in out if s[1] > s[0]):
        if joined and began <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], ended)
        else:
            joined.append([began, ended])
    return joined


def shift_at(found, moment_):
    """The name of the shift in which something began."""
    at = datetime.fromisoformat(moment_)
    for shift in found:
        for day in (at.date(), at.date() - timedelta(days=1)):
            began, ended = (datetime.combine(day, time.fromisoformat(shift[k])) for k in ("began", "ended"))
            if str(day.isoweekday()) in shift["days"] and began <= at < ended + timedelta(days=ended <= began):
                return shift["name"]
    return None


# Changing


def output(db, job, good, scrap, place=None):
    """Put what came out of a work order into stock, and take what it was made of off the shelf. A piece that is thrown away at some
    step took only what had gone in by then. Returns what is left to say."""
    if job["finished"]:
        raise Refused(f"Work order {job['id']} is already finished.")
    if job["good"] + good > job["quantity"]:
        raise Refused(f"Work order {job['id']} only needs {job['quantity'] - job['good']} more.")
    ready = job["good"] + good == job["quantity"]
    db.execute("UPDATE jobs SET good=good+?, scrap=scrap+?, finished=? WHERE id=?", (good, scrap, moment() if ready else None, job["id"]))
    db.execute("UPDATE products SET stock=stock+? WHERE id=?", (good, job["product"]))
    made = db.execute("INSERT INTO made(job,product,day,good,scrap) VALUES(?,?,?,?,?)", (job["id"], job["product"], date.today().isoformat(), good, scrap)).lastrowid
    left = "It is finished." if ready else f"{job['quantity'] - job['good'] - good} to go."
    return f"{left}{supply.use(db, job['product'], good + scrap, made, place)}"


def minutes(value, what, least=0.0):
    try:
        said = float(value.replace(",", ".") if isinstance(value, str) else value)
    except (TypeError, ValueError):
        raise Refused(f"{what} has to be a number of minutes, such as 2.5.") from None
    if isinstance(value, bool) or not least <= said <= 100_000:
        raise Refused(f"{what} has to be a number of minutes, {'more than 0' if least else 'or 0'}.")
    return said


def which(db, product, step):
    """A step of a product, by its name or its place."""
    found = rows(db, "SELECT * FROM steps WHERE product=? AND gone='' ORDER BY place, id", product["id"])
    if not found:
        raise Refused(f"Nobody has written down yet how {product['name']} is made.")
    said = text(str(step), "Step").lower()
    hit = [s for s in found if s["name"].lower() == said] or [s for s in found if said == str(s["place"])] or [s for s in found if said in s["name"].lower()]
    if len(hit) != 1:
        raise Refused(f"{product['name']} has the steps {', '.join(s['name'] for s in found)}. Name one of them.")
    return hit[0]


def set_step(db, product, name, machine, each, setup=0, place=None, alike=True):
    row, on, name = find(db, "products", product, "Product"), find(db, "machines", machine, "Machine"), text(name, "The step", 60)
    seconds, setup = max(1, round(minutes(each, "The time for one piece", 1 / 60) * 60)), round(minutes(setup, "Setting up"))
    if type(alike) is not bool:
        raise Refused("Another machine of the same kind can do it, or it can't.")
    there = rows(db, "SELECT * FROM steps WHERE product=? AND gone='' ORDER BY place, id", row["id"])
    old = next((s for s in there if s["name"].lower() == name.lower()), None)
    order = [s["id"] for s in there if s is not old]
    ident = old["id"] if old else db.execute("INSERT INTO steps(product,place,name,machine,setup,each) VALUES(?,?,?,?,?,?)", (row["id"], len(there) + 1, name, on["id"], setup, seconds)).lastrowid
    at = whole(place, "The place", 1) if place is not None else old["place"] if old else len(there) + 1
    order.insert(min(at, len(order) + 1) - 1, ident)
    db.execute("UPDATE steps SET name=?, machine=?, setup=?, each=?, alike=? WHERE id=?", (name, on["id"], setup, seconds, int(alike), ident))
    for n, one in enumerate(order, 1):
        db.execute("UPDATE steps SET place=? WHERE id=? AND place!=?", (n, one, n))
    return {"done": f"{row['name']}, step {order.index(ident) + 1}: {name} on {on['name']}, {seconds / 60:g} minutes a piece.", "id": ident}


def remove_step(db, product, step):
    row = find(db, "products", product, "Product")
    one = which(db, row, step)
    if db.execute("SELECT 1 FROM runs WHERE step=? AND ended IS NULL", (one["id"],)).fetchone():
        raise Refused(f"{one['name']} is running now. Finish it first.")
    db.execute("UPDATE steps SET gone=? WHERE id=?", (date.today().isoformat(), one["id"]))
    db.execute("UPDATE recipes SET step=NULL WHERE step=?", (one["id"],))
    db.execute("UPDATE steps SET place=place-1 WHERE product=? AND gone='' AND place>?", (row["id"], one["place"]))
    return {"done": f"{row['name']} is made without “{one['name']}” from now on."}


def starting(db, work_order, step, machine):
    """The step, the machine and the pieces that would start, or why they can't."""
    job = numbered(db, "jobs", work_order, "Work order")
    product = numbered(db, "products", job["product"], "Product")
    if job["finished"]:
        raise Refused(f"Work order {job['id']} is already finished.")
    todo = to_do(db, job)
    if not todo:
        raise Refused(f"Nobody has written down yet how {product['name']} is made.")
    running = {row["step"] for row in rows(db, "SELECT step FROM runs WHERE job=? AND ended IS NULL", job["id"])}
    if step in (None, ""):
        one = next((s for s in todo if s["ready"] and s["id"] not in running), None)
        if not one:
            raise Refused(f"Nothing of work order {job['id']} is ready for its next step yet.")
    else:
        one = next(s for s in todo if s["id"] == which(db, product, step)["id"])
        if not one["ready"]:
            raise Refused(f"Nothing of work order {job['id']} is ready for “{one['name']}”.")
    usual = numbered(db, "machines", one["machine"], "Machine")
    on = find(db, "machines", machine, "Machine") if machine not in (None, "") else usual
    if on["id"] != usual["id"] and not (one["alike"] and on["kind"].lower() == usual["kind"].lower()):
        raise Refused(f"“{one['name']}” runs on {usual['name']}, not on {on['name']}.")
    if on["stopped"]:
        raise Refused(f"{on['name']} is stopped: {on['stopped']}.")
    busy = rows(db, "SELECT r.job, s.name FROM runs r JOIN steps s ON s.id=r.step WHERE r.machine=? AND r.ended IS NULL", on["id"])
    if busy:
        raise Refused(f"{on['name']} still works on “{busy[0]['name']}”{f' of work order ' + str(busy[0]['job']) if busy[0]['job'] else ''}. Finish that first.")
    return job, product, one, on


def start_step(db, work_order, step=None, machine=None):
    job, product, one, on = starting(db, work_order, step, machine)
    ident = db.execute("INSERT INTO runs(step,job,machine,began) VALUES(?,?,?,?)", (one["id"], job["id"], on["id"], moment())).lastrowid
    db.execute("UPDATE jobs SET machine=? WHERE id=? AND machine!=?", (on["id"], job["id"], on["id"]))
    return {"done": f"{on['name']} started “{one['name']}” for work order {job['id']}, {one['ready']} × {product['name']}.", "id": ident}


def running(db, machine):
    on = find(db, "machines", machine, "Machine")
    found = rows(db, "SELECT * FROM runs WHERE machine=? AND ended IS NULL ORDER BY id DESC LIMIT 1", on["id"])
    if not found:
        raise Refused(f"No step is running on {on['name']}.")
    return on, found[0], numbered(db, "steps", found[0]["step"], "Step")


def finish_step(db, machine, good, rework=0, scrap=0, setup=None, fault=""):
    on, run, step = running(db, machine)
    good, rework, scrap, fault = whole(good, "Good pieces"), whole(rework, "Reworked pieces"), whole(scrap, "Scrap"), text(fault, "What was wrong", 80, False)
    if not good + rework + scrap:
        raise Refused("Enter how many pieces were made.")
    job = numbered(db, "jobs", run["job"], "Work order")
    todo = to_do(db, job)
    mine = next((s for s in todo if s["id"] == step["id"]), None)
    if mine and good + rework + scrap > mine["ready"]:
        raise Refused(f"Only {mine['ready']} were ready for “{step['name']}”.")
    lasted = max(0, int((datetime.now() - datetime.fromisoformat(run["began"])).total_seconds() // 60))
    setup = min(lasted, step["setup"]) if setup in (None, "") else whole(setup, "Minutes to set up")
    db.execute("UPDATE runs SET ended=?, setup=?, good=?, rework=?, scrap=? WHERE id=?", (moment(), setup, good, rework, scrap, run["id"]))
    for pieces, outcome in ((rework, "rework"), (scrap, "scrap")):
        if pieces:
            db.execute("INSERT INTO faults(day,kind,product,run,step,pieces,outcome) VALUES(?,?,?,?,?,?,?)", (date.today().isoformat(), fault or UNSAID, step["product"], run["id"], step["id"], pieces, outcome))
    last = not mine or mine is todo[-1]
    said = output(db, job, good + rework if last else 0, scrap, step["place"]) if last or scrap else ""
    count = ", ".join(f"{n} {word}" for n, word in ((good, "good"), (rework, "reworked"), (scrap, "scrapped")) if n)
    return {"done": f"{on['name']} finished “{step['name']}” of work order {job['id']}: {count}.{' ' + said if last else ''}"}


def note_fault(db, product, kind, pieces, outcome="customer", step=None, cost=None):
    row, kind = find(db, "products", product, "Product"), text(kind, "What was wrong", 80)
    if outcome not in OUTCOMES:
        raise Refused("They were reworked, scrapped, or came back from a customer.")
    many, one = whole(pieces, "Pieces", 1), which(db, row, step) if step not in (None, "") else None
    paid = cents(cost, "What it cost") if cost not in (None, "") else None
    ident = db.execute("INSERT INTO faults(day,kind,product,step,pieces,outcome,cost) VALUES(?,?,?,?,?,?,?)", (date.today().isoformat(), kind, row["id"], one and one["id"], many, outcome, paid)).lastrowid
    return {"done": f"Noted: {kind}, {many} × {row['name']}. {OUTCOMES[outcome]}.", "id": ident}


def weekdays(value):
    """Days of the week from "Mon to Fri", "Mon, Wed" or a list, as digits, Monday 1."""
    said = ", ".join(map(str, value)) if isinstance(value, list) else text(value, "The days", 80)
    index = {d.lower(): n for n, d in enumerate(DAYS, 1)}
    out = set()
    for part in re.split(r"[,;/&]|\band\b", said.lower()):
        ends = [index.get(word[:3]) for word in re.findall(r"[a-z]{3,}", part)]
        if not part.strip():
            continue
        if None in ends or len(ends) not in (1, 2):
            raise Refused("Write the days like Mon to Fri, or Mon, Wed, Sat.")
        first, last = ends[0], ends[-1]
        out |= {(first - 1 + n) % 7 + 1 for n in range((last - first) % 7 + 1)}
    if not out:
        raise Refused("Pick at least one day.")
    return "".join(map(str, sorted(out)))


def clock(value, what):
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?", str(value).strip())
    if not m or int(m[1]) > 23 or int(m[2] or 0) > 59:
        raise Refused(f"{what} has to be a time, such as 06:00.")
    return f"{int(m[1]):02}:{m[2] or '00'}"


def set_hours(db, name, days, began, ended):
    name, days, began, ended = text(name, "Name", 40), weekdays(days), clock(began, "The beginning"), clock(ended, "The end")
    if began == ended:
        raise Refused("A shift has to end at another time than it begins.")
    old = db.execute("SELECT id FROM shifts WHERE name=?", (name,)).fetchone()
    if old:
        db.execute("UPDATE shifts SET name=?, days=?, began=?, ended=? WHERE id=?", (name, days, began, ended, old[0]))
    else:
        db.execute("INSERT INTO shifts(name,days,began,ended) VALUES(?,?,?,?)", (name, days, began, ended))
    return {"done": f"{name}: {', '.join(DAYS[int(d) - 1] for d in days)}, {began} to {ended}."}


def remove_hours(db, name):
    row = find(db, "shifts", name, "Shift")
    db.execute("DELETE FROM shifts WHERE id=?", (row["id"],))
    return {"done": f"{row['name']} is no shift any more."}


def set_closed(db, name, first, last=None):
    name, first = text(name, "Name", 60), day(first)
    last = day(last) if last not in (None, "") else first
    if not first <= last <= (date.fromisoformat(first) + timedelta(days=366)).isoformat():
        raise Refused("The last day has to be on or after the first, and within a year.")
    old = db.execute("SELECT id FROM closed WHERE name=?", (name,)).fetchone()
    if old:
        db.execute("UPDATE closed SET name=?, first=?, last=? WHERE id=?", (name, first, last, old[0]))
    else:
        db.execute("INSERT INTO closed(name,first,last) VALUES(?,?,?)", (name, first, last))
    return {"done": f"Nobody works {'on ' + first if last == first else f'from {first} to {last}'}: {name}."}


def remove_closed(db, name):
    row = find(db, "closed", name, "Day off")
    db.execute("DELETE FROM closed WHERE id=?", (row["id"],))
    return {"done": f"{row['name']} is a working time again."}


def set_rate(db, machine, rate):
    row, paid = find(db, "machines", machine, "Machine"), cents(rate, "What an hour costs")
    db.execute("UPDATE machines SET rate=? WHERE id=?", (paid, row["id"]))
    return {"done": f"An hour on {row['name']} counts as {paid / 100:,.2f}."}


def number(value, what, needed=False):
    if value in (None, "") and not needed:
        return None
    try:
        said = float(value.replace(",", ".") if isinstance(value, str) else value)
    except (TypeError, ValueError):
        raise Refused(f"{what} has to be a number.") from None
    if isinstance(value, bool) or not abs(said) < 1e12:
        raise Refused(f"{what} has to be a number.")
    return said


def add_measure(db, product, step, name, unit="", low=None, high=None):
    row = find(db, "products", product, "Product")
    one, name, unit = which(db, row, step), text(name, "What is measured", 60), text(unit, "Unit", 12, False)
    low, high = number(low, "The least"), number(high, "The most")
    if low is not None and high is not None and low >= high:
        raise Refused("The least has to be under the most.")
    if db.execute("SELECT 1 FROM measures WHERE name=?", (name,)).fetchone():
        raise Refused(f"{name} is measured already. Give this one another name.")
    ident = db.execute("INSERT INTO measures(step,name,unit,low,high) VALUES(?,?,?,?,?)", (one["id"], name, unit, low, high)).lastrowid
    return {"done": f"{name} is measured at “{one['name']}” of {row['name']}.", "id": ident}


def readings(value):
    said = value if isinstance(value, list) else re.split(r"[;\s]+", text(value, "What was measured", 400))
    out = [number(v, "What was measured", True) for v in said if v != ""]
    if not 1 <= len(out) <= 50:
        raise Refused("Enter 1 to 50 readings.")
    return out


def note_measure(db, measure, found, machine=None):
    row, found = find(db, "measures", measure, "Measurement"), readings(found)
    step = numbered(db, "steps", row["step"], "Step")
    on = find(db, "machines", machine, "Machine")["id"] if machine not in (None, "") else (db.execute("SELECT machine FROM runs WHERE step=? ORDER BY ended IS NOT NULL, began DESC LIMIT 1", (step["id"],)).fetchone() or [step["machine"]])[0]
    db.execute("INSERT INTO readings(measure,at,machine,found) VALUES(?,?,?,?)", (row["id"], moment(), on, json.dumps(found)))
    outside = [v for v in found if row["low"] is not None and v < row["low"] or row["high"] is not None and v > row["high"]]
    return {"done": f"Noted {len(found)} {'reading' if len(found) == 1 else 'readings'} of {row['name']}." + (f" {len(outside)} outside of what is allowed." if outside else "")}


def renew_measure(db, measure):
    row = find(db, "measures", measure, "Measurement")
    db.execute("UPDATE measures SET since=? WHERE id=?", (moment(), row["id"]))
    return {"done": f"The limits of {row['name']} are drawn anew from the readings after now."}


SEARCH = field("string", "Part of a name. Leave out for all of them.")
PRODUCT, MACHINE, ORDER = field("string", "Name or code"), field("string", "Machine name"), field("integer", "Work order number")
OPERATIONS = {
    "shifts": (shifts, False, "Look up working hours", "The shifts in which the company works.", {}, []),
    "closed": (closed, False, "Look up days off", "The days on which nobody works.", {}, []),
    "steps": (steps, False, "Look up how things are made", "The steps of each product, with the machine, the minutes to set it up and the minutes for one piece.", {"product": PRODUCT}, []),
    "runs": (runs, False, "Look up what ran", "Which step ran when on which machine, with good, reworked and scrapped pieces.", {"search": SEARCH, "open_only": field("boolean", "Only what runs now")}, []),
    "faults": (faults, False, "Look up faults", "What went wrong with which pieces, at which step and machine.", {"search": SEARCH}, []),
    "measures": (measures, False, "Look up measurements", "What is measured, its limits and the last reading.", {"search": SEARCH}, []),
    "set_step": (set_step, True, "Change how a product is made", "Add a step to a product, or change the one with this name.",
                 {"product": PRODUCT, "name": field("string", "What is done, such as Mill the housing"), "machine": MACHINE, "each": field("number", "Minutes for one piece, such as 2.5"),
                  "setup": field("number", "Minutes to set the machine up"), "place": field("integer", "Which step it is, 1 for the first"), "alike": field("boolean", "Whether another machine of the same kind can do it")}, ["product", "name", "machine", "each"]),
    "remove_step": (remove_step, True, "Take a step away", "A product is made without this step from now on.", {"product": PRODUCT, "step": field("string", "Its name or place")}, ["product", "step"]),
    "start_step": (start_step, True, "Record that a step started", "Record that a machine began the next step of a work order. It doesn't control the machine.",
                   {"work_order": ORDER, "step": field("string", "The next one if left out"), "machine": field("string", "The usual one if left out")}, ["work_order"]),
    "finish_step": (finish_step, True, "Record that a step is done", "Record what came out of the step that runs on a machine. After the last step, good pieces go into stock.",
                    {"machine": MACHINE, "good": field("integer", "Right the first time"), "rework": field("integer", "Right after more work"), "scrap": field("integer", "Thrown away"),
                     "setup": field("integer", "Minutes that setting up took"), "fault": field("string", "What was wrong with the others")}, ["machine", "good"]),
    "note_fault": (note_fault, True, "Note a fault", "Note pieces that turned out wrong later, such as those that a customer sent back.",
                   {"product": PRODUCT, "kind": field("string", "What was wrong"), "pieces": field("integer", "How many"), "outcome": field("string", "What became of them", enum=list(OUTCOMES)),
                    "step": field("string", "The step that caused it, if known"), "cost": field("number", "What it cost, if known")}, ["product", "kind", "pieces"]),
    "set_hours": (set_hours, True, "Change the working hours", "Say when the company works: a new shift, or other hours for the one with this name.",
                  {"name": field("string", "Such as Early"), "days": field("string", "Such as Mon to Fri"), "began": field("string", "Such as 06:00"), "ended": field("string", "Such as 14:00")}, ["name", "days", "began", "ended"]),
    "remove_hours": (remove_hours, True, "Take a shift away", "The company no longer works this shift.", {"name": field("string", "Its name")}, ["name"]),
    "set_closed": (set_closed, True, "Add days off", "Write down days on which the company is closed, such as a holiday. A name that is there already gets the new days.",
                   {"name": field("string", "Such as Christmas"), "first": field("string", "YYYY-MM-DD"), "last": field("string", "YYYY-MM-DD, the first day if left out")}, ["name", "first"]),
    "remove_closed": (remove_closed, True, "Take days off back", "The company works on these days after all.", {"name": field("string", "Their name")}, ["name"]),
    "set_rate": (set_rate, True, "Change what a machine's hour costs", "Set what an hour on a machine costs, with the person at it.", {"machine": MACHINE, "rate": field("number", "Such as 85")}, ["machine", "rate"]),
    "add_measure": (add_measure, True, "Measure something", "Name something that is measured at a step, and what it has to stay within.",
                    {"product": PRODUCT, "step": field("string", "Its name or place"), "name": field("string", "Such as Ring diameter"), "unit": field("string", "Such as mm"),
                     "low": field("number", "The least that is allowed"), "high": field("number", "The most that is allowed")}, ["product", "step", "name"]),
    "note_measure": (note_measure, True, "Note a measurement", "Note what was measured on one or several pieces, one after another.",
                     {"measure": field("string", "What was measured"), "found": field("array", "The readings", items=field("number", "One piece")), "machine": field("string", "The one that ran if left out")}, ["measure", "found"]),
    "renew_measure": (renew_measure, True, "Draw a measurement's limits anew", "After the machine was put right: the limits come from the readings after now.", {"measure": field("string", "What is measured")}, ["measure"]),
}
LINES = {
    "set_step": {"product": "Product", "name": "Step", "machine": "Machine", "each": "Minutes a piece", "setup": "Minutes to set up", "place": "Place", "alike": "Another machine of that kind"},
    "remove_step": {"product": "Product", "step": "Step"},
    "start_step": {"work_order": "Work order", "step": "Step", "machine": "Machine"},
    "finish_step": {"machine": "Machine", "good": "Right the first time", "rework": "Reworked", "scrap": "Scrapped", "setup": "Minutes to set up", "fault": "What was wrong"},
    "note_fault": {"product": "Product", "kind": "What was wrong", "pieces": "Pieces", "outcome": "What became of them", "step": "Step", "cost": "Cost"},
    "set_hours": {"name": "Shift", "days": "Days", "began": "From", "ended": "To"},
    "remove_hours": {"name": "Shift"},
    "set_closed": {"name": "Name", "first": "First day", "last": "Last day"},
    "remove_closed": {"name": "Name"},
    "set_rate": {"machine": "Machine", "rate": "An hour costs"},
    "add_measure": {"product": "Product", "step": "Step", "name": "What is measured", "unit": "Unit", "low": "The least", "high": "The most"},
    "note_measure": {"measure": "What was measured", "found": "Readings", "machine": "Machine"},
    "renew_measure": {"measure": "What is measured"},
}


def details(db, name, arguments, show, amount):
    """The change in a form that can mean only one thing, and what a person sees before saying yes."""
    exact, lines = dict(arguments), LINES[name]
    if name in ("set_step", "remove_step", "note_fault", "add_measure"):
        row = find(db, "products", arguments["product"], "Product")
        exact["product"] = row["id"]
        show("Product", f"{row['name']} ({row['sku']})")
        if name == "set_step":
            old = rows(db, "SELECT s.name, m.name machine, s.setup, s.each, s.place FROM steps s JOIN machines m ON m.id=s.machine WHERE s.product=? AND s.gone='' AND s.name=?", row["id"], text(arguments["name"], "The step", 60))
            on = find(db, "machines", arguments["machine"], "Machine")
            exact["machine"] = on["id"]
            show("Step", text(arguments["name"], "The step", 60))
            show("Now", f"On {old[0]['machine']}, {old[0]['each'] / 60:g} minutes a piece, {old[0]['setup']} to set up" if old else "It has no such step yet")
            show("Machine", on["name"])
            show("Minutes a piece", f"{minutes(arguments['each'], 'The time for one piece', 1 / 60):g}")
            show("Minutes to set up", f"{minutes(arguments.get('setup', 0), 'Setting up'):g}")
            if arguments.get("place") is not None:
                show("Place", whole(arguments["place"], "The place", 1))
            show("Another machine of that kind", "Can do it too" if arguments.get("alike", True) else "Can’t do it")
        elif name == "remove_step":
            one = which(db, row, arguments["step"])
            exact["step"] = one["name"]
            show("Step", f"{one['place']}, {one['name']}")
        elif name == "note_fault":
            show("What was wrong", text(arguments["kind"], "What was wrong", 80))
            show("Pieces", whole(arguments["pieces"], "Pieces", 1))
            show("What became of them", OUTCOMES.get(arguments.get("outcome", "customer"), "?"))
            if arguments.get("step"):
                exact["step"] = which(db, row, arguments["step"])["name"]
                show("Step", exact["step"])
            if arguments.get("cost") not in (None, ""):
                show("Cost", amount(cents(arguments["cost"], "What it cost")))
        else:
            exact["step"] = which(db, row, arguments["step"])["name"]
            show("Step", exact["step"])
            show("What is measured", text(arguments["name"], "What is measured", 60))
            if arguments.get("unit"):
                show("Unit", text(arguments["unit"], "Unit", 20))
            for key in ("low", "high"):
                if arguments.get(key) not in (None, ""):
                    show(lines[key], f"{number(arguments[key], lines[key]):g} {text(arguments.get('unit', ''), 'Unit', 12, False)}".strip())
    elif name == "start_step":
        job, product, one, on = starting(db, arguments["work_order"], arguments.get("step"), arguments.get("machine"))
        exact = {"work_order": job["id"], "step": one["name"], "machine": on["id"]}
        show("Work order", f"{job['id']}, {product['name']}")
        show("Step", one["name"])
        show("Machine", on["name"])
        show("Pieces that are ready for it", one["ready"])
    elif name == "finish_step":
        on, run, step = running(db, arguments["machine"])
        exact["machine"] = on["id"]
        show("Machine", on["name"])
        show("Step", f"{step['name']}, work order {run['job']}")
        show("Began", run["began"].replace("T", " "))
        for key in ("good", "rework", "scrap"):
            if key == "good" or arguments.get(key):
                show(lines[key], whole(arguments.get(key, 0), lines[key]))
        if arguments.get("setup") not in (None, ""):
            show("Minutes to set up", whole(arguments["setup"], "Minutes to set up"))
        if arguments.get("fault"):
            show("What was wrong", text(arguments["fault"], "What was wrong", 80))
    elif name == "set_hours":
        exact = {"name": text(arguments["name"], "Name", 40), "days": ", ".join(DAYS[int(d) - 1] for d in weekdays(arguments["days"])), "began": clock(arguments["began"], "The beginning"), "ended": clock(arguments["ended"], "The end")}
        old = rows(db, "SELECT * FROM shifts WHERE name=?", exact["name"])
        show("Shift", exact["name"])
        show("Now", f"{', '.join(DAYS[int(d) - 1] for d in old[0]['days'])}, {old[0]['began']} to {old[0]['ended']}" if old else "There is no such shift yet")
        show("Days", exact["days"])
        show("From", exact["began"])
        show("To", exact["ended"])
    elif name == "remove_hours":
        row = find(db, "shifts", arguments["name"], "Shift")
        exact["name"] = row["id"]
        show("Shift", f"{row['name']}, {row['began']} to {row['ended']}")
    elif name == "set_closed":
        exact = {"name": text(arguments["name"], "Name", 60), "first": day(arguments["first"])}
        exact["last"] = day(arguments["last"]) if arguments.get("last") else exact["first"]
        show("Name", exact["name"])
        show("First day", exact["first"])
        show("Last day", exact["last"])
    elif name == "remove_closed":
        row = find(db, "closed", arguments["name"], "Day off")
        exact["name"] = row["id"]
        show("Name", row["name"])
        show("First day", row["first"])
        show("Last day", row["last"])
    elif name == "set_rate":
        row = find(db, "machines", arguments["machine"], "Machine")
        exact["machine"] = row["id"]
        show("Machine", row["name"])
        show("Now", amount(row["rate"]) if row["rate"] is not None else "Nobody has said")
        show("An hour costs", amount(cents(arguments["rate"], "What an hour costs")))
    else:
        row = find(db, "measures", arguments["measure"], "Measurement")
        exact["measure"] = row["id"]
        show("What was measured" if name == "note_measure" else "What is measured", row["name"])
        if name == "note_measure":
            exact["found"] = readings(arguments["found"])
            show("Readings", ", ".join(f"{v:g}" for v in exact["found"]) + f" {row['unit']}".rstrip())
            if arguments.get("machine"):
                on = find(db, "machines", arguments["machine"], "Machine")
                exact["machine"] = on["id"]
                show("Machine", on["name"])
        else:
            show("From now on", "The limits come from the readings after now, 25 samples at first")
    return exact


# Made-up records for the example company

# Product: its steps as (what, machine, minutes to set up, minutes a piece).
ROUTES = {
    1: (("Mill the housing", 1, 60, 150), ("Fit the optics", 5, 45, 480), ("Shake test", 7, 30, 60)),
    2: (("Turn the rotor", 3, 40, 90), ("Mill the housing", 1, 45, 100), ("Assemble", 5, 30, 120), ("Balance", 7, 30, 45)),
    3: (("Mill the enclosure", 2, 45, 110), ("Assemble", 5, 30, 240), ("Signal test", 7, 20, 45)),
    4: (("Mill the body", 2, 30, 35), ("Fit the sensor", 5, 20, 50)),
    5: (("Cut the tabs", 4, 20, 30), ("Weld and close", 5, 30, 200), ("Charge test", 7, 30, 60)),
    6: (("Cut the cells", 4, 30, 60), ("Cure the panel", 6, 60, 240), ("Light test", 7, 20, 40)),
    7: (("Turn the core", 3, 30, 70), ("Cure the winding", 6, 30, 90)),
    8: (("Cut and strip", 4, 15, 12),),
    9: (("Cut the film", 4, 15, 25), ("Join the layers", 5, 15, 60)),
    10: (("Mill the enclosure", 1, 45, 120), ("Fit the boards", 5, 45, 540), ("Shake test", 7, 30, 90)),
    11: (("Mill the ring", 2, 60, 210), ("Release test", 7, 30, 60)),
    12: (("Print the feed", 8, 90, 900), ("Finish the faces", 2, 60, 240), ("Range test", 7, 45, 180)),
}
# What an hour costs, how long work takes against its plan, and what stops the machine.
FLOOR = {
    1: (95, 1.05, ("Tool change", "Coolant low", "Setup")), 2: (95, 1.12, ("Tool change", "Coolant low", "Sensor fault")), 3: (80, 1.02, ("Tool change", "Waiting for material")), 4: (90, 1.0, ("Waiting for material", "Sensor fault")),
    5: (70, 1.1, ("Waiting for material", "Setup")), 6: (40, 1.0, ("Sensor fault", "Setup")), 7: (55, 1.04, ("Sensor fault", "Setup")), 8: (110, 1.03, ("Waiting for material", "Sensor fault")),
}
WRONG = {1: "Chatter marks", 2: "Chatter marks", 3: "Out of round", 4: "Wrong length", 5: "Scratched on assembly", 6: "Layer came loose", 7: "Failed its test", 8: "Pores in the metal"}
# What stands on the machines: the work order, its product and machine, the step that runs, and the pieces that passed each step or were scrapped there.
STANDS = (
    (1, 2, 1, 2, (41, 33, 30, 27), (0, 1, 0, 0)), (2, 11, 2, 1, (5, 5), (2, 0)), (3, 4, 5, 2, (60, 44), (0, 0)), (4, 7, 3, 1, (16, 9), (0, 0)),
    (5, 6, 6, 2, (17, 13, 12), (0, 1, 0)), (6, 8, 4, 1, (130,), (6,)), (7, 12, 8, 1, (2, 1, 1), (0, 0, 0)),
)
NOW = [(job, product, machine, passed[-1]) for job, product, machine, _, passed, _ in STANDS]
HOT = 42  # Days since when the spindle of Mill 2 runs hot, and its rings come out too wide.


def invent(db, today, new=True):
    """Half a year on the floor of the made-up company: every lot that it made, step by step, and what stands on the machines now."""
    pick = random.Random(23)
    for name, began, ended in (("Early", "06:00", "14:00"), ("Late", "14:00", "22:00")):
        set_hours(db, name, "Mon to Fri", began, ended)
    for year in range(today.year - 1, today.year + 2):
        for name, month, number in (("Christmas", 12, 25), ("New Year", 1, 1)):
            if -230 <= (date(year, month, number) - today).days <= 370:
                set_closed(db, f"{name} {year}", date(year, month, number).isoformat())
    off = {row["first"] for row in rows(db, "SELECT first FROM closed")}
    for machine, (rate, _, _) in FLOOR.items():
        db.execute("UPDATE machines SET rate=? WHERE id=?", (rate * 100, machine))
    ids = {}
    for product, route in ROUTES.items():
        for place, (name, machine, setup, each) in enumerate(route, 1):
            ids[product, place] = set_step(db, product, name, machine, each, setup, place)["id"]
    # What goes in later than at the first step. For everything else, the first one takes it.
    for product, material, place in ((1, 4, 2), (1, 5, 2), (1, 7, 2), (2, 1, 3), (2, 13, 3), (2, 7, 3), (3, 14, 2), (3, 7, 2), (4, 5, 2), (4, 7, 2), (5, 9, 2), (5, 7, 2), (6, 11, 2), (6, 12, 2), (7, 13, 2), (10, 6, 2), (10, 7, 2), (12, 14, 2), (12, 7, 2)):
        db.execute("UPDATE recipes SET step=? WHERE product=? AND material=?", (ids[product, place], product, material))
    # Of all but the titanium there is enough for the open work, so that one late delivery and one stopped machine tell the story.
    db.execute("""UPDATE materials SET stock=max(stock, (SELECT sum(r.quantity*(j.quantity-j.good)) FROM jobs j JOIN recipes r ON r.product=j.product WHERE r.material=materials.id AND j.finished IS NULL) + 5)
        WHERE id!=2 AND id IN (SELECT r.material FROM jobs j JOIN recipes r ON r.product=j.product)""")
    ring = add_measure(db, 11, "Mill the ring", "Ring diameter", "mm", 299.95, 300.05)["id"]
    seat = add_measure(db, 2, "Mill the housing", "Bearing seat", "mm", 39.985, 40.015)["id"]
    coil = add_measure(db, 7, "Cure the winding", "Winding resistance", "ohm", 11.4, 12.6)["id"]
    gauges = {(11, 1): (ring, 300.0, 0.010), (2, 2): (seat, 40.0, 0.0033), (7, 2): (coil, 12.05, 0.19)}

    # Time counts in working minutes from the first day on, so that no step runs while the company is closed.
    now = datetime.now().replace(second=0, microsecond=0)
    days = [d for d in (today - timedelta(days=n) for n in range(230, -1, -1)) if d.isoweekday() < 6 and d.isoformat() not in off]
    begin, long = 6 * 60, 16 * 60

    def at(minute):
        day, rest = divmod(minute, long)
        return datetime.combine(days[day], time()) + timedelta(minutes=begin + rest)

    def index(moment_):
        done = sum(d < moment_.date() for d in days) * long
        return done + (max(0, min(long, moment_.hour * 60 + moment_.minute - begin)) if moment_.date() in days else 0)

    present, busy, stood = index(now), {m: [] for m in FLOOR}, []

    def latest(machine, before_, length):
        """The last free stretch of a machine that ends before a moment."""
        end = before_
        for start, stop in sorted(busy[machine], reverse=True):
            if end - length >= stop:
                break
            end = min(end, start)
        return end - length

    def book(product, place, machine, before_, passed, scrap, rework, job=None):
        """One run, placed as late as it can be, with its stops, faults and readings. Returns when it began."""
        step, (_, pace, reasons) = ROUTES[product][place - 1], FLOOR[machine]
        hot = machine == 2 and before_ > present - HOT * long * 5 // 7
        pieces = passed + scrap
        work = max(3, round(step[3] * pieces * pace * pick.lognormvariate(0, 0.1)))
        setup = max(2, round(step[2] * pick.uniform(0.8, 1.5)))
        lost = [(pick.choice(("Spindle too hot", "Spindle too hot", "Tool change")) if hot else pick.choice(reasons), pick.randint(8, 95 if hot else 55)) for _ in range(2 if hot and work > 200 else 1) if pick.random() < (0.75 if hot else 0.04 + min(0.4, work / 2500))]
        length = work + setup + sum(minutes_ for _, minutes_ in lost)
        began = latest(machine, before_, length)
        if began < 0:
            return None
        busy[machine].append((began, began + length))
        ident = db.execute("INSERT INTO runs(step,job,machine,began,ended,setup,good,rework,scrap) VALUES(?,?,?,?,?,?,?,?,?)", (ids[product, place], job, machine, at(began).isoformat(timespec="minutes"),
                           at(began + length - 1).isoformat(timespec="minutes"), setup, passed - rework, rework, scrap)).lastrowid
        gone = setup
        for n, (reason, minutes_) in enumerate(lost):
            gone += work // (len(lost) + 1)
            stood.append((machine, reason, at(began + gone), minutes_))
            gone += minutes_
        for count, outcome in ((rework, "rework"), (scrap, "scrap")):
            if count:
                kind = "Ring too wide" if hot and product == 11 else WRONG[machine] if pick.random() < 0.85 else "Handling damage"
                db.execute("INSERT INTO faults(day,kind,product,run,step,pieces,outcome) VALUES(?,?,?,?,?,?,?)", (at(began + length - 1).date().isoformat(), kind, product, ident, ids[product, place], count, outcome))
        if (product, place) in gauges:
            gauge, middle, spread = gauges[product, place]
            for n in range(min(4, 1 + pieces)):
                off = 0.022 if hot and gauge == ring else 0
                found = [round(pick.gauss(middle + off, spread), 4 if gauge != coil else 2) for _ in range(3)]
                db.execute("INSERT INTO readings(measure,at,machine,found) VALUES(?,?,?,?)", (gauge, at(began + setup + (length - setup) * (n + 1) // 6).isoformat(timespec="minutes"), machine, json.dumps(found)))
        return began

    def lot(product, amount, before_, job=None, upto=None):
        """All steps of one lot, from the last one back. Returns how many pieces were thrown away on the way."""
        need = amount
        for place in range(upto or len(ROUTES[product]), 0, -1):
            machine = ROUTES[product][place - 1][1]
            if machine in (1, 2) and pick.random() < 0.4:
                machine = 3 - machine
            hot = machine == 2 and before_ > present - HOT * long * 5 // 7
            scrap = sum(pick.random() < (0.3 if hot else 0.012) for _ in range(need))
            rework = sum(pick.random() < (0.22 if hot else 0.025) for _ in range(need))
            began = book(product, place, machine, before_, need, scrap, min(rework, need), job)
            if began is None:
                break
            need, before_ = need + scrap, began
        return need - amount

    # What stands on the machines now: the step that runs, and how many pieces have been through each step so far.
    begins = {}
    for job, product, machine, place, _, _ in STANDS:
        begins[job] = present - min(pick.randint(35, 170), present % long or long)
        busy[machine].append((begins[job], present))
        db.execute("INSERT INTO runs(step,job,machine,began) VALUES(?,?,?,?)", (ids[product, place], job, machine, at(begins[job]).isoformat(timespec="minutes")))
    for job, product, _, _, passed, scrapped in STANDS:
        end = begins[job] - 5
        for n in range(len(passed), 0, -1):
            on, rest, lost = ROUTES[product][n - 1][1], passed[n - 1], scrapped[n - 1]
            while rest > 0:  # In lots of a day's work or so.
                part = min(rest, max(1, 600 // ROUTES[product][n - 1][3]))
                began = book(product, n, on, end, part, lost, sum(pick.random() < 0.03 for _ in range(part)), job)
                rest, lost = rest - part, 0
                if began is None:
                    break
    for ident, product, day_, good in db.execute("SELECT id, product, day, good FROM made WHERE job IS NULL ORDER BY day DESC, id DESC").fetchall():
        db.execute("UPDATE made SET scrap=? WHERE id=?", (lot(product, good, min(index(datetime.combine(date.fromisoformat(day_), time(21, 0))), present - 200)), ident))
    if new:  # What the open work orders have given so far.
        db.execute("""INSERT INTO made(job,product,day,good,scrap) SELECT r.job, s.product, substr(r.ended,1,10) at,
            sum(CASE WHEN s.place=(SELECT max(place) FROM steps l WHERE l.product=s.product AND l.gone='') THEN r.good+r.rework ELSE 0 END) good, sum(r.scrap) scrap
            FROM runs r JOIN steps s ON s.id=r.step WHERE r.job IS NOT NULL AND r.ended IS NOT NULL GROUP BY r.job, at HAVING good+scrap>0 ORDER BY at""")
    if new:  # A company that was set up earlier keeps the stops that it has.
        db.execute("DELETE FROM stops WHERE ended IS NOT NULL")
    for machine, reason, began, minutes_ in sorted(stood, key=lambda s: s[2]):
        db.execute("INSERT INTO stops(machine,reason,began,ended) VALUES(?,?,?,?)", (machine, reason, began.isoformat(timespec="minutes"), min(began + timedelta(minutes=minutes_), now - timedelta(minutes=60)).isoformat(timespec="minutes")))
    for product, kind, pieces, cost, ago in ((3, "Failed its test", 1, 2450, 71), (6, "Layer came loose", 2, 6100, 48), (11, "Ring too wide", 1, 9800, 9)):
        db.execute("INSERT INTO faults(day,kind,product,pieces,outcome,cost) VALUES(?,?,?,?,'customer',?)", ((today - timedelta(days=ago)).isoformat(), kind, product, pieces, cost * 100))
