"""What each answer took: every model call and tool call with its time, tokens and cost. Kept only on this computer.

The words are another matter. What was asked, what was answered and what a tool was given stay in memory, for the newest answers, and
go when Rattle OS ends. No setting writes them down. A person can keep the words of one answer, and that one only.

Times are taken here as each event arrives, so they include the gate and the model's program. Tokens and cost are what
Claude Code reports. A model on this computer has no cost, and one on a company's own server has none that we know.
"""

from contextlib import closing
import hashlib
import json
import math
import sqlite3
import time

KEEP = 2000
HELD = 200  # Answers whose words stay in memory.
FIELDS = "id at app model place question answer state total first input cached output cost spans good documents".split()
TABLE = """CREATE TABLE IF NOT EXISTS traces(id TEXT PRIMARY KEY, at INTEGER NOT NULL, app TEXT NOT NULL, model TEXT NOT NULL,
    place TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL, state TEXT NOT NULL, total INTEGER NOT NULL, first INTEGER,
    input INTEGER, cached INTEGER, output INTEGER, cost REAL, spans TEXT NOT NULL, good INTEGER, documents TEXT NOT NULL)"""


class Trace:
    """One answer while it is being written."""

    def __init__(self, ident, app, model, question):
        self.start, self.model = time.monotonic(), None
        self.row = {"id": ident, "at": int(time.time() * 1000), "app": app, "model": model["label"], "place": model["place"], "question": question,
                    "answer": "", "state": "done", "first": None, "input": None, "cached": None, "output": None, "cost": None, "good": None}
        self.spans, self.calls = [], {}

    def now(self):
        return int((time.monotonic() - self.start) * 1000)

    def see(self, event):
        """The model's own events: when it was asked, when its first word came, and when it was done."""
        if event.get("type") == "result":
            self.count(event.get("usage") or {}, self.row)
            if self.row["place"] == "cloud" and isinstance(event.get("total_cost_usd"), (int, float)):
                self.row["cost"] = event["total_cost_usd"]
        if event.get("type") != "stream_event":
            return
        part = event.get("event") or {}
        kind = part.get("type")
        if kind == "message_start":
            asked = max([s["end"] for s in self.spans if s["end"]], default=0)
            self.model = {"kind": "model", "label": self.row["model"], "start": asked, "first": None, "end": None, "state": "running"}
            self.count((part.get("message") or {}).get("usage") or {}, self.model)
            self.spans.append(self.model)
        elif self.model and kind == "content_block_delta":
            self.model["first"] = self.now() if self.model["first"] is None else self.model["first"]
            if (part.get("delta") or {}).get("type") == "text_delta":
                self.row["first"] = self.now() if self.row["first"] is None else self.row["first"]
        elif self.model and kind == "message_delta":
            self.count({**self.model.pop("usage", {}), **(part.get("usage") or {})}, self.model)
        elif self.model and kind == "message_stop":
            self.model.update(end=self.now(), state="done")
            self.model = None

    @staticmethod
    def count(usage, into):
        """Input is everything that the model read, also what came from a cache."""
        into["usage"] = {k: v for k, v in usage.items() if type(v) is int}
        parts = [into["usage"].get(k) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")]
        into.update(input=sum(p or 0 for p in parts) if any(p is not None for p in parts) else None, cached=parts[2], output=into["usage"].get("output_tokens"))

    def tool(self, ident, server, name, label, arguments):
        self.calls[ident] = {"kind": "tool", "label": label, "server": server, "name": name, "arguments": arguments, "start": self.now(), "end": None, "state": "running"}
        self.spans.append(self.calls[ident])

    def answered(self, ident, state, content):
        self.calls[ident].update(end=self.now(), state=state, size=len(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)))

    def finish(self, message, stopped):
        self.row["total"], self.row["answer"] = self.now(), message["text"]
        self.row["state"] = "stopped" if stopped else "failed" if message.get("failed") else message.get("proof", "done")
        for span in self.spans:
            span.pop("usage", None)
            if span["end"] is None:
                span.update(end=self.row["total"], state="stopped")
        return {**{k: v for k, v in self.row.items() if k != "usage"}, "spans": json.dumps(self.spans, ensure_ascii=False), "documents": json.dumps(message.get("from", []))}


class Traces:
    def __init__(self, home):
        self.file, self.words = home / "traces.sqlite", {}

    def open(self):
        self.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file.touch(mode=0o600)
        db = sqlite3.connect(self.file, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        db.execute(TABLE)
        return db

    @staticmethod
    def bare(row):
        """The same without a word of what was said."""
        spans = [{k: v for k, v in s.items() if k != "arguments"} for s in json.loads(row["spans"])]
        return {**row, "question": "", "answer": "", "spans": json.dumps(spans)}

    def add(self, row):
        self.words[row["id"]] = {k: row[k] for k in ("question", "answer", "spans", "documents")}
        while len(self.words) > HELD:
            self.words.pop(next(iter(self.words)))
        row = self.bare(row)
        with closing(self.open()) as db, db:
            db.execute(f"INSERT INTO traces({','.join(FIELDS)}) VALUES({','.join('?' * len(FIELDS))})", [row[f] for f in FIELDS])
            db.execute("DELETE FROM traces WHERE id NOT IN (SELECT id FROM traces ORDER BY at DESC LIMIT ?)", (KEEP,))

    def view(self):
        if not self.file.is_file():
            return {"rows": [], "kept": 0, "models": []}
        with closing(self.open()) as db:
            rows = [dict(r) for r in db.execute(f"SELECT {','.join(f for f in FIELDS if f not in ('answer', 'spans'))} FROM traces ORDER BY at DESC")]
        for row in rows:  # Whether its words are in memory, on the disk because a person kept them, or gone.
            row["held"] = "kept" if row["question"] else "now" if row["id"] in self.words else ""
            row["question"] = row["question"] or self.words.get(row["id"], {}).get("question", "")
        groups = {}
        for row in rows:
            groups.setdefault((row["model"], row["place"]), []).append(row)
        return {"rows": rows[:200], "kept": sum(r["held"] == "kept" for r in rows), "models": [summary(*key, group) for key, group in groups.items()]}

    def one(self, body):
        with closing(self.open()) as db:
            row = db.execute("SELECT * FROM traces WHERE id=?", (str(body.get("id")),)).fetchone()
        if not row:
            raise ValueError("That trace isn't kept any more.")
        row = dict(row)
        row["held"] = "kept" if row["question"] else "now" if row["id"] in self.words else ""
        if row["held"] == "now":
            row.update(self.words[row["id"]])
        row = {**row, "spans": json.loads(row["spans"]), "documents": json.loads(row["documents"])}
        return {"otlp": otlp(row)} if body.get("otlp") is True else row

    def keep(self, body):
        """A person keeps the words of one answer, or removes them. With `all`, no words are left on the disk."""
        ident, yes = str(body.get("id")), body.get("yes")
        if yes not in (True, False) or body.get("all") and yes:
            raise ValueError("Say whether the words of this answer are kept.")
        with closing(self.open()) as db, db:
            if yes:
                if ident not in self.words:
                    raise ValueError("The words of that answer are gone. Only its times are left.")
                w = self.words[ident]
                db.execute("UPDATE traces SET question=?, answer=?, spans=? WHERE id=?", (w["question"] or "No question", w["answer"], w["spans"], ident))
            else:
                for row in db.execute("SELECT * FROM traces WHERE question!='' AND (? OR id=?)", (bool(body.get("all")), ident)).fetchall():
                    db.execute("UPDATE traces SET question='', answer='', spans=? WHERE id=?", (self.bare(dict(row))["spans"], row["id"]))
        return self.view()

    def rate(self, body):
        """A person says whether the answer was right. That is the only quality this can know."""
        if body.get("good") not in (True, False, None):
            raise ValueError("An answer is right or wrong.")
        with closing(self.open()) as db, db:
            if not db.execute("UPDATE traces SET good=? WHERE id=?", (body.get("good"), str(body.get("id")))).rowcount:
                raise ValueError("That trace isn't kept any more.")
        return self.view()

    def forget(self, document):
        """A document was removed, so the traces of answers that rest on it go too."""
        self.words = {k: w for k, w in self.words.items() if document not in json.loads(w["documents"])}
        if self.file.is_file():
            with closing(self.open()) as db, db:
                db.execute("DELETE FROM traces WHERE EXISTS (SELECT 1 FROM json_each(documents) WHERE value=?)", (document,))

    def clear(self, body):
        if body.get("yes") is not True:
            raise ValueError("Say yes to delete every trace.")
        self.words = {}
        with closing(self.open()) as db, db:
            db.execute("DELETE FROM traces")
        return self.view()


def rank(values, share):
    """The nearest-rank percentile, which is always a time that really happened."""
    values = sorted(v for v in values if v is not None)
    return values[math.ceil(share * len(values)) - 1] if values else None


def total(rows, key):
    known = [r[key] for r in rows if r[key] is not None]
    return sum(known) if known else None


def summary(model, place, rows):
    done, rated = [r for r in rows if r["state"] == "done"], [r["good"] for r in rows if r["good"] is not None]
    costs = [r["cost"] for r in rows if r["cost"] is not None]
    return {
        "model": model, "place": place, "answers": len(rows), "finished": len(done), "failed": sum(r["state"] == "failed" for r in rows),
        "half": rank([r["total"] for r in done], .5), "most": rank([r["total"] for r in done], .95), "first": rank([r["first"] for r in done], .5),
        "input": total(rows, "input"), "output": total(rows, "output"), "cost": sum(costs) if costs else None,
        "right": sum(rated), "rated": len(rated),
    }


def otlp(row):
    """The trace as OpenTelemetry's JSON, for a company's own tracing system. It is only handed to the person, never sent."""
    trace = hashlib.sha256(row["id"].encode()).hexdigest()[:32]
    ident = lambda n: hashlib.sha256(f"{row['id']} {n}".encode()).hexdigest()[:16]
    nano = lambda ms: str((row["at"] + ms) * 1_000_000)
    def facts(**pairs):
        kinds = {bool: "boolValue", int: "intValue", float: "doubleValue", str: "stringValue"}
        return [{"key": k.replace("__", "."), "value": {kinds[type(v)]: str(v) if type(v) is int else v}} for k, v in pairs.items() if v is not None]
    code = lambda state: {"code": 1 if state == "done" else 2, **({} if state == "done" else {"message": state})}
    spans = [{
        "traceId": trace, "spanId": ident(0), "name": f"invoke_agent {row['app']}", "kind": 1, "startTimeUnixNano": nano(0), "endTimeUnixNano": nano(row["total"]), "status": code(row["state"]),
        "attributes": facts(gen_ai__operation__name="invoke_agent", gen_ai__agent__name=row["app"], gen_ai__request__model=row["model"], gen_ai__usage__input_tokens=row["input"], gen_ai__usage__output_tokens=row["output"], rattleos__cost_usd=row["cost"]),
    }]
    for number, s in enumerate(row["spans"], 1):
        chat = s["kind"] == "model"
        more = facts(gen_ai__operation__name="chat", gen_ai__request__model=s["label"], gen_ai__usage__input_tokens=s.get("input"), gen_ai__usage__output_tokens=s.get("output"), rattleos__first_token_ms=None if s["first"] is None else s["first"] - s["start"]) if chat else \
            facts(gen_ai__operation__name="execute_tool", gen_ai__tool__name=s["name"], rattleos__server=s["server"], rattleos__decision="refused" if s["state"] == "waiting" else None)
        spans.append({"traceId": trace, "spanId": ident(number), "parentSpanId": ident(0), "name": f"chat {s['label']}" if chat else f"execute_tool {s['name']}", "kind": 3 if chat else 1,
                      "startTimeUnixNano": nano(s["start"]), "endTimeUnixNano": nano(s["end"]), "status": code(s["state"]), "attributes": more})
    return {"resourceSpans": [{"resource": {"attributes": facts(service__name="rattleos")}, "scopeSpans": [{"scope": {"name": "rattleos.traces"}, "spans": spans}]}]}
