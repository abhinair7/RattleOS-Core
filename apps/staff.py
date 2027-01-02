"""The people of a company: their pay and hours, leave and holidays.

It is a file of its own. The company’s other records don’t point to it, no query reads it, and only the HR department opens it, so a model that
helps with orders can’t come across anybody’s pay. What is worked out here is arithmetic and calendar rules, with no model.

Pay is before tax. Hours over 40 in a workweek count one and a half times, as the federal rule in the United States says (29 U.S.C. 207).
State rules, such as daily overtime in California, and what is withheld are left to whoever runs the payroll.
"""

from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
import json
import re
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, team TEXT NOT NULL, role TEXT NOT NULL,
    started TEXT NOT NULL, ended TEXT, paid TEXT NOT NULL CHECK(paid IN ('hourly','yearly')), pay INTEGER NOT NULL CHECK(pay > 0), days INTEGER NOT NULL CHECK(days BETWEEN 0 AND 365));
CREATE TABLE IF NOT EXISTS hours(person INTEGER NOT NULL REFERENCES people, day TEXT NOT NULL, minutes INTEGER NOT NULL CHECK(minutes BETWEEN 0 AND 1440), PRIMARY KEY(person, day));
CREATE TABLE IF NOT EXISTS leave(id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES people, kind TEXT NOT NULL CHECK(kind IN ('vacation','sick','unpaid')),
    first TEXT NOT NULL, last TEXT NOT NULL CHECK(last >= first), state TEXT NOT NULL CHECK(state IN ('asked','approved','declined')));
CREATE TABLE IF NOT EXISTS holidays(day TEXT PRIMARY KEY, name TEXT NOT NULL, closed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, at TEXT NOT NULL, what TEXT NOT NULL);
"""
USUAL = {"holidays": "US", "period": 14, "payday": "", "week": 0}  # The country of the holidays, days in a pay period, one payday, and the weekday on which a workweek starts.
FULL = 8 * 60  # Minutes in a paid day off.
MOST = 40 * 60


def nth(year, month, weekday, n):
    """The n-th weekday of a month, and the last one for -1."""
    if n < 0:
        end = date(year + month // 12, month % 12 + 1, 1) - timedelta(1)
        return end - timedelta((end.weekday() - weekday) % 7)
    first = date(year, month, 1)
    return first + timedelta((weekday - first.weekday()) % 7 + 7 * (n - 1))


def federal(year):
    """The holidays of 5 U.S.C. 6103: [(the day it is kept, name)]. One on a Saturday is kept on Friday, and one on a Sunday on Monday."""
    days = [(date(year, 1, 1), "New Year’s Day"), (nth(year, 1, 0, 3), "Martin Luther King Jr. Day"), (nth(year, 2, 0, 3), "Presidents’ Day"), (nth(year, 5, 0, -1), "Memorial Day"),
            (date(year, 6, 19), "Juneteenth"), (date(year, 7, 4), "Independence Day"), (nth(year, 9, 0, 1), "Labor Day"), (nth(year, 10, 0, 2), "Columbus Day"),
            (date(year, 11, 11), "Veterans Day"), (nth(year, 11, 3, 4), "Thanksgiving"), (date(year, 12, 25), "Christmas Day")]
    return [(d + timedelta({5: -1, 6: 1}.get(d.weekday(), 0)), name) for d, name in days]


def day_of(value, what="day"):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValueError(f"Give the {what} as a date, such as 2027-03-15.") from None


def said(d, today):
    return f"{d:%A}, {d:%B} {d.day}" + (f", {d.year}" if d.year != today.year else "")


def days(n):
    return "1 day" if n == 1 else f"{n:g} days"


class Staff:
    def __init__(self, file, today=date.today):
        self.file, self.today = file, today

    def open(self):
        new = not self.file.exists()
        db = sqlite3.connect(self.file, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if new:
            db.executescript(SCHEMA)
            self.file.chmod(0o600)
        return closing(db)

    def settings(self, db):
        return {**USUAL, **{r["name"]: json.loads(r["value"]) for r in db.execute("SELECT name, value FROM settings")}}

    # What is there
    def people(self, db, day=None):
        day = str(day or self.today())
        return [dict(r) for r in db.execute("SELECT * FROM people WHERE started <= ? AND (ended IS NULL OR ended >= ?) ORDER BY team, name", (day, day))]

    def closed(self, db, first, last):
        """The days on which the company is closed: {day: name}. What a person wrote down goes before the calendar."""
        out = {d: name for y in range(first.year - 1, last.year + 2) for d, name in (federal(y) if self.settings(db)["holidays"] == "US" else ())}
        for r in db.execute("SELECT day, name, closed FROM holidays"):
            out[date.fromisoformat(r["day"])] = r["name"] if r["closed"] else None
        return {d: n for d, n in sorted(out.items()) if n and first <= d <= last}

    def working(self, db, first, last):
        shut = self.closed(db, first, last)
        return [d for n in range((last - first).days + 1) if (d := first + timedelta(n)).weekday() < 5 and d not in shut]

    def leaves(self, db, first=None, last=None, states=("asked", "approved")):
        rows = db.execute(f"SELECT l.*, p.name, p.team FROM leave l JOIN people p ON p.id = l.person WHERE state IN ({','.join('?' * len(states))}) ORDER BY first, p.name", states)
        return [dict(r) for r in rows if (not last or r["first"] <= str(last)) and (not first or r["last"] >= str(first))]

    def left(self, db, person, year):
        """Vacation days: what somebody gets in a year, what is taken or approved, and what is left. In the first year it counts from the start."""
        started = date.fromisoformat(person["started"])
        gets = person["days"] if started.year < year else 0 if started.year > year else round(person["days"] * (13 - started.month - (started.day > 15)) / 12 * 2) / 2
        first, last = date(year, 1, 1), date(year, 12, 31)
        used = sum(len(self.working(db, max(first, date.fromisoformat(r["first"])), min(last, date.fromisoformat(r["last"])))) for r in self.leaves(db, first, last, ("approved",)) if r["person"] == person["id"] and r["kind"] == "vacation")
        return {"gets": gets, "used": used, "left": gets - used}

    def period(self, db, day=None):
        """The pay period that is paid next: its first and last day, and its payday. It ends with the last whole workweek at least four days
        before the payday, since hours over 40 are counted by the week and a week must not be cut in two."""
        s, day = self.settings(db), day or self.today()
        known = date.fromisoformat(s["payday"]) if s["payday"] else date(2026, 1, 9)
        pay = known + timedelta(-(-(day - known).days // s["period"]) * s["period"])
        last = pay - timedelta(4)
        last -= timedelta((last.weekday() - s["week"] + 1) % 7)
        return last - timedelta(s["period"] - 1), last, pay

    def payroll(self, db, day=None):
        """What everybody earns in the period that is paid next, before tax, and how that comes about."""
        s, (first, last, pay) = self.settings(db), self.period(db, day)
        shut, out = self.closed(db, first, last), []
        for p in [dict(r) for r in db.execute("SELECT * FROM people WHERE started <= ? AND (ended IS NULL OR ended >= ?) ORDER BY team, name", (str(last), str(first)))]:
            row = {"id": p["id"], "name": p["name"], "team": p["team"], "paid": p["paid"], "rate": p["pay"], "minutes": 0, "over": 0, "off": 0}
            if p["paid"] == "yearly":
                all_, mine = ([d for n in range(s["period"]) if (d := first + timedelta(n)).weekday() < 5 and str(d) >= since and str(d) <= until] for since, until in ((str(first), str(last)), (p["started"], p["ended"] or str(last))))
                gross = (p["pay"] * s["period"] * len(mine) * 2 + 364 * len(all_)) // (728 * len(all_))  # 52 weeks in a year, to the nearest cent. Who starts or leaves in between gets their part.
            else:
                weeks = defaultdict(int)
                for r in db.execute("SELECT day, minutes FROM hours WHERE person=? AND day BETWEEN ? AND ?", (p["id"], str(first), str(last))):
                    d = date.fromisoformat(r["day"])
                    weeks[d - timedelta((d.weekday() - s["week"]) % 7)] += r["minutes"]
                over = sum(max(0, m - MOST) for m in weeks.values())
                off = [d for r in self.leaves(db, first, last, ("approved",)) if r["person"] == p["id"] and r["kind"] != "unpaid" for d in self.working(db, max(first, date.fromisoformat(r["first"])), min(last, date.fromisoformat(r["last"])))]
                row |= {"minutes": sum(weeks.values()), "over": over, "off": FULL * (len(set(off)) + sum(d.weekday() < 5 for d in shut))}
                gross = (p["pay"] * (2 * (row["minutes"] + row["off"]) + over) + 60) // 120  # The half on top for hours over 40.
            out.append({**row, "gross": gross})
        return {"first": first, "last": last, "pay": pay, "rows": out, "total": sum(r["gross"] for r in out), "running": last >= (day or self.today())}

    # What can be done. A person does it. No model has a way to it.
    def do(self, body):
        what, today = body.get("what"), str(self.today())
        with self.open() as db, db:
            if what == "person":
                name, team, role = (" ".join(str(body.get(k) or "").split())[:80] for k in ("name", "team", "role"))
                if not name or not team:
                    raise ValueError("Give a name and a team.")
                try:
                    pay, off = round(float(str(body.get("pay")).replace(",", "")) * 100), int(body.get("days") or 0)
                    db.execute("INSERT INTO people(name, team, role, started, paid, pay, days) VALUES(?,?,?,?,?,?,?)", (name, team, role, str(day_of(body.get("started") or today, "first day")), body.get("paid"), pay, off))
                except sqlite3.IntegrityError:
                    raise ValueError(f"There is already somebody called {name}, or the pay or the days off don’t make sense.") from None
                except (TypeError, ValueError, OverflowError) as e:
                    raise ValueError(str(e) if "date" in str(e) else "Give the pay and the days off as numbers.") from None
                done = f"{name} is in the {team} team."
            elif what == "left":
                p = self.one(db, body.get("id"))
                db.execute("UPDATE people SET ended=? WHERE id=?", (str(day_of(body.get("day") or today, "last day")), p["id"]))
                done = f"{p['name']}’s last day is written down."
            elif what == "leave":
                p, first, last = self.one(db, body.get("id")), day_of(body.get("first"), "first day"), day_of(body.get("last") or body.get("first"), "last day")
                if last < first or (last - first).days > 366 or body.get("kind", "vacation") not in ("vacation", "sick", "unpaid"):
                    raise ValueError("The last day has to come after the first, and within a year.")
                if any(r["person"] == p["id"] for r in self.leaves(db, first, last)):
                    raise ValueError(f"{p['name']} already has leave in these days.")
                db.execute("INSERT INTO leave(person, kind, first, last, state) VALUES(?,?,?,?,'asked')", (p["id"], body.get("kind", "vacation"), str(first), str(last)))
                done = f"The request of {p['name']} is written down. It counts once you approve it."
            elif what in ("approved", "declined", "asked"):
                r = db.execute("SELECT l.*, p.name FROM leave l JOIN people p ON p.id = l.person WHERE l.id=?", (body.get("id"),)).fetchone()
                if not r:
                    raise ValueError("That request is gone.")
                db.execute("UPDATE leave SET state=? WHERE id=?", (what, r["id"]))
                done = f"The leave of {r['name']} is {'open again' if what == 'asked' else what}."
            elif what == "hours":
                p, day = self.one(db, body.get("id")), day_of(body.get("day") or today)
                try:
                    minutes = round(float(body.get("hours")) * 60)
                    db.execute("INSERT INTO hours VALUES(?,?,?) ON CONFLICT DO UPDATE SET minutes=excluded.minutes", (p["id"], str(day), minutes))
                except (TypeError, ValueError, OverflowError, sqlite3.IntegrityError):
                    raise ValueError("Give the hours of one day, such as 7.5.") from None
                done = f"{p['name']} worked {minutes / 60:g} hours on {said(day, self.today())}."
            elif what == "holiday":
                day, name = day_of(body.get("day")), " ".join(str(body.get("name") or "").split())[:80] or "Closed"
                db.execute("INSERT INTO holidays VALUES(?,?,?) ON CONFLICT DO UPDATE SET name=excluded.name, closed=excluded.closed", (str(day), name, body.get("open") is not True))
                done = f"{said(day, self.today())} is {'a working day' if body.get('open') is True else f'a holiday: {name}'}."
            else:
                raise ValueError("Unknown action")
            db.execute("INSERT INTO log(at, what) VALUES(?,?)", (today, done))
        return {"done": done}

    def one(self, db, id_):
        r = db.execute("SELECT * FROM people WHERE id=?", (id_,)).fetchone()
        if not r:
            raise ValueError("Nobody with that number works here.")
        return dict(r)

    def sample(self):
        """Made-up people for the made-up company, with a few weeks of hours and leave around today."""
        today, monday = self.today(), self.today() - timedelta(self.today().weekday())
        crew = (("Ana Ruiz", "Production", "Machinist", "hourly", 3400), ("Ben Okafor", "Production", "Machinist", "hourly", 3150), ("Chloe Martin", "Production", "Assembly", "hourly", 2700), ("Dev Shah", "Production", "Assembly", "hourly", 2650),
                ("Elif Kaya", "Production", "Shift lead", "yearly", 7800000), ("Tom Becker", "Purchasing", "Buyer", "yearly", 7150000), ("Mina Park", "Sales", "Account manager", "yearly", 8320000), ("Luis Ortega", "Sales", "Account manager", "yearly", 7930000),
                ("Grace Lin", "Finance", "Accountant", "yearly", 8450000), ("Noor Haddad", "HR", "People partner", "yearly", 8060000))
        with self.open() as db, db:
            if db.execute("SELECT 1 FROM people").fetchone():
                return
            for n, (name, team, role, paid, pay) in enumerate(crew):
                db.execute("INSERT INTO people(id, name, team, role, started, paid, pay, days) VALUES(?,?,?,?,?,?,?,?)", (n + 1, name, team, role, str(date(today.year - 1 - n % 5, 1 + n % 12, 4)), paid, pay, 15 + n % 3 * 5))
                for back in range(1, 36) if paid == "hourly" else ():
                    d = monday + timedelta(4 - back)
                    if d < today and d.weekday() < 5 and d not in self.closed(db, d, d) and not (n == 1 and d in (monday - timedelta(7), monday - timedelta(6))):
                        db.execute("INSERT OR IGNORE INTO hours VALUES(?,?,?)", (n + 1, str(d), FULL + (90 if n == 0 and d.weekday() < 2 else 0)))
            for person, kind, first, length, state in ((6, "vacation", 7, 4, "approved"), (3, "vacation", 14, 4, "asked"), (8, "vacation", 21, 2, "asked"), (2, "sick", -7, 1, "approved")):
                db.execute("INSERT INTO leave(person, kind, first, last, state) VALUES(?,?,?,?,?)", (person, kind, str(monday + timedelta(first)), str(monday + timedelta(first + length)), state))

    # What Hestipuff says, in words
    def span(self, text):
        """The days that a question is about, and how they are called."""
        t, monday = self.today(), self.today() - timedelta(self.today().weekday())
        month = next((n for n in range(1, 13) if re.search(rf"\b{date(2000, n, 1):%B}\b".lower() if n != 5 else r"\bin may\b", text)), None)
        if month and (n := re.search(rf"\b{date(2000, month, 1):%B} (\d{{1,2}})\b(?:,? (\d{{4}}))?".lower(), text)) and not re.search(r"\bweek\b", text):
            one = date(int(n[2]) if n[2] else t.year + ((month, int(n[1])) < (t.month, t.day)), month, int(n[1]))
            return one, one, f"on {said(one, t)}"
        start = date(t.year + (t.month == 12), t.month % 12 + 1, 1) if "next month" in text else date(t.year + (month < t.month), month, 1) if month else t.replace(day=1)
        whole = (start, date(start.year + start.month // 12, start.month % 12 + 1, 1) - timedelta(1))
        for words, first, last in (("tomorrow", t + timedelta(1), t + timedelta(1)), ("today", t, t), ("next week", monday + timedelta(7), monday + timedelta(13)), ("this week", monday, monday + timedelta(6)), ("next month", *whole), ("this month", *whole)):
            if words in text:
                return first, last, words
        return (*whole, f"in {start:%B}") if month else (t, t, "today")

    def answer(self, text, money):
        """An answer to a question about people, pay, leave or holidays: what is said, a table, and how it came about. None if it is about
        something else. Two questions in one sentence get two answers, and a part that isn't answered is named."""
        parts = [p.strip(" ,") for p in re.split(r"(?i)[?;]+|,?\s+and\s+(?=(?:who|what|when|how|is|are|did|does|do)\s+\S+\s+\S)", str(text)) if p.strip(" ,.!")]
        found = [(p, self.part(p, money)) for p in parts[:4]] if len(parts) > 1 else [(text, self.part(text, money))]
        said = [a for _, a in found if a]
        if len(found) == 1 or not said:
            return said[0] if said else None
        left = [f"“{p}” isn’t in my file." for p, a in found if not a]
        return {"drawer": said[0]["drawer"], "say": " ".join([*(a["say"] for a in said), *left]), "rows": [r for a in said for r in a["rows"]], "how": " ".join(dict.fromkeys(a["how"] for a in said if a["how"]))}

    def part(self, text, money):
        found = self.looked(text, money)
        if found and found["drawer"] != "holiday":
            with self.open() as db:
                if not self.people(db):  # Nobody on leave and nobody written down are two things.
                    return {"drawer": "person", "say": "Nobody is entered in HR yet, so I can’t say that.", "rows": [], "how": "Add your people in HR first."}
        return found

    def looked(self, text, money):
        q, t = " ".join(str(text).casefold().replace("’", "'").split()), self.today()
        with self.open() as db:
            team = self.people(db)
            named = [p for p in team if p["name"].casefold() in q and re.search(rf"\b{re.escape(p['name'].casefold())}\b", q)] or [p for p in team if p["name"].split()[0].casefold() in q and re.search(rf"\b{re.escape(p['name'].split()[0].casefold())}\b", q)]
            shut = self.closed(db, t, t.replace(year=t.year + 1) if (t.month, t.day) != (2, 29) else t + timedelta(365))
            when = lambda r: said(date.fromisoformat(r["first"]), t) + ("" if r["last"] == r["first"] else f" to {said(date.fromisoformat(r['last']), t)}")  # noqa: E731
            if re.search(r"\b(?:vacation|leave|days? off|time off|pto|holidays?)\b.*\b(?:left|remain\w*|balance)\b|\bleft\b.*\b(?:vacation|leave|days? off|pto)\b|\bbalance\b", q):
                rows = [(p["name"], self.left(db, p, t.year)) for p in named or team]
                one = rows[0][1]
                return {"drawer": "person", "say": f"{rows[0][0]} has {days(one['left'])} of vacation left this year, of {one['gets']:g}." if len(rows) == 1 else "These are the vacation days that are left this year.",
                        "rows": [] if len(rows) == 1 else [(n, f"{days(b['left'])} of {b['gets']:g}") for n, b in rows], "how": "Only working days count. Requests that aren’t approved yet don’t."}
            if re.search(r"\b(?:holidays?|closed|day off)\b", q) and not re.search(r"\bpay\w*|\bwho\b", q):
                hit = next(((d, n) for d, n in shut.items() if any(w in q for w in re.findall(r"[a-z]{5,}", n.casefold()) if w not in ("day", "christmas") or w == "christmas")), None)
                first = hit or next(iter(shut.items()), None)
                if not first:
                    return {"drawer": "holiday", "say": "No holiday is written down for the next twelve months.", "rows": [], "how": ""}
                return {"drawer": "holiday", "say": f"{first[1]} is on {said(first[0], t)}." if hit else f"The next one is {first[1]}, on {said(first[0], t)}.", "rows": [] if hit else [(n, said(d, t)) for d, n in list(shut.items())[1:6]],
                        "how": "These are the federal holidays of the United States, and the days that you wrote down." if self.settings(db)["holidays"] == "US" else "These are the days that you wrote down."}
            if re.search(r"\brequests?\b|\bapprov\w+|\basked for (?:leave|vacation|time off)\b", q):
                asked = self.leaves(db, states=("asked",))
                return {"drawer": "leave", "say": f"{len(asked)} {'request waits' if len(asked) == 1 else 'requests wait'} for your yes or no." if asked else "No request is waiting.", "rows": [(r["name"], when(r) + self.clash(db, r)) for r in asked], "how": "I never approve one myself." if asked else ""}
            if re.search(r"\bwho\b.*\b(?:off|away|out|absent|leave|vacation|sick)\b|\b(?:off|away|out|absent|on leave|on vacation)\b.*\b(?:today|tomorrow|week|month)\b", q) or named and re.search(r"\bwhen\b.*\b(?:off|away|back|leave|vacation)\b", q):
                first, last, words = self.span(q)
                if "sick" in q:  # That is asked about the past, too.
                    ill = [r for r in self.leaves(db, t - timedelta(30), t, ("approved",)) if r["kind"] == "sick"]
                    return {"drawer": "leave", "say": f"{'Nobody was' if not ill else ill[0]['name'] + ' was' if len(ill) == 1 else f'{len(ill)} people were'} sick in the last 30 days.", "rows": [(r["name"], when(r)) for r in ill], "how": ""}
                off = [r for r in self.leaves(db, *((t, None) if named else (first, last)), ("approved",)) if not named or r["name"] in {p["name"] for p in named}]
                whom = named[0]["name"] if named else "Nobody"
                return {"drawer": "leave", "say": (f"{off[0]['name']} is away {when(off[0])}." if len(off) == 1 else f"{len(off)} people are away {words}.") if off else f"{whom} has no leave ahead." if named else f"Nobody is away {words}.", "rows": [(r["name"], when(r)) for r in off] if len(off) > 1 else [], "how": "Only approved leave counts here."}
            if named and re.search(r"\b(?:earn\w*|salary|wages?|paid|pay|makes?|rate|cost)\b", q):
                p = named[0]
                row = next((r for r in self.payroll(db)["rows"] if r["id"] == p["id"]), None)
                return {"drawer": "payroll", "say": f"{p['name']} earns {money(p['pay'])} {'an hour' if p['paid'] == 'hourly' else 'a year'}.", "rows": self.slip(row, money) if row else [], "how": "Before tax, for the pay period that is paid next."}
            if re.search(r"\bpay ?(?:days?|checks?|slips?)\b|\bovertime\b|\bget paid\b|(?:^|\b(?:how (?:much|high)|what|when|show|open|see|run|total|sum|next|our|the)\b[^.?!,]{0,24})\bpay ?roll\b(?! records?)|\b(?:how (?:much|high)|total|sum|what)\b[^.?!,]{0,30}\b(?:wages|salar\w+)\b", q):
                r = self.payroll(db)
                over = [x for x in r["rows"] if x["over"] and (not named or x["id"] in {p["id"] for p in named})]
                if "overtime" in q:
                    return {"drawer": "payroll", "say": f"{' and '.join(x['name'] for x in over)} worked over 40 hours in a week of this pay period." if over else f"{named[0]['name'] + ' didn’t work' if named else 'Nobody worked'} over 40 hours in any week of this pay period.", "rows": [(x["name"], f"{x['over'] / 60:g} hours") for x in over], "how": f"From {said(r['first'], t)} to {said(r['last'], t)}. Hours over 40 in a week count one and a half times."}
                return {"drawer": "payroll", "say": f"The next payday is {said(r['pay'], t)}. It comes to {money(r['total'])}{' so far' if r['running'] else ''}, before tax.", "rows": [(name, money(sum(x["gross"] for x in r["rows"] if x["team"] == name))) for name in dict.fromkeys(x["team"] for x in r["rows"])],
                        "how": f"For the work from {said(r['first'], t)} to {said(r['last'], t)}. What is withheld is worked out by whoever runs your payroll."}
            if re.search(r"\bhow many (?:people|employees|of us)\b|\bhead ?count\b|\bwho (?:works|is) (?:here|in|on)\b|\bemployees\b|\bstaff\b|\bour team\b", q):
                part = [p for p in team if p["team"].casefold() in q] or team
                where = f" in {part[0]['team']}" if len(part) < len(team) else ""
                return {"drawer": "person", "say": f"{len(part)} {'person works' if len(part) == 1 else 'people work'}{where or ' here'}.", "rows": [(p["name"], f"{p['role']}, {p['team']}") for p in part], "how": ""}
        return None

    def clash(self, db, r):
        """Who of the same team is away in the same days, as words to put behind a request."""
        others = sorted({o["name"] for o in self.leaves(db, date.fromisoformat(r["first"]), date.fromisoformat(r["last"])) if o["team"] == r["team"] and o["person"] != r["person"]})
        return f". {' and '.join(others)} of the same team {'is' if len(others) == 1 else 'are'} away too" if others else ""

    @staticmethod
    def slip(row, money):
        hourly = [("Worked", f"{row['minutes'] / 60:g} hours"), ("Of it over 40 in a week", f"{row['over'] / 60:g} hours"), ("Paid days off", f"{row['off'] / 60:g} hours")] if row["paid"] == "hourly" else []
        return [*[x for x in hourly if not x[1].startswith("0 ")], ("This pay period", money(row["gross"]))]

    def files(self, drawer, money):
        """What lies in a drawer: files with a name, a line, more about each, and what can be done with it."""
        t = self.today()
        with self.open() as db:
            if drawer == "person":
                return [{"id": p["id"], "name": p["name"], "line": f"{p['role']}, {p['team']}", "more": [("Here since", said(date.fromisoformat(p["started"]), t)), ("Vacation left this year", f"{days((b := self.left(db, p, t.year))['left'])} of {b['gets']:g}")], "can": ["leave", *(["hours"] if p["paid"] == "hourly" else []), "left"]} for p in self.people(db)]
            if drawer == "leave":
                return [{"id": r["id"], "name": r["name"], "line": f"{r['kind'].capitalize()}, {said(date.fromisoformat(r['first']), t)}, {days(len(self.working(db, date.fromisoformat(r['first']), date.fromisoformat(r['last']))))}", "needs": r["state"] == "asked",
                         "more": [("From", said(date.fromisoformat(r["first"]), t)), ("To", said(date.fromisoformat(r["last"]), t)), ("Stands at", {"asked": "Waits for your decision", "approved": "Approved"}[r["state"]])] + ([("Watch out", c[2:])] if (c := self.clash(db, r)) else []),
                         "can": ["approved", "declined"] if r["state"] == "asked" else ["asked"]} for r in self.leaves(db, first=t - timedelta(30))]
            if drawer == "payroll":
                r = self.payroll(db)
                return [{"id": x["id"], "name": x["name"], "line": f"{x['team']}, {money(x['gross'])}", "more": [("Rate", f"{money(x['rate'])} {'an hour' if x['paid'] == 'hourly' else 'a year'}"), *self.slip(x, money), ("Payday", said(r["pay"], t))], "can": ["hours"] if x["paid"] == "hourly" else []} for x in r["rows"]]
            return [{"id": str(d), "name": n, "line": said(d, t), "more": [("Day", said(d, t))], "can": ["open"]} for d, n in self.closed(db, t, date(t.year + 1, 12, 31)).items()]

    def counts(self):
        """How much lies in each drawer, and what waits there. It says nothing about pay."""
        with self.open() as db:
            asked, off = len(self.leaves(db, states=("asked",))), self.leaves(db, self.today(), self.today(), ("approved",))
            pay = self.period(db)[2]
            return {"person": len(self.people(db)), "leave": len(self.leaves(db, first=self.today())), "asked": asked, "off": [r["name"] for r in off], "pay": pay, "next": next(iter(self.closed(db, self.today(), self.today() + timedelta(400)).items()), None)}

    def told(self, text, money):
        """What the HR model gets to read for one question. Pay is in it only if the question is about it."""
        a = self.answer(text, money)
        with self.open() as db:
            t = self.today()
            lines = [f"Today is {said(t, t)}.", *([f"What the records say: {a['say']} " + "; ".join(f"{k}: {v}" for k, v in a["rows"]) + f" {a['how']}"] if a else []), "People: " + "; ".join(f"{p['name']} ({p['role']}, {p['team']})" for p in self.people(db)[:60]),
                     "Leave ahead: " + ("; ".join(f"{r['name']} {r['first']} to {r['last']}, {r['state']}" for r in self.leaves(db, first=t)[:20]) or "none"), "Holidays ahead: " + "; ".join(f"{n} {d}" for d, n in list(self.closed(db, t, t + timedelta(300)).items())[:6])]
        return "\n".join(lines)
