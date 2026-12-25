"""Prompt tests: versions of a prompt, tried on a person's own cases, and what of the difference is more than chance.

The usual way runs each case once, asks another model for marks and takes the version with the higher sum. Two equal prompts then have a
winner nine times of ten. Here:

1. Every version answers the same cases, as often as a person wants. A case counts only if it is right each time.
2. engine/src/mark.rs marks a reply without a model and says why. A person can correct a mark, and that holds for the same reply again.
3. engine/src/fair.rs says whether a version is better by more than chance, and how many cases it would take to know.
4. Every third case is kept back: what went wrong there isn't shown. A version that was written after looking at mistakes counts only on
   cases that nobody had looked at, since a prompt that repairs ten cases by their names is no better prompt.

`python3 ci/prompts.py` measures all this against the usual way.
"""

from contextlib import closing
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from statistics import median
import subprocess
import tempfile
import threading
import time

from apps.store import reading
from . import evals
from .bases import ENGINE

APP = "tune"  # The rights to models are those of "Best setup".
MOST, LONGEST, TURNS = 500, 20_000, 5
WAYS = ("label", "number", "words", "fields", "none")
FEW = 6  # With fewer cases that count, nothing is said about a difference.
SCHEMA = """
CREATE TABLE IF NOT EXISTS prompts(id INTEGER PRIMARY KEY, name TEXT NOT NULL, way TEXT, rules TEXT NOT NULL DEFAULT '{}', made REAL NOT NULL);
CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY, prompt INTEGER NOT NULL REFERENCES prompts(id) ON DELETE CASCADE, n INTEGER NOT NULL, text TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', made REAL NOT NULL, UNIQUE(prompt, n));
CREATE TABLE IF NOT EXISTS cases(id INTEGER PRIMARY KEY, prompt INTEGER NOT NULL REFERENCES prompts(id) ON DELETE CASCADE, input TEXT NOT NULL, answers TEXT NOT NULL DEFAULT '[]', kept INTEGER NOT NULL, seen REAL, gone REAL, UNIQUE(prompt, input));
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, prompt INTEGER NOT NULL REFERENCES prompts(id) ON DELETE CASCADE, at REAL NOT NULL, sides TEXT NOT NULL, turns INTEGER NOT NULL, ended REAL, failed TEXT);
CREATE TABLE IF NOT EXISTS replies(run INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE, side INTEGER NOT NULL, item INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE, turn INTEGER NOT NULL, text TEXT, seconds REAL, read INTEGER, wrote INTEGER, cost REAL, failed TEXT, PRIMARY KEY(run, side, item, turn));
CREATE TABLE IF NOT EXISTS corrected(item INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE, text TEXT NOT NULL, fine INTEGER NOT NULL, PRIMARY KEY(item, text));
CREATE TABLE IF NOT EXISTS picks(run INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE, item INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE, side INTEGER NOT NULL, PRIMARY KEY(run, item));
"""
SPOT = re.compile(r"\{\{\s*(?:input|text|case)\s*\}\}", re.I)


def whole(value, what="That"):
    if type(value) is not int or not 0 < value < 2**53:
        raise ValueError(f"{what} isn't here any more.")
    return value


def messages(prompt, given):
    """The prompt with the case in its place, or the case after it."""
    if SPOT.search(prompt):
        return [{"role": "user", "content": SPOT.sub(lambda _: given, prompt)}]
    return [{"role": "system", "content": prompt}, {"role": "user", "content": given}]


def mark(way, rules, items):
    done = subprocess.run([str(ENGINE), "mark"], input=json.dumps({"way": way, "rules": rules, "items": items}), capture_output=True, text=True, timeout=60)
    said = json.loads(done.stdout or "{}")
    if "marks" not in said:
        raise ValueError(said.get("error") or "The replies couldn't be marked.")
    return said


def fits(answers):
    """The way to mark that fits these right answers."""
    held = [a for a in answers if a]
    return mark(None, {}, [{"answers": a} for a in held])["way"] if held else "none"


def table(text):
    """Cases from a table with a heading: the first column is what the prompt gets. One more is the right answer, and several are fields."""
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("The file has no cases below its heading.")
    names = [n.strip() for n in rows[0]]

    def answer(row):
        cells = [c.strip() for c in row[1:len(names)]]
        if len(names) == 2:
            return [a.strip() for a in cells[0].split("|") if a.strip()] if cells else []
        return [{n: worth(c) for n, c in zip(names[1:], cells) if n}] if any(cells) else []
    return [{"input": r[0].strip(), "answers": answer(r)} for r in rows[1:] if r[0].strip()]


def worth(cell):
    """A field's value as JSON has it."""
    if not cell:
        return None
    if cell.lower() in ("true", "yes", "false", "no"):
        return cell.lower() in ("true", "yes")
    if re.fullmatch(r"-?(0|[1-9]\d{0,14})(\.\d+)?", cell):
        return float(cell) if "." in cell else int(cell)
    return cell


class Prompts:
    def __init__(self, home, desk):
        self.file, self.desk = Path(home) / "prompts.sqlite", desk
        self.lock, self.now, self.errand = threading.Lock(), None, {}

    def open(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.file, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")  # What is deleted is overwritten too.
        if not db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
            db.executescript(SCHEMA)
            os.chmod(self.file, 0o600)
        return db

    # What the window shows

    def view(self):
        rows = []
        if self.file.is_file():
            with closing(reading(self.file)) as db:
                db.row_factory = sqlite3.Row
                rows = [dict(r) for r in db.execute("""SELECT p.id, p.name, (SELECT count(*) FROM versions v WHERE v.prompt=p.id) AS versions, (SELECT count(*) FROM cases c WHERE c.prompt=p.id AND c.gone IS NULL) AS cases,
                    (SELECT max(at) FROM runs r WHERE r.prompt=p.id) AS tried FROM prompts p ORDER BY coalesce(tried, p.made) DESC""")]
        return {"prompts": rows, "now": self.going(), "stopped": self.desk.halted(), "models": [{k: m[k] for k in ("id", "label", "place", "remote")} for m in self.desk.choices()]}

    def going(self):
        now = self.now
        return {k: now[k] for k in ("prompt", "run", "done", "of", "began", "name")} if now else None

    def under_way(self):
        now = self.now
        return [{"kind": "prompts", "what": f"Test of {now['name']}", "began": now["began"], "now": f"{now['done']} of {now['of']} replies"}] if now else []

    def look(self, body):
        """One prompt with its versions, its cases and the last test, or an earlier one."""
        ident = whole(body.get("id"), "That prompt")
        with closing(self.open()) as db:
            return {**self.told(db, ident, body.get("run")), "now": self.going()}

    def told(self, db, ident, run=None):
        row = db.execute("SELECT * FROM prompts WHERE id=?", (ident,)).fetchone()
        if not row:
            raise ValueError("That prompt isn't here any more.")
        versions = [dict(v) for v in db.execute("SELECT id, n, text, note, made FROM versions WHERE prompt=? ORDER BY n DESC", (ident,))]
        cases = [{"id": c["id"], "input": c["input"], "answers": json.loads(c["answers"]), "kept": bool(c["kept"]), "seen": c["seen"] is not None} for c in db.execute("SELECT * FROM cases WHERE prompt=? AND gone IS NULL ORDER BY id", (ident,))]
        runs = [{"id": r["id"], "at": r["at"], "ended": r["ended"], "failed": r["failed"], "sides": json.loads(r["sides"])} for r in db.execute("SELECT * FROM runs WHERE prompt=? ORDER BY id DESC LIMIT 30", (ident,))]
        way = row["way"] or fits([c["answers"] for c in cases])
        picked = next((r for r in runs if r["id"] == run), None) or next((r for r in runs if r["ended"]), None)
        return {"id": ident, "name": row["name"], "way": way, "own": bool(row["way"]), "rules": json.loads(row["rules"]), "versions": versions, "cases": cases, "runs": runs,
                "result": self.result(db, picked["id"], way, json.loads(row["rules"])) if picked else None}

    # Words of a person

    def create(self, body):
        name, text = str(body.get("name") or "").strip()[:120], self.text(body.get("text"))
        with closing(self.open()) as db, db:
            ident = db.execute("INSERT INTO prompts(name, made) VALUES(?,?)", (name or " ".join(SPOT.sub(" ", text).split())[:60], time.time())).lastrowid
            db.execute("INSERT INTO versions(prompt, n, text, made) VALUES(?,1,?,?)", (ident, text, time.time()))
        return self.look({"id": ident})

    @staticmethod
    def text(value):
        if not isinstance(value, str) or not value.strip() or len(value) > LONGEST:
            raise ValueError(f"Write the prompt, in at most {LONGEST:,} letters.")
        return value.strip()

    def write(self, body):
        """A new version. One that was tried stays as it was, so that its results stay true."""
        ident, text = whole(body.get("id"), "That prompt"), self.text(body.get("text"))
        with closing(self.open()) as db, db:
            same = db.execute("SELECT n FROM versions WHERE prompt=? AND text=?", (ident, text)).fetchone()
            if same:
                raise ValueError(f"That is version {same['n']} already.")
            db.execute("INSERT INTO versions(prompt, n, text, note, made) SELECT ?, coalesce(max(n),0)+1, ?, ?, ? FROM versions WHERE prompt=?", (ident, text, str(body.get("note") or "")[:300], time.time(), ident))
        return self.look({"id": ident})

    def cases(self, body):
        """Add cases, from a file or written by hand, or change the right answers of one."""
        ident, rows = whole(body.get("id"), "That prompt"), table(body["csv"]) if isinstance(body.get("csv"), str) else body.get("rows")
        if not isinstance(rows, list) or not 0 < len(rows) <= MOST:
            raise ValueError(f"Add between one and {MOST} cases at a time.")
        added = 0
        with closing(self.open()) as db, db:
            if not db.execute("SELECT 1 FROM prompts WHERE id=?", (ident,)).fetchone():
                raise ValueError("That prompt isn't here any more.")
            for r in rows:
                given, answers = str((r or {}).get("input") or "").strip(), (r or {}).get("answers") or []
                if not given or len(given) > LONGEST or not isinstance(answers, list) or len(answers) > 10 or len(json.dumps(answers)) > LONGEST:
                    raise ValueError(f"Each case needs what the prompt gets, in at most {LONGEST:,} letters.")
                answers = [a for a in answers if a not in ("", None)]
                kept = hashlib.sha256(given.encode()).digest()[0] % 3 == 0
                added += db.execute("INSERT INTO cases(prompt, input, answers, kept) VALUES(?,?,?,?) ON CONFLICT(prompt, input) DO UPDATE SET answers=excluded.answers, gone=NULL", (ident, given, json.dumps(answers, ensure_ascii=False), kept)).rowcount
            if db.execute("SELECT count(*) FROM cases WHERE prompt=? AND gone IS NULL", (ident,)).fetchone()[0] > MOST:
                raise ValueError(f"A prompt has at most {MOST} cases.")
        return {**self.look({"id": ident}), "added": added}

    def drop(self, body):
        """Take a case out. What was tried with it stays in the earlier results until the prompt is deleted, unless nobody tried it yet."""
        ident = whole(body.get("case"), "That case")
        with closing(self.open()) as db, db:
            row = db.execute("SELECT prompt FROM cases WHERE id=?", (ident,)).fetchone()
            if not row:
                raise ValueError("That case isn't here any more.")
            if db.execute("SELECT 1 FROM replies WHERE item=? LIMIT 1", (ident,)).fetchone():
                db.execute("UPDATE cases SET gone=? WHERE id=?", (time.time(), ident))
            else:
                db.execute("DELETE FROM cases WHERE id=?", (ident,))
        return self.look({"id": row["prompt"]})

    def judge(self, body):
        """How replies are marked, and what every one has to keep to."""
        ident, way, rules = whole(body.get("id"), "That prompt"), body.get("way") or None, body.get("rules") or {}
        if way not in (None, *WAYS) or not isinstance(rules, dict):
            raise ValueError("Pick how a reply is marked.")
        kept = {}
        if rules.get("words"):
            if type(rules["words"]) is not int or not 0 < rules["words"] <= 5000:
                raise ValueError("Give the most words as a whole number.")
            kept["words"] = rules["words"]
        for k in ("never", "always"):
            said = [str(w).strip()[:200] for w in rules.get(k) or [] if str(w).strip()][:20]
            if said:
                kept[k] = said
        with closing(self.open()) as db, db:
            db.execute("UPDATE prompts SET way=?, rules=? WHERE id=?", (way, json.dumps(kept, ensure_ascii=False), ident))
        return self.look({"id": ident})

    def rename(self, body):
        with closing(self.open()) as db, db:
            db.execute("UPDATE prompts SET name=? WHERE id=?", (str(body.get("name") or "").strip()[:120] or "Prompt", whole(body.get("id"), "That prompt")))
        return self.look(body)

    def remove(self, body):
        """The prompt, its cases and everything that was said. Overwritten in the file, not only taken out of the list."""
        ident = whole(body.get("id"), "That prompt")
        if self.now and self.now["prompt"] == ident:
            self.stop()
        with closing(self.open()) as db:
            with db:
                db.execute("DELETE FROM prompts WHERE id=?", (ident,))
        return self.view()

    def correct(self, body):
        """A person's own mark for a reply. It holds for the same reply to the same case, whichever version gives it."""
        item, text = whole(body.get("case"), "That case"), body.get("text")
        if not isinstance(text, str) or type(body.get("right")) is not bool:
            raise ValueError("Say whether that reply is right.")
        with closing(self.open()) as db, db:
            db.execute("INSERT OR REPLACE INTO corrected VALUES(?,?,?)", (item, text, body["right"]))
        return self.look({"id": whole(body.get("id"), "That prompt"), "run": body.get("run")})

    def pick(self, body):
        """Which of two replies a person likes better, without having been told whose they are. 0 and 1 are the sides, and -1 is neither."""
        run, item, side = whole(body.get("run"), "That test"), whole(body.get("case"), "That case"), body.get("side")
        if type(side) is not int or side not in (-1, 0, 1):
            raise ValueError("Pick one of the two, or neither.")
        with closing(self.open()) as db, db:
            db.execute("INSERT OR REPLACE INTO picks VALUES(?,?,?)", (run, item, side))
        return self.look({"id": whole(body.get("id"), "That prompt"), "run": run})

    def reveal(self, body):
        """Show what went wrong in the cases that were kept back. From then on a new version isn't counted on them."""
        ident = whole(body.get("id"), "That prompt")
        with closing(self.open()) as db, db:
            db.execute("UPDATE cases SET kept=0, seen=? WHERE prompt=? AND kept=1", (time.time(), ident))
        return self.look({"id": ident, "run": body.get("run")})

    # One test

    def start(self, body):
        ident, sides, turns = whole(body.get("id"), "That prompt"), body.get("sides"), body.get("turns", 1)
        if self.desk.halted():
            raise ValueError("All AI is stopped. Start it again first.")
        if type(turns) is not int or not 1 <= turns <= TURNS:
            raise ValueError(f"Ask each case between one and {TURNS} times.")
        if not isinstance(sides, list) or not 1 <= len(sides) <= 6 or len({json.dumps(s, sort_keys=True) for s in sides}) != len(sides):
            raise ValueError("Compare between one and six, and no two that are the same.")
        with closing(self.open()) as db:
            row = db.execute("SELECT name FROM prompts WHERE id=?", (ident,)).fetchone()
            texts = {v["id"]: v for v in db.execute("SELECT id, n, text FROM versions WHERE prompt=?", (ident,))}
            cases = [dict(c) for c in db.execute("SELECT id, input FROM cases WHERE prompt=? AND gone IS NULL ORDER BY id", (ident,))]
        if not row or any(not isinstance(s, dict) or s.get("version") not in texts for s in sides):
            raise ValueError("That version isn't here any more.")
        if not cases:
            raise ValueError("Add a few cases first.")
        chosen = [self.desk.chosen(APP, s.get("model"), body.get("consent") is True) for s in sides]
        if any(m["remote"] for m in chosen) and (named := self.desk.names(*(c["input"] for c in cases), *(texts[s["version"]]["text"] for s in sides))):
            raise ValueError(f"This names {named[0]}, which stays on this computer. Take it out, or compare only models here.")
        told = [{"version": s["version"], "n": texts[s["version"]]["n"], "model": m["id"], "label": m.get("label") or m["id"], "place": m["place"]} for s, m in zip(sides, chosen)]
        with self.lock:
            if self.now:
                raise ValueError("A test is running already.")
            with closing(self.open()) as db, db:
                run = db.execute("INSERT INTO runs(prompt, at, sides, turns) VALUES(?,?,?,?)", (ident, time.time(), json.dumps(told), turns)).lastrowid
            self.errand = {}
            self.now = {"prompt": ident, "run": run, "name": row["name"], "done": 0, "of": len(cases) * len(sides) * turns, "began": time.time()}
        threading.Thread(target=self.work, args=(run, [(texts[s["version"]]["text"], m) for s, m in zip(sides, chosen)], cases, turns), daemon=True).start()
        return self.look({"id": ident})

    def work(self, run, sides, cases, turns):
        """Every side answers a case before the next one comes, so that a test that is stopped has compared like with like."""
        failed, lost = None, 0
        try:
            for turn in range(turns):
                for case in cases:
                    for side, (text, model) in enumerate(sides):
                        if "left" in self.errand:
                            raise ValueError("You stopped it.")
                        if self.desk.halted():
                            raise ValueError("All AI was stopped.")
                        try:
                            said, why = self.once(model, text, case["input"], turn), None
                            lost = 0
                        except (OSError, ValueError, KeyError, RuntimeError) as error:
                            if "left" in self.errand:
                                raise ValueError("You stopped it.") from None
                            said, why, lost = {}, str(error)[:300] or type(error).__name__, lost + 1
                        with closing(self.open()) as db, db:
                            db.execute("INSERT OR REPLACE INTO replies VALUES(?,?,?,?,?,?,?,?,?,?)", (run, side, case["id"], turn, said.get("text"), said.get("seconds"), said.get("read"), said.get("wrote"), said.get("cost"), why))
                        if lost >= 3:
                            raise ValueError(f"Three in a row failed. {why}")
                        self.now["done"] += 1
        except Exception as error:  # The window has to say whatever it was.
            failed = str(error)[:300]
        finally:
            try:
                with closing(self.open()) as db, db:
                    db.execute("UPDATE runs SET ended=?, failed=? WHERE id=?", (time.time(), failed, run))
                    db.execute("UPDATE cases SET seen=coalesce(seen, ?) WHERE kept=0 AND id IN (SELECT item FROM replies WHERE run=?)", (time.time(), run))
            finally:
                self.now = None

    def once(self, model, prompt, given, turn):
        """One reply. The first time it is the likeliest one, and later ones show how much it wavers."""
        talk = messages(prompt, given)
        if model["cloud"]:
            return self.claude(model, talk)
        said = self.desk.meter.ask(APP, model, {"think": False, "messages": talk, "options": {"temperature": 0 if turn == 0 else 0.7, "seed": 7 + turn, "num_ctx": 8192, "num_predict": 1500}}, 300, "Prompt test", 900, self.errand, whole=True, background=True)
        price = self.desk.meter.price(model) if model["place"] == "server" else None
        cost = ((said["read"] or 0) * price[0] + (said["wrote"] or 0) * price[1]) / 1e6 if price else None
        return {**said, "text": re.sub(r"<think>.*?</think>", "", said["text"], flags=re.S).strip(), "cost": cost}

    def claude(self, model, talk):
        """By Claude Code, with the money held that the person allowed."""
        run = secrets.token_hex(8)
        held, share = self.desk.spend.hold("assistant", model["id"])
        said = {}
        try:
            with tempfile.TemporaryDirectory() as folder:
                rules = talk[0]["content"] if len(talk) == 2 else "Do what is asked, and write nothing else."
                command, given, env, _ = self.desk.asks(model, "assistant", rules, talk[-1]["content"], {}, Path(folder) / "mcp.json", share)
                began = time.monotonic()
                child = subprocess.Popen(command, cwd=folder, env=env, start_new_session=True, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self.errand["child"] = child
                try:
                    out, _ = child.communicate(given, timeout=300)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.communicate()
                    raise ValueError("Claude took more than five minutes.") from None
                finally:
                    self.errand.pop("child", None)
                for line in out.splitlines():
                    event = json.loads(line)
                    if event.get("type") == "result":
                        said = event
                if not said or said.get("is_error") or not isinstance(said.get("result"), str):
                    raise ValueError("Claude gave no answer.")
                use = said.get("usage") or {}
                return {"text": said["result"].strip(), "seconds": (said.get("duration_api_ms") or (time.monotonic() - began) * 1000) / 1000, "read": sum(use.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")), "wrote": use.get("output_tokens"), "cost": said.get("total_cost_usd")}
        finally:
            if held:
                self.desk.spend.settle(held, said.get("total_cost_usd"))
            if said:
                self.desk.meter.result(APP, model, said, "Prompt test", run)

    def stop(self, _=None):
        if self.now:
            child = self.errand.get("child")
            self.desk.meter.leave(self.errand)
            if child:
                child.kill()
        return {"now": self.going()}

    # What came out

    def result(self, db, run, way, rules):
        """The marks and what they say. They are made anew each time, so that a corrected mark or another way counts at once."""
        row = db.execute("SELECT * FROM runs WHERE id=?", (run,)).fetchone()
        sides, turns = json.loads(row["sides"]), row["turns"]
        cases = {c["id"]: c for c in db.execute("SELECT * FROM cases WHERE id IN (SELECT item FROM replies WHERE run=?)", (run,))}
        replies = [dict(r) for r in db.execute("SELECT * FROM replies WHERE run=? ORDER BY item, side, turn", (run,))]
        fine = {(c["item"], c["text"]): bool(c["fine"]) for c in db.execute("SELECT * FROM corrected WHERE item IN (SELECT item FROM replies WHERE run=?)", (run,))}
        picks = {p["item"]: p["side"] for p in db.execute("SELECT * FROM picks WHERE run=?", (run,))}
        born = {v["id"]: v["made"] for v in db.execute("SELECT id, made FROM versions WHERE prompt=?", (row["prompt"],))}
        there = [r for r in replies if r["text"] is not None]
        marks = mark(way, rules, [{"said": r["text"], "answers": json.loads(cases[r["item"]]["answers"]), "input": cases[r["item"]]["input"]} for r in there])["marks"] if there else []
        held = {}
        for r, m in zip(there, marks):
            own = fine.get((r["item"], r["text"]))
            r.update(right=m["right"] if own is None else own, why=m["why"], parts=m["parts"], own=own is not None and own != m["right"])
        for r in replies:
            if r["text"] is None:
                r.update(right=False, why=f"No reply: {r['failed']}", parts=[], own=False)
            held.setdefault((r["item"], r["side"]), []).append(r)
        blind = way == "none" and len(sides) == 2
        done = [i for i in cases if all(len(held.get((i, s), [])) == turns for s in range(len(sides))) and (not blind or i in picks)]
        right = lambda i, s: picks.get(i) == s if blind else all(r["right"] for r in held[(i, s)])  # noqa: E731
        # A version that was written after somebody looked at a case isn't counted on it, unless both were there before.
        last = max(born.get(s["version"], 0) for s in sides)
        fresh = [i for i in done if cases[i]["seen"] is None or cases[i]["seen"] >= last]
        out = []
        for s, side in enumerate(sides):
            mine = [r for i in cases for r in held.get((i, s), []) if r["text"] is not None]
            good = [right(i, s) for i in done]
            costs = [r["cost"] for r in mine if r["cost"] is not None]
            mid = lambda k: median(v) if (v := [r[k] for r in mine if r[k] is not None]) else None  # noqa: E731, B023
            out.append({**side, "right": sum(good), "of": len(done), **{k: v for k, v in evals._score(good).items() if k in ("lower", "upper")}, "wavers": sum(len({r["right"] for r in held[(i, s)]}) > 1 for i in done), "fresh": sum(right(i, s) for i in fresh),
                        "seconds": mid("seconds"), "read": mid("read"), "wrote": mid("wrote"), "cost": sum(costs) / len(costs) if costs else None, "failed": sum(r["text"] is None for i in cases for r in held.get((i, s), []))})
        against = []
        if len(sides) > 1 and len(fresh) >= FEW:
            said = evals.fair([{"id": i} for i in fresh], [{"name": str(s), "answers": [{"right": right(i, s)} for i in fresh]} for s in range(len(sides))])
            against = [{k: a[k] for k in ("says", "p", "gap", "low", "high", "needed", "sees")} | {"side": int(a["name"]), "won": len(a["won"]), "lost": len(a["lost"])} for a in said["against"]] if said else []
        hidden = lambda c: bool(c["kept"]) and not blind  # noqa: E731
        rows = [{"id": i, "input": c["input"], "answers": json.loads(c["answers"]), "kept": bool(c["kept"]), "counts": i in fresh, "pick": picks.get(i),
                 "sides": [None if hidden(c) else [{k: r[k] for k in ("text", "right", "why", "parts", "own", "seconds")} for r in held.get((i, s), [])] for s in range(len(sides))]} for i, c in cases.items()]
        return {"run": run, "at": row["at"], "ended": row["ended"], "failed": row["failed"], "turns": turns, "sides": out, "against": against, "done": len(done), "fresh": len(fresh), "few": FEW, "blind": blind,
                "open": [i for i in cases if blind and i not in picks and all(held.get((i, s)) for s in range(2))], "rows": rows, "why": self.reasons(rows, sides)}

    @staticmethod
    def reasons(rows, sides):
        """What went wrong most, for each side: which field, or the right word with others around it."""
        out = []
        for s in range(len(sides)):
            count = {}
            for row in rows:
                for r in (row["sides"][s] or [])[:1]:
                    if not r["right"]:
                        names = [k for k, ok in r["parts"] if not ok] or [re.sub(r"“.*”|\d[\d.,]*", "…", r["why"]) or "Wrong"]
                        for n in names:
                            count[n] = count.get(n, 0) + 1
            out.append(sorted(count.items(), key=lambda x: -x[1])[:4])
        return out

    def do(self, body):
        what = {"look": self.look, "create": self.create, "write": self.write, "cases": self.cases, "drop": self.drop, "judge": self.judge, "rename": self.rename, "remove": self.remove,
                "correct": self.correct, "pick": self.pick, "reveal": self.reveal, "start": self.start, "stop": self.stop}.get(body.get("do"))
        if not what:
            raise ValueError("Unknown request")
        return what(body)
