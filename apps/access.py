"""Who may use which system, who asked and who said yes.

The systems here are made up, and nothing outside this computer is touched: giving access writes it down here. Who has to say yes is decided
by the engine (`engine/src/access.rs`), and nothing is given or taken without one. Whoever is at the screen is not checked yet, so a yes
is written down with the name of the person who is to give it.
"""

from contextlib import closing
from datetime import date, datetime
import json
import re
import sqlite3
import subprocess

from .ask import ENGINE

# name: (level, whose work usually has it, whose yes it needs, what else it is called). Without an owner, the yes is yours.
SYSTEMS = {
    "Email": ("everyday", r".", r"(?!)", r"e-?mail account|mail account|mailbox|company e-?mail|e-?mail access|access to (?:the |our |company )?e-?mail"),
    "Shared drive": ("everyday", r".", r"(?!)", r"shared (?:drive|folder)s?|file share"),
    "CRM": ("everyday", r"sales|account manager|service|support", r"sales (?:lead|manager|director)", r"crm|customer system|sales system"),
    "Purchasing": ("everyday", r"buyer|purchasing|procurement", r"accountant|finance|controller", r"purchasing|procurement"),
    "Shop floor": ("everyday", r"machinist|assembly|shift lead|production|maintenance", r"shift lead|production manager", r"shop floor|production system"),
    "Accounting": ("sensitive", r"accountant|finance|controller|bookkeeper|cfo", r"accountant|finance|controller|cfo", r"accounting|accounts system|finance system|ledger"),
    "Payroll": ("sensitive", r"\bhr\b|people partner|payroll", r"\bhr\b|people partner", r"payroll|pay system"),
    "Admin console": ("admin", r"system administrator", r"(?!)", r"admin(?: console| rights| access| panel)?|administrator (?:rights|access)"),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS grants(person TEXT NOT NULL, system TEXT NOT NULL, since TEXT NOT NULL, yes TEXT NOT NULL, PRIMARY KEY(person, system));
CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, what TEXT NOT NULL, person TEXT NOT NULL, role TEXT NOT NULL, systems TEXT NOT NULL,
    why TEXT NOT NULL, approver TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('reason','waiting','done','declined')), asked TEXT NOT NULL, decided TEXT);
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, at TEXT NOT NULL, what TEXT NOT NULL);
"""


def listed(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def usual(system, role):
    return bool(re.search(SYSTEMS[system][1], role, re.I))


class Access:
    def __init__(self, file, people, today=date.today, me=None):
        """`people` are all of the staff file, also those who have left or not yet started. `me` is who is signed in, if that is known."""
        self.file, self.people, self.today, self.me = file, {p["name"]: p for p in people}, today, me

    def open(self):
        new = not self.file.exists()
        db = sqlite3.connect(self.file, timeout=10)
        db.row_factory = sqlite3.Row
        if new:  # Who works here already has what their work usually needs.
            db.executescript(SCHEMA)
            self.file.chmod(0o600)
            db.executemany("INSERT INTO grants VALUES(?,?,?,?)", [(p["name"], s, p["started"], "there from the start") for p in self.people.values() if self.status(p["name"]) == "active"
                                                                  for s, v in SYSTEMS.items() if v[0] != "admin" and usual(s, p["role"])])
            db.commit()
        return closing(db)

    def status(self, name):
        p, day = self.people.get(name), str(self.today())
        return "joining" if not p or p["started"] > day else "left" if p["ended"] and p["ended"] < day else "active"

    def owner(self, system):
        name = next((n for n, p in self.people.items() if self.status(n) == "active" and re.search(SYSTEMS[system][2], p["role"], re.I)), "you")
        return "you" if name == self.me else name

    def has(self, db, name):
        return [r["system"] for r in db.execute("SELECT system FROM grants WHERE person=? ORDER BY rowid", (name,))]

    def verdict(self, db, name, role, system, why):
        case = {"status": self.status(name), "level": SYSTEMS[system][0], "usual": usual(system, role), "has": system in self.has(db, name),
                "own": self.owner(system) == name, "why": bool(why)}
        done = subprocess.run([str(ENGINE), "access"], input=json.dumps(case), capture_output=True, text=True, timeout=20)
        return json.loads(done.stdout or "{}")["verdict"]

    def ask(self, db, what, name, role, systems, why, approver, state="waiting"):
        """A request that already waits is not made twice."""
        db.execute("DELETE FROM requests WHERE state='reason'")  # Only the last question about a reason is still open.
        same = db.execute("SELECT id FROM requests WHERE what=? AND person=? AND systems=? AND state='waiting'", (what, name, json.dumps(systems))).fetchone()
        return same["id"] if same else db.execute("INSERT INTO requests(what,person,role,systems,why,approver,state,asked) VALUES(?,?,?,?,?,?,?,?)",
                                                  (what, name, role, json.dumps(systems), why, approver, state, datetime.now().isoformat(timespec="seconds"))).lastrowid

    def note(self, db, what):
        db.execute("INSERT INTO log(at,what) VALUES(?,?)", (datetime.now().isoformat(timespec="seconds"), what))

    def give(self, db, name, system, why=""):
        role = self.people[name]["role"]
        verdict, approver = self.verdict(db, name, role, system, why), self.owner(system)
        if verdict == "left":
            return f"{name} has left, so nothing is given.", ""
        if verdict == "has":
            return f"{name} already has {system}.", ""
        if verdict == "reason":
            self.ask(db, "give", name, role, [system], "", approver, "reason")
            return f"{system} isn’t usual for {name}’s work. What is it for?", "Answer with “for …” or “because …”."
        if verdict == "another":
            approver = "you"
        ident = self.ask(db, "give", name, role, [system], why, approver)
        when = "when you say so" if approver == "you" else f"once {approver} says yes"
        return f"{name} gets {system} {when}. Then say “approve {ident}”.", "Nobody says yes to their own access, so this one is yours." if verdict == "another" else ""

    def take(self, db, name, system=None):
        """One system, or with none everything, as when somebody leaves."""
        mine = [s for s in self.has(db, name) if not system or s == system]
        if not mine:
            return (f"{name} doesn’t have {system}." if system else f"{name} has no access here."), ""
        ident = self.ask(db, "take", name, self.people[name]["role"] if name in self.people else "", mine, "", "you")
        return f"{listed(mine)} {'is' if len(mine) == 1 else 'are'} taken from {name} when you say so. Then say “approve {ident}”.", ""

    def join(self, db, name, role):
        if self.status(name) == "left":
            return f"{name} has left, so nothing is set up.", ""
        due = [s for s, v in SYSTEMS.items() if v[0] != "admin" and usual(s, role) and s not in self.has(db, name)]
        everyday, guarded = [s for s in due if SYSTEMS[s][0] == "everyday"], [s for s in due if SYSTEMS[s][0] != "everyday"]
        if not due:
            return f"{name} already has what {role.lower()} work needs.", ""
        said, more = "", []
        if everyday:
            ident = self.ask(db, "give", name, role, everyday, "new in the job", "you")
            said = f"{name} gets {listed(everyday)} when you say so. Then say “approve {ident}”."
        for s in guarded:
            approver = self.owner(s)
            approver = "you" if approver == name else approver
            ident = self.ask(db, "give", name, role, [s], "new in the job", approver)
            more.append(f"{s} needs {'your' if approver == 'you' else approver + '’s'} own yes: “approve {ident}”.")
        return (said, " ".join(more)) if said else (more[0], " ".join(more[1:]))

    def decide(self, db, ident, yes):
        r = db.execute("SELECT * FROM requests WHERE id=? AND state='waiting'", (ident,)).fetchone()
        if not r:
            return f"No request {ident} is waiting.", ""
        name, systems, approver = r["person"], json.loads(r["systems"]), r["approver"]
        gone = r["what"] == "give" and self.status(name) == "left"  # It may have changed while the request waited.
        db.execute("UPDATE requests SET state=?, decided=? WHERE id=?", ("done" if yes and not gone else "declined", datetime.now().isoformat(timespec="seconds"), ident))
        by = "" if approver == "you" else f" Written down with {approver}’s yes."
        if not yes:
            self.note(db, f"Request {ident} declined: {name}, {listed(systems)}.")
            return f"Declined. Nothing changed for {name}.", ""
        if r["what"] == "take":
            db.executemany("DELETE FROM grants WHERE person=? AND system=?", [(name, s) for s in systems])
            self.note(db, f"Request {ident}: {listed(systems)} taken from {name}.")
            return f"Done. {name} no longer has {listed(systems)}.", ""
        if gone:
            return f"{name} has left since, so nothing is given.", ""
        db.executemany("INSERT OR IGNORE INTO grants VALUES(?,?,?,?)", [(name, s, str(self.today()), approver) for s in systems])
        self.note(db, f"Request {ident}: {name} given {listed(systems)}, yes from {approver}.")
        return f"Done. {name} has {listed(systems)}.{by}", ""

    def who(self, db, system):
        names = [r["person"] for r in db.execute("SELECT person FROM grants WHERE system=? ORDER BY person", (system,))]
        return (f"{listed(names)} {'has' if len(names) == 1 else 'have'} {system}." if names else f"Nobody has {system}."), ""

    def what(self, db, name):
        mine = self.has(db, name)
        return (f"{name} has {listed(mine)}." if mine else f"{name} has no access here."), ""

    def waiting(self, db):
        rows = [f"{r['id']}: {listed(json.loads(r['systems']))} {'from' if r['what'] == 'take' else 'for'} {r['person']}, waits for {'you' if r['approver'] == 'you' else r['approver']}."
                for r in db.execute("SELECT * FROM requests WHERE state='waiting' ORDER BY id")]
        return (f"{len(rows)} waiting. {rows[0]}" if rows else "Nothing is waiting."), " ".join(rows[1:])
