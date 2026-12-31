"""All AI work in one place, as a control tower keeps it: what is running, what waits for a person, and what is done.

Nothing here starts anything. It reads what each part of the desktop already knows, so it needs no model and can't disagree with them.
Each piece of work is written down before it starts. If Rattle OS or the computer stops in the middle, it shows as cut off, never as done.
What it was about isn't written down: those words stay in memory, and go when Rattle OS ends.
"""

from contextlib import closing
from datetime import datetime
import json
import re
import secrets
import sqlite3
import time

from apps import before, business
from infra import once
from infra.core import Journal
from .connections import APPS

DAY = 86_400
MOST = 40  # Pieces of finished work that are shown.
KEEP = 500
TABLE = """CREATE TABLE IF NOT EXISTS work(id INTEGER PRIMARY KEY, boot TEXT NOT NULL, kind TEXT NOT NULL, what TEXT NOT NULL, model TEXT, began REAL NOT NULL,
    ended REAL, state TEXT NOT NULL DEFAULT 'running', documents TEXT NOT NULL DEFAULT '[]')"""
DEEDS = "add(?!ed up|ed together)|book|cancel|chang|correct|creat|delet|email|invoic|mark|plac|receiv|record|remov|restart|sav|schedul|ship|stop|submit|updat"
CLAIM = re.compile(rf"\bI(?:[’']ve| have)?(?: now| just| already| successfully)* (?:(?:{DEEDS})\w*ed|sent|paid|set|made the change)\b|\bsuccessfully (?:(?:{DEEDS})\w*ed|sent)\b", re.I)
CALLED = {"assistant": "Assistant", "agents": "Agent", "flows": "Workflow", "tune": "Best setup", "trials": "Comparison", "attack": "Attack test", "documents": "Documents", "prompts": "Prompt test"}


def claims(text):
    """Whether an answer says that its writer changed something. What really changed is known here, so the two can be held side by side."""
    return bool(CLAIM.search(text or ""))


class Tower:
    def __init__(self, desk):
        self.desk, self.file, self.boot = desk, desk.home / "work.sqlite", secrets.token_hex(8)
        self.words = {}

    def open(self):
        self.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file.touch(mode=0o600)
        db = sqlite3.connect(self.file, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        db.execute(TABLE)
        return db

    def begin(self, kind, what, model=None, documents=()):
        """Write down that this starts. Work never fails because this couldn't be kept."""
        try:
            with closing(self.open()) as db, db:
                db.execute("DELETE FROM work WHERE id<=(SELECT max(id) FROM work)-?", (KEEP,))
                ident = db.execute("INSERT INTO work(boot, kind, what, model, began, documents) VALUES(?,?,'',?,?,?)", (self.boot, kind, model, time.time(), json.dumps(sorted(documents)))).lastrowid
            self.words[ident] = what[:200]
            for old in [n for n in self.words if n <= ident - KEEP]:
                del self.words[old]
            return ident
        except (OSError, sqlite3.Error):
            return None

    def rests(self, ident, documents):
        """It read these documents. They can be removed while it works, or after it was cut off."""
        try:
            with closing(self.open()) as db, db:
                db.execute("UPDATE work SET documents=? WHERE id=?", (json.dumps(sorted(documents)), ident))
        except (OSError, sqlite3.Error):
            pass

    def over(self, ident, state):
        """It ended. An answer goes, because its trace has everything about it."""
        try:
            with closing(self.open()) as db, db:
                db.execute("DELETE FROM work WHERE id=? AND kind='assistant'", (ident,))
                db.execute("UPDATE work SET ended=?, state=? WHERE id=?", (time.time(), state, ident))
        except (OSError, sqlite3.Error):
            pass

    def clear(self):
        """The person deleted every trace, and a question that was cut off is one too."""
        if self.file.is_file():
            with closing(self.open()) as db, db:
                db.execute("DELETE FROM work WHERE kind='assistant' AND boot!=?", (self.boot,))

    def forget(self, document):
        """A document was removed, so the tasks that rested on it go too."""
        if self.file.is_file():
            with closing(self.open()) as db, db:
                db.execute("DELETE FROM work WHERE EXISTS (SELECT 1 FROM json_each(documents) WHERE value=?)", (document,))

    def view(self):
        return {"running": self.running(), "waiting": self.waiting(), "done": self.done(), "stopped": self.desk.halted()}

    def running(self):
        desk, out = self.desk, []
        chat = desk.chat
        if desk.busy and chat:
            asked = next((t for t in reversed(chat) if t["who"] == "person"), None)
            step = next((s["label"] for s in reversed(chat[-1].get("steps") or [])), "Thinking")
            out.append({"kind": "assistant", "what": asked["text"][:200] if asked else "", "began": asked and asked.get("at"), "now": step, "model": asked and asked.get("model")})
        for kind, part in (("agents", desk.agents), ("flows", desk.flows)):
            run = part.run
            if run and run["busy"] and not run["waiting"]:
                steps = list(run["steps"].values() if kind == "flows" else run["steps"])
                now = next((s.get("label") for s in reversed(steps) if s.get("state") == "running" and s.get("label")), None)
                out.append({"kind": kind, "what": run["name" if kind == "flows" else "ask"][:200], "began": run["began"], "now": now or f"{sum(s.get('state') == 'done' for s in steps)} steps done", "model": run["model"]})
        run = desk.tune.run
        if run and run["busy"]:
            out.append({"kind": "tune", "what": f"Measure {len(run['models'])} model{'s' * (len(run['models']) != 1)} on your own questions", "began": run["began"], "now": f"{run['done']} answers so far", "model": ", ".join(run["models"][:3])})
        out += desk.prompts.under_way()
        run = desk.attack.run
        if run and run["busy"]:
            out.append({"kind": "attack", "what": f"Try known attacks on {run['label']}", "began": run["at"], "now": f"{run['asked']} tries so far", "model": run["label"]})
        progress = desk.trials.going()
        if progress:
            out.append({"kind": "trials", "what": "Compare models on questions from your records", "began": progress["began"], "now": progress["now"], "model": None})
        out += desk.summaries.under_way()
        return [{**r, "who": CALLED[r["kind"]]} for r in out]

    def proof(self, run):
        """Whether a run that ended is done. Its own word doesn't count, only what is known here. Otherwise, what is still open about it."""
        try:
            open_ = any(c["of"] == run["id"] for c in self.unsure())
        except (OSError, sqlite3.Error, ValueError):
            open_ = True  # The log can't be read, so nobody can say that all of it was answered.
        return "unsure" if open_ else "unverified" if any(r["verified"] is not True for r in run.get("receipts", [])) else "claimed" if run.get("claims") else "unseen" if run.get("unseen") else "done"

    def unsure(self, *, reconcile=True):
        """Calls that went out and got no answer. The company's records say themselves what became of theirs. For the others, a person has to look."""
        desk, journal = self.desk, self.desk.profile / "audit.sqlite"
        if not journal.is_file():
            return []
        try:
            with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                found = once.waiting(db)
        except sqlite3.Error:
            return []
        out, names = [], {n: a for a, n in APPS.items()}
        for one in found:
            own = one["server"] == "business"
            if reconcile and own and desk.file.is_file():
                self.settle(one["id"], business.happened(desk.file, one["id"]))
                continue
            tool, call = one["tool"], one["call"]
            out.append({"kind": "unsure", "id": one["id"], "run": None, "of": one["run"], "what": business.OPERATIONS[tool][2] if own and tool in business.OPERATIONS else tool.replace("_", " ").replace("-", " ").capitalize(),
                        "place": "the records" if own else desk.named(one["server"]), "app": names.get(one["app"]), "since": one["started"] / 1000, "deed": "unsure", "who": CALLED.get(names.get(one["app"]), "AI"),
                        "details": [[k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)] for k, v in call["arguments"].items()] if call else [["What was sent", "Isn't known, because it was cut off"]]})
        return out

    def settle(self, ident, happened):
        journal = Journal(self.desk.profile / "audit.sqlite")
        with closing(journal.db):
            once.settle(journal, ident, happened)

    def waiting(self, *, reconcile=True):
        desk, out = self.desk, []
        for card in list(desk.cards.values()):
            if card["state"] == "waiting":
                out.append({"kind": "assistant", "id": card["id"], "run": None, "what": card["label"], "details": card["details"], "touched": card.get("touched"), "final": card.get("final"), "since": card.get("at"), "deed": "change" if not card.get("server") else "send",
                            "left": card.get("left") or [], "doubt": card.get("doubt") or []})
        for kind, part in (("agents", desk.agents), ("flows", desk.flows)):
            run = part.run
            asked = run and run["waiting"]
            if asked:
                out.append({"kind": kind, "id": asked["id"], "run": run["id"], "for": run["name" if kind == "flows" else "ask"][:200], "what": asked["label"], "details": asked["details"], "touched": asked.get("touched"), "final": asked.get("final"),
                            "since": asked.get("at"), "deed": asked.get("kind") or ("change" if asked.get("changes") else "send"),
                            "left": asked.get("left") or [], "doubt": asked.get("doubt") or []})
        return [{**w, "who": CALLED[w["kind"]]} for w in out] + self.unsure(reconcile=reconcile)

    def done(self):
        since, out = time.time() - DAY, []
        if self.file.is_file():
            try:
                with closing(self.open()) as db:  # What another start of Rattle OS left running never ended.
                    for row in db.execute("SELECT * FROM work WHERE coalesce(ended, began)>? AND (ended IS NOT NULL OR boot!=?) ORDER BY id DESC LIMIT ?", (since, self.boot, MOST)):
                        out.append({"kind": row["kind"], "who": CALLED[row["kind"]], "what": row["what"] or self.words.get(row["id"], ""), "at": row["ended"] or row["began"], "seconds": row["ended"] and row["ended"] - row["began"], "model": row["model"], "state": row["state"] if row["ended"] else "cut"})
            except sqlite3.Error:
                pass
        if self.desk.traces.file.is_file():
            try:
                with closing(self.desk.traces.open()) as db:
                    for row in db.execute("SELECT id, at, app, question, model, state, total, cost FROM traces WHERE at>? ORDER BY at DESC LIMIT ?", (since * 1000, MOST)):
                        out.append({"kind": "assistant", "who": "Assistant", "what": (row["question"] or self.desk.traces.words.get(row["id"], {}).get("question", ""))[:200], "at": (row["at"] + row["total"]) / 1000, "seconds": row["total"] / 1000, "cost": row["cost"], "model": row["model"], "state": row["state"], "trace": row["id"]})
            except sqlite3.Error:
                pass  # Finished work is still shown without its times.
        out += [{"kind": "change", "who": "AI, after your yes", "what": d["result"], "at": d["when"], "state": "done", "change": d["id"], "back": d["back"], "touched": d["touched"]} for d in self.did(MOST) if d["who"] == "assistant" and d["when"] > since]
        return sorted(out, key=lambda e: -e["at"])[:MOST]

    def did(self, most=MOST):
        """The newest changes to the records, whoever made them, each with the fields before and after and whether it can be taken back."""
        if not self.desk.file.is_file():
            return []
        with closing(business.connect(self.desk.file)) as db:
            write, out = business.written(db), []
            for row in db.execute("SELECT c.id, c.at, c.who, c.operation, c.result, w.touched FROM changes c LEFT JOIN ways_back w ON w.change=c.id ORDER BY c.id DESC LIMIT ?", (most,)):
                seen = json.loads(row["touched"]) if row["touched"] else []
                out.append({"id": row["id"], "when": datetime.fromisoformat(row["at"]).timestamp(), "who": row["who"], "operation": row["operation"], "result": row["result"], "back": bool(seen), "heard": self.desk.heard.get(row["id"]), "touched": before.told(db, seen, write)[:24]})
            return out

    def do(self, body):
        """Stop one piece of work, or say what became of a call that got no answer. The page names it, and only what is there can be meant."""
        if "settle" in body:
            if type(body.get("happened")) is not bool or not isinstance(body["settle"], str):
                raise ValueError("Say whether it happened.")
            self.settle(body["settle"], body["happened"])
            return self.view()
        kind, parts = body.get("stop"), self.ends()
        if kind not in parts:
            raise ValueError("Unknown request")
        parts[kind]()
        return self.view()

    def ends(self):
        """How each kind of work is stopped."""
        return {"assistant": lambda: self.desk.quit({}), "agents": lambda: self.desk.agents.stop("You stopped it."), "flows": self.desk.flows.stop, "tune": lambda: self.desk.tune.stop("You stopped it."), "prompts": self.desk.prompts.stop, "attack": self.desk.attack.stop, "trials": self.desk.trials.stop, "documents": self.desk.summaries.stop_all}
