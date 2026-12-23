"""Decisions that come back to be checked: what was decided, why, and what was expected, beside what came.

What is expected is written down before anybody can know the outcome, together with where the figure would likely go by itself. On the
day of the check, the figure is counted from the records again. A person says what was learned. Nothing here claims that a decision
caused what came after it: other things change as well.
"""

from collections import OrderedDict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from . import figures
from .figures import FIGURES, KINDS
from .records import Refused, day, field, numbered, rows, text, whole

SCHEMA = """
CREATE TABLE decisions(id INTEGER PRIMARY KEY, day TEXT NOT NULL, title TEXT NOT NULL, why TEXT NOT NULL, instead TEXT NOT NULL,
    expects TEXT NOT NULL, figure TEXT NOT NULL, about INTEGER, unit TEXT NOT NULL, before INTEGER, low INTEGER, high INTEGER,
    sure INTEGER NOT NULL CHECK(sure BETWEEN 50 AND 99), usual_low INTEGER, usual_high INTEGER, weeks INTEGER NOT NULL CHECK(weeks BETWEEN 1 AND 104),
    check_on TEXT NOT NULL, verdict TEXT CHECK(verdict IN ('keep','change','drop')), checked TEXT, came INTEGER,
    others INTEGER, as_far INTEGER, learned TEXT NOT NULL);
"""
# A model on another computer reads no decision that names a record that stays here, and no numbers that such a record is part of.
VEIL = """
CREATE TEMP VIEW decisions AS SELECT id, day, title, why, instead, expects, figure, about, unit,
    CASE WHEN secret THEN NULL ELSE before END before, CASE WHEN secret THEN NULL ELSE low END low, CASE WHEN secret THEN NULL ELSE high END high, sure,
    CASE WHEN secret THEN NULL ELSE usual_low END usual_low, CASE WHEN secret THEN NULL ELSE usual_high END usual_high, weeks, check_on, verdict, checked,
    CASE WHEN secret THEN NULL ELSE came END came, CASE WHEN secret THEN NULL ELSE others END others, CASE WHEN secret THEN NULL ELSE as_far END as_far, learned
    FROM (SELECT d.*, EXISTS(SELECT 1 FROM main.kept) secret FROM main.decisions d) d
    WHERE NOT EXISTS (SELECT 1 FROM main.kept k WHERE d.about=k.record AND (k.kind='customer' AND d.figure IN ('ordered','invoiced','received','wait') OR k.kind='supplier' AND d.figure IN ('on_time','rejected','spent')))
    AND NOT EXISTS (SELECT 1 FROM main.kept k JOIN (SELECT 'customer' kind, id, name FROM main.customers UNION ALL SELECT 'supplier', id, name FROM main.suppliers) r ON r.kind=k.kind AND r.id=k.record
        WHERE instr(lower(d.title || ' ' || d.why || ' ' || d.instead || ' ' || d.expects || ' ' || d.learned), lower(r.name)));
"""
VERDICTS = OrderedDict(keep="Keep it", change="Change it", drop="Drop it")


def typed(value, kind, what):
    """A number as a person writes it, in the unit in which it is kept."""
    if value is None or value == "":
        return None
    try:
        said = Decimal(str(value).strip().rstrip("%").replace(",", "") if isinstance(value, str) else str(value))
    except InvalidOperation:
        raise Refused(f"{what} has to be a number.") from None
    if isinstance(value, bool) or not said.is_finite() or not 0 <= said <= 10**9:
        raise Refused(f"{what} has to be a number from 0 up.")
    if kind == "percent" and said > 100:
        raise Refused(f"{what} is a share, so it goes up to 100%.")
    return int(round(said * KINDS[kind][1]))


def kind_of(row):
    return FIGURES[row["figure"]].kind if row["figure"] else "own"


def plain(row, key):
    return None if row[key] is None else row[key] / KINDS[kind_of(row)][2]


def written(value, kind, currency, unit=""):
    """A kept number for a person."""
    if value is None:
        return "Not known"
    if kind == "money":
        return f"{value / 100:,.2f} {currency} a week"
    if kind == "minutes":
        return f"{value // 60} h {value % 60:02} min a week"
    if kind == "percent":
        return f"{value / 100:.1f}%"
    said = f"{value / 100:,.2f}".rstrip("0").rstrip(".")
    return said + {"count": " a week", "days": " days"}.get(kind, f" {unit}".rstrip())


def stretch(low, high, say):
    return f"From {say(low)} to {say(high)}" if low is not None and high is not None else f"At least {say(low)}" if high is None else f"At most {say(high)}"


def called(db, row):
    """What a decision is measured by, with the one record that it is about."""
    if not row["figure"]:
        return row["unit"] or None
    f = FIGURES[row["figure"]]
    if row["about"] is None:
        return f.name
    name = db.execute(f"SELECT name FROM {f.of}s WHERE id=?", (row["about"],)).fetchone()
    return f"{f.name}, {name[0] if name else 'a record that is gone'}"


# Reading


def decisions(db):
    """Every decision, those that are due for a check first."""
    today, out = date.today(), []
    for row in rows(db, "SELECT * FROM decisions ORDER BY id DESC"):
        kind, started = kind_of(row), date.fromisoformat(row["day"])
        passed = min(row["weeks"], (today - started).days // 7)
        state = "checked" if row["verdict"] else "due" if row["check_on"] <= today.isoformat() else "running"
        so_far = None
        if row["figure"] and state != "checked" and passed:
            so_far = figures.value(row["figure"], figures.weeks(db, row["figure"], row["about"], started + timedelta(days=7 * passed), passed))
        out.append({
            **{k: row[k] for k in ("id", "day", "title", "why", "instead", "expects", "figure", "about", "unit", "sure", "weeks", "check_on", "verdict", "checked", "others", "as_far", "learned")},
            **{k: plain(row, k) for k in ("before", "low", "high", "usual_low", "usual_high", "came")},
            "kind": kind, "called": called(db, row), "state": state, "passed": passed, "so_far": None if so_far is None else so_far / KINDS[kind][2],
            "held": None if row["came"] is None else inside(row["came"], row["low"], row["high"]),
            "moved": None if row["came"] is None or row["usual_low"] is None else "less" if row["came"] < row["usual_low"] else "more" if row["came"] > row["usual_high"] else "as usual",
        })
    order = {"due": 0, "running": 1, "checked": 2}
    return sorted(out, key=lambda d: (order[d["state"]], d["check_on"] if d["state"] != "checked" else "", -d["id"]))


def inside(value, low, high):
    return (low is None or value >= low) and (high is None or value <= high)


def sureness(db):
    """Whether what people were sure of came true as often as they said."""
    done = rows(db, "SELECT sure, low, high, came FROM decisions WHERE came IS NOT NULL AND (low IS NOT NULL OR high IS NOT NULL)")
    return figures.engine({"do": "judge", "checked": done})["sureness"]


def follow_figure(db, figure, about=None, weeks=4):
    """How one figure went week by week, and where it will likely be if nothing changes."""
    f = figures.known(figure)
    who, name = figures.about(db, figure, about)
    long = whole(weeks, "Weeks", 1)
    said, scale = figures.usual(db, figure, who, long), KINDS[f.kind][2]
    start = date.today() - timedelta(days=7 * len(said["past"]))
    return {"figure": figure, "name": f.name, "about": name, "kind": f.kind, "better": f.better, "weeks": long, **{k: None if said[k] is None else said[k] / scale for k in ("now", "low", "high")},
            **{k: said[k] for k in ("need", "have", "tried", "held")},
            "past": [{"from": (start + timedelta(days=7 * i)).isoformat(), "value": None if (v := figures.value(figure, [w])) is None else v / scale} for i, w in enumerate(said["past"])][-26:]}


# Changing


def prepared(db, title, why, weeks, instead="", expects="", figure="", about=None, low=None, high=None, unit="", sure=80):
    """A decision as it will be kept. Everything that can be wrong with it is said here."""
    title, why = text(title, "What was decided", 160), text(why, "Why", 1000)
    long = whole(weeks, "Weeks until the check", 1)
    if long > 104:
        raise Refused("A decision is checked after 1 to 104 weeks.")
    row = {"title": title, "why": why, "weeks": long, "instead": text(instead, "What else was possible", 1000, False), "expects": text(expects, "What is expected", 500, False),
           "figure": text(figure, "The figure", 40, False), "unit": text(unit, "What is counted", 60, False), "about": None, "before": None, "usual_low": None, "usual_high": None,
           "sure": whole(80 if sure in (None, "") else sure, "How sure", 50), "day": date.today().isoformat(), "check_on": (date.today() + timedelta(days=7 * long)).isoformat()}
    if row["sure"] > 99:
        raise Refused("How sure goes from 50 to 99 of 100. Nobody is sure of everything.")
    if row["figure"]:
        figures.known(row["figure"])
        row["about"] = figures.about(db, row["figure"], about)[0]
        row["unit"] = ""
        past = figures.usual(db, row["figure"], row["about"], long)
        row.update(before=past["now"], usual_low=past["low"], usual_high=past["high"])
    elif about not in (None, ""):
        raise Refused("Say which figure it is about.")
    kind = kind_of(row)
    row.update(low=typed(low, kind, "The lowest value"), high=typed(high, kind, "The highest value"))
    if row["low"] is not None and row["high"] is not None and row["low"] > row["high"]:
        raise Refused("The lowest value is above the highest.")
    measured = row["low"] is not None or row["high"] is not None
    if measured and not (row["figure"] or row["unit"]):
        raise Refused("Say what the numbers count.")
    if not measured and (row["figure"] or row["unit"]):
        raise Refused("Say what you expect: at least how much, at most how much, or both.")
    if not measured and not row["expects"]:
        raise Refused("Say what you expect to come of it, in numbers or in words.")
    return row


def write_decision(db, **given):
    row = prepared(db, **given)
    ident = db.execute(f"INSERT INTO decisions({','.join(row)},learned) VALUES({','.join('?' * len(row))},'')", list(row.values())).lastrowid
    return {"done": f"Wrote the decision down. It comes back on {row['check_on']}.", "id": ident}


def outcome(db, decision, verdict, learned="", came=None):
    row = numbered(db, "decisions", decision, "Decision")
    if row["verdict"]:
        raise Refused(f"This was checked on {row['checked']}.")
    if verdict not in VERDICTS:
        raise Refused("Say what happens with it now: keep, change or drop.")
    early, kind = row["check_on"] > date.today().isoformat(), kind_of(row)
    if early and verdict != "drop":
        raise Refused(f"It is checked on {row['check_on']}, as you set. Until then you can only drop it.")
    new = {"verdict": verdict, "checked": date.today().isoformat(), "learned": text(learned, "What was learned", 1000, False), "came": None, "others": None, "as_far": None}
    if early:  # The time wasn't up, so what came says nothing about what was expected.
        return row, new
    started, until = date.fromisoformat(row["day"]), date.fromisoformat(row["check_on"])
    if row["figure"]:
        def moved(who):
            after = figures.value(row["figure"], figures.weeks(db, row["figure"], who, until, row["weeks"]))
            first = figures.value(row["figure"], figures.weeks(db, row["figure"], who, started, row["weeks"]))
            return after, None if after is None or first is None else after - first
        new["came"], mine = moved(row["about"])
        if row["about"] is not None and mine is not None:  # Others of its kind went through the same weeks without this decision.
            others = [m for ident, in db.execute(f"SELECT id FROM {FIGURES[row['figure']].of}s WHERE id!=?", (row["about"],)) if (m := moved(ident)[1]) is not None]
            said = figures.engine({"do": "judge", "moved": mine, "others": others})
            new.update(others=said["others"], as_far=said["as_far"])
    elif row["low"] is not None or row["high"] is not None:
        new["came"] = typed(came, kind, "What came")
        if new["came"] is None:
            raise Refused(f"Say how much came{': ' + row['unit'] if row['unit'] else ''}.")
    return row, new


def check_decision(db, **given):
    row, new = outcome(db, **given)
    db.execute(f"UPDATE decisions SET {','.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), row["id"]))
    return {"done": f"{row['title']}: {VERDICTS[new['verdict']].lower()}.", "id": row["id"]}


NAMES = ", ".join(f"{k} ({f.name.lower()})" for k, f in FIGURES.items())
OPERATIONS = {
    "decisions": (decisions, False, "Read decisions", "What was decided, why, what was expected and what came of it.", {}, []),
    "follow_figure": (follow_figure, False, "Follow a figure", "How a figure of the company went week by week, and where it will likely be if nothing changes.",
                      {"figure": field("string", NAMES), "about": field("string", "One customer, product, machine or supplier, if not all of them"), "weeks": field("integer", "Weeks ahead, 4 if left out")}, ["figure"]),
    "write_decision": (write_decision, True, "Write down a decision", "Keep what was decided, why and what is expected, and check it after some weeks.",
                       {"title": field("string", "What was decided"), "why": field("string", "The reason"), "weeks": field("integer", "Weeks until it is checked"), "instead": field("string", "What else was possible"),
                        "expects": field("string", "What is expected, in words"), "figure": field("string", NAMES), "about": field("string", "One customer, product, machine or supplier"),
                        "low": field("number", "The lowest value expected: a percentage, hours a week for time lost, otherwise an amount a week"), "high": field("number", "The highest value expected"),
                        "unit": field("string", "What the numbers count, if it isn't one of the figures"), "sure": field("integer", "How sure, from 50 to 99 of 100. 80 if left out")}, ["title", "why", "weeks"]),
    "check_decision": (check_decision, True, "Check a decision", "Put what came beside what was expected, and say what happens now.",
                       {"decision": field("integer", "The decision's number"), "verdict": field("string", "What happens now", enum=list(VERDICTS)), "learned": field("string", "What was learned"),
                        "came": field("number", "What came, if RattleOS doesn't count it itself")}, ["decision", "verdict"]),
}
LINES = {
    "write_decision": {"title": "Decision", "why": "Why", "weeks": "Checked on", "instead": "What else was possible", "expects": "Expected in words", "figure": "Measured by", "about": "Measured by", "low": "Expected", "high": "Expected", "unit": "Measured by", "sure": "How sure"},
    "check_decision": {"decision": "Decision", "verdict": "What happens now", "learned": "What was learned", "came": "What came"},
}


def details(db, name, arguments, show, currency):
    if name == "write_decision":
        row = prepared(db, **arguments)
        say = lambda v: written(v, kind_of(row), currency)  # noqa: E731
        show("Decision", row["title"])
        show("Why", row["why"])
        for key, label in (("instead", "What else was possible"), ("expects", "Expected in words")):
            if row[key]:
                show(label, row[key])
        if called(db, row):
            show("Measured by", called(db, row))
        if row["figure"]:
            show("Now", say(row["before"]))
            show("If nothing changes", stretch(row["usual_low"], row["usual_high"], say) if row["usual_low"] is not None else "There are too few weeks to say")
        if row["low"] is not None or row["high"] is not None:
            show("Expected", stretch(row["low"], row["high"], say))
            show("How sure", f"{row['sure']} of 100")
        show("Checked on", row["check_on"])
        return {**arguments, **({"about": row["about"]} if row["about"] is not None else {})}
    row, new = outcome(db, **arguments)
    say = lambda v: written(v, kind_of(row), currency, row["unit"])  # noqa: E731
    show("Decision", row["title"])
    if row["low"] is not None or row["high"] is not None:
        show("Expected", stretch(row["low"], row["high"], say))
        show("What came", say(new["came"]) if new["came"] is not None else "The time isn’t up, so nothing is counted")
    elif row["expects"]:
        show("Expected in words", row["expects"])
    show("What happens now", VERDICTS[new["verdict"]])
    if new["learned"]:
        show("What was learned", new["learned"])
    return {**arguments, "decision": row["id"]}


def invent(db, today):
    """Three decisions of the made-up company: one checked, one due today, one still being tried. The numbers come from its records."""
    ago = lambda n: today - timedelta(days=n)  # noqa: E731
    titanium = [r[0] for r in db.execute("SELECT id FROM suppliers WHERE name LIKE '%Titanium%'")]
    for title, why, instead, figure, about, low, high, sure, began, long, verdict, learned in (
        ("Check every delivery on the day it comes", "Bad material was found only on the machine, days later.", "Pay a laboratory to check samples.", "rejected", None, None, 50, 90, ago(56), 4, "keep", "Suppliers answer faster when we write on the same day."),
        ("Promise suppliers a fixed order each month", "They plan their work around larger customers.", "Keep more stock.", "on_time", None, 7500, None, 80, ago(28), 4, None, ""),
        ("Tell Calder Titanium two weeks earlier what we need", "Most of their deliveries come late.", "Buy all titanium elsewhere, at a higher price.", "on_time", titanium[0] if titanium else None, 6000, None, 80, ago(14), 8, None, ""),
    ):
        try:
            past = figures.usual(db, figure, about, long, began)
        except (Refused, OSError):  # An example is no reason to fail when the engine isn't there.
            return
        row = {"day": began.isoformat(), "title": title, "why": why, "instead": instead, "expects": "", "figure": figure, "about": about, "unit": "", "before": past["now"], "low": low, "high": high,
               "sure": sure, "usual_low": past["low"], "usual_high": past["high"], "weeks": long, "check_on": (began + timedelta(days=7 * long)).isoformat(), "learned": ""}
        ident = db.execute(f"INSERT INTO decisions({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values())).lastrowid
        if verdict:
            _, new = outcome(db, ident, verdict, learned)
            new["checked"] = row["check_on"]
            db.execute(f"UPDATE decisions SET {','.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), ident))
