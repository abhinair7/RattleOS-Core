"""Agents that work on one task while someone watches. The Rust engine runs the loop, and the Rattle kernel decides each use of a tool.

A setup says which model, documents, tables, web sites and connections an agent has. It runs when a person starts it and ends with
an answer. A change, a call to a connection that isn't only reading, and a web page after company data was read, wait for a person.
"""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request

from apps.business import OPERATIONS
from infra.decoys import STOP

from . import builder, front, ground
from .bases import ENGINE, ask as engine
from .connections import APPS
from .meter import here
from .model_queue import models as inference
from .placement import OLLAMA
from .policy import HOST
from .tower import claims
from .workbench import replace

APP, SILENT = "agents", 60
SAID = "\n\nWhat the records say:\n"
SITE = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
BASE = "You work for {company} and keep politics out of it. Answer in plain, short sentences. Never guess a fact or a figure."
# Each: what it is, the words that point to it, its instructions, and the settings that differ from USUAL.
USUAL = {"way": "both", "count": 6, "size": 1200, "rerank": False, "steps": 8, "seconds": 600, "temperature": 0.2, "top_p": 1, "max_tokens": 1500, "context": 16384, "think": False, "search": True}
CASES = [
    ("search", "Answer questions from documents", "document policy handbook manual procedure answer question search knowledge",
     "Answer from the documents. If they don't say it, say so. If two disagree, give both and say which is newer.", {"temperature": 0, "uses": ["documents"]}),
    ("support", "Draft replies to customers", "customer customers reply replies support ticket tickets complaint complaints email emails question answer refund",
     "Draft a reply to the customer's message that a person can send. Keep promises, prices and dates to what the documents and tables say, and list what a person has to check before sending.", {"temperature": 0.4, "uses": ["documents", "tables"]}),
    ("helpdesk", "Help staff with IT problems", "it helpdesk help desk laptop password vpn printer login access software computer network wifi",
     "Help a colleague with an IT problem. Give one step at a time from the documents. Say when IT staff have to take over. Never ask for a password.", {"uses": ["documents"]}),
    ("contract", "Review a contract or terms", "contract contracts clause clauses terms agreement nda legal liability warranty supplier review risk",
     "Compare the text with the company's documents. List each clause that differs or carries risk, quote it exactly and name its page. This is a first read for a person who knows the law, not legal advice.", {"temperature": 0, "count": 10, "size": 1800, "rerank": True, "steps": 12, "max_tokens": 3000, "uses": ["documents"]}),
    ("matching", "Compare invoices, orders and deliveries", "invoice invoices match matching purchase order orders po delivery receipt price quantity difference compare reconcile accounts payable",
     "Compare what was ordered, delivered and billed. List each difference with both figures and where they stand. Don't call a difference a mistake unless the sources show it.", {"temperature": 0, "steps": 14, "uses": ["documents", "tables"]}),
    ("machine", "Find the cause of a machine fault", "machine machines fault breakdown stop cause maintenance repair spindle vibration temperature error alarm mill lathe oven troubleshoot",
     "Help find the cause of a fault. Look at earlier readings and the manuals. Give likely causes in order, what speaks for each, and how to check it safely. A person decides what is done to the machine.", {"steps": 12, "uses": ["documents", "tables"]}),
    ("quality", "Write a quality report", "quality report scrap defect defects nonconformity ncr inspection audit batch lot deviation 8d",
     "Write a quality report: what happened, how much is affected, likely causes, and what is still unknown. Give the source of every figure.", {"temperature": 0.1, "steps": 12, "max_tokens": 2500, "uses": ["documents", "tables"]}),
    ("entry", "Put information into a table", "enter entry extract form forms fill table spreadsheet list copy type data add rows record paper scan",
     "Read the text and add what it says to the table, one row for each item. Leave a field empty if the text doesn't say it. Never invent a value.", {"temperature": 0, "steps": 20, "uses": ["documents", "tables"]}),
    ("research", "Research on chosen web sites", "research web website websites internet market competitor competitors news supplier suppliers prices read sites compare",
     "Read the web pages you may open and write a short summary. Give the address behind each fact, and say what you couldn't find.", {"temperature": 0.3, "steps": 16, "max_tokens": 2500, "uses": ["web"]}),
]
# What companies also sell agents for, and Rattle OS doesn't do. Said before anyone sets one up.
GAPS = [
    (r"\b(phone|call centre|call center|voice ?mail|answer(s|ing)? (the )?calls?)\b", "It can't make or take phone calls."),
    (r"\b(click|browse|log ?in to|fill (in|out) (the |a )?(web|online)|book (a |the )?(flight|hotel|room))\b", "It can read web pages, but can't click or fill in forms on them."),
    (r"\b(every (day|night|hour|week|morning|monday)|each (day|night|morning|week)|daily|weekly|nightly|overnight|automatically|whenever|24/7|around the clock)\b", "It works when someone starts it. It can't run on a schedule or by itself."),
    (r"\b(send(s|ing)?|e-?mail(s|ed)? (them|the customers?|back))\b", "It writes drafts. It can send something only through a connection that you add, and asks you each time."),
    (r"\b(images?|photos?|pictures?|videos?|drawings?|cad)\b", "It reads text, and doesn't look at pictures or drawings."),
    (r"\b(code|coding|bug|repository|github|pull request|refactor\w*)\b", "For work on code, use Claude Code or Codex under Tools."),
]


def both(names):
    return " and ".join(names)


def roots(text):
    """Words without their endings, so that "stopping" and "stops" are the same."""
    cut = (re.sub(r"(ing|ed|es|s|e)$", "", w) if len(w) > 3 else w for w in re.findall(r"[a-z0-9]+", text.lower()))
    return {re.sub(r"(.)\1$", r"\1", w) for w in cut}


def suggest(text):
    """The kind of agent that suits a described problem, with its settings."""
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError("Describe the problem in at most 4,000 characters.")
    words = roots(text)
    ranked = sorted(CASES, key=lambda c: -len(words & roots(c[2])))
    fits = [c for c in ranked if words & roots(c[2])] or [CASES[0]]
    return {"text": text.strip(), "cases": [shown(c) for c in fits[:3]], "gaps": [said for pattern, said in GAPS if re.search(pattern, text.lower())]}


def simpler(text):
    """What does the same without an agent, if the Builder knows this kind of problem and comes to that. An agent is a choice."""
    try:
        said = builder.think({"talk": None, "text": text, "here": {"models": 1}})
        best = next(w for w in said["ways"] if w["id"] == said["best"])
    except (ValueError, KeyError, StopIteration, OSError, subprocess.SubprocessError):
        return None
    return None if best["id"] in ("agent", "none") else {"name": best["name"], "of": round(best["wins"] * 100), "text": text.strip()[:1000]}


def shown(case):
    ident, name, _, rules, differs = case
    return {"id": ident, "name": name, "rules": rules, **{**USUAL, **differs}}


def detail(asked, field, value):
    """A line of what is asked for, and what stands there now. The yes counts only while that is still so."""
    text = lambda v: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    was = asked.get("was")
    return [field, text(value) + (f" (now {text(was[field]) if was[field] not in (None, '') else 'empty'})" if isinstance(was, dict) and field in was else "")]


def between(body, name, low, high, whole=True):
    value = body.get(name, USUAL.get(name))
    if type(value) not in ((int,) if whole else (int, float)) or not low <= value <= high:
        raise ValueError(f"{name.replace('_', ' ').capitalize()} has to be {'a whole number ' if whole else ''}between {low:,} and {high:,}.")
    return value


class Agents:
    def __init__(self, desk, address=OLLAMA):
        self.desk, self.ollama = desk, address
        self.lock, self.child, self.run, self.why = threading.RLock(), None, None, None
        self.turns, self.same, self.indexes = [], None, {}
        self.room = None  # Copies of pages for searching. They go when Rattle OS ends or a rule of a document changes.
        self.kinds = {}
        self.pins = {}

    # What there is to choose from

    def embedders(self):
        """Models on this computer that turn text into numbers by its meaning."""
        try:
            with urllib.request.urlopen(f"{self.ollama}/api/tags", timeout=2) as answer:
                held = json.loads(answer.read(4_000_000))["models"]
            for m in held:
                if m["name"] not in self.kinds:
                    asked = urllib.request.Request(f"{self.ollama}/api/show", json.dumps({"model": m["name"]}).encode(), {"Content-Type": "application/json"})
                    with urllib.request.urlopen(asked, timeout=3) as answer:
                        self.kinds[m["name"]] = json.loads(answer.read(16_000_000)).get("capabilities") or []
            return [m["name"] for m in held if self.desk.bases.stays(m) and "embedding" in self.kinds[m["name"]] and not self.desk.bounds.against({"id": m["name"], "remote": False})]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def models(self):
        """Models on this computer and on the person's own servers. Those that can't use tools are left out."""
        unfit = {name for name, can in self.kinds.items() if can and "tools" not in can}
        return [m for m in self.desk.choices() if m["place"] != "cloud" and m["id"] not in unfit]

    def view(self):
        best = self.desk.tune.setting()
        if best and best.get("documents") != self.desk.tune.mark(self.desk.documents.readable(APP, False)):
            best = None
        return {
            "pins": self.bookmarks(), "queue": inference.status(),
            "embedders": self.embedders(), "best": best, "cases": [shown(c) for c in CASES], "run": self.run, "stopped": self.desk.halted(), "follows": bool(self.turns),
            "models": [{k: m[k] for k in ("id", "label", "place", "remote")} for m in self.models()],
            "documents": [{"id": d["id"], "name": d["name"], "stays": bool(d["stays"]), "apps": d["apps"], "may": APP in d["apps"]} for d in self.desk.documents.view()["rows"]],
            "bases": [{"id": b["id"], "name": b["name"], "tables": [{"name": t["name"], "rows": t["rows"]} for t in b["tables"]]} for b in self.desk.bases.view()["bases"]],
            "connections": [c["name"] for c in self.desk.links.view()["connections"] if c["says"][APP] == 1],
        }

    def memory(self, allowed, now, action=None, source=None, note=""):
        """Personal annotations stay on this computer. Only the original document can be selected for inference."""
        docs = self.desk.documents
        if not docs.file.exists() and not action:
            return []
        with docs.lock, closing(docs.open()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM agent_memory WHERE expires<=?", (now,))
            if action:
                ident, page = source
                if action == "unpin":
                    db.execute("DELETE FROM agent_memory WHERE document=? AND page=?", source)
                else:
                    if not isinstance(note, str) or len(note) > 1000:
                        raise ValueError("Use at most 1,000 characters for your note.")
                    current = db.execute("SELECT apps FROM documents JOIN pages ON document=id WHERE id=? AND page=?", source).fetchone()
                    if ident not in allowed or not current or APP not in json.loads(current["apps"]):
                        raise ValueError("That source is unavailable.")
                    if action == "remember":
                        if db.execute("SELECT count(*) FROM agent_memory").fetchone()[0] >= 100:
                            raise ValueError("Remove an older note first. You can keep 100.")
                        db.execute("INSERT INTO agent_memory VALUES(?,?,?,?,?) ON CONFLICT(document,page) DO NOTHING",
                                   (ident, page, note.strip(), now, now + 30 * 86400))
                    elif not db.execute("UPDATE agent_memory SET note=? WHERE document=? AND page=?", (note.strip(), ident, page)).rowcount:
                        raise ValueError("The note expired or was removed.")
            rows = db.execute("SELECT m.*, d.name, d.apps FROM agent_memory m JOIN documents d ON d.id=m.document ORDER BY saved DESC").fetchall()
            db.commit()
        return [dict(id=f'kept-{r["document"]}-{r["page"]}', durable=True,
                     **{k: r[k] for k in ("document", "name", "page", "note", "saved", "expires")})
                for r in rows if r["document"] in allowed and APP in json.loads(r["apps"])]

    def bookmarks(self, body=None):
        """Save a cited page only when a person requests it."""
        allowed = set(self.desk.documents.readable(APP, False))
        now = time.time()
        action = body and body["do"]
        key = body and body.get("id")
        if action in ("annotate", "unpin") and isinstance(key, str) and re.fullmatch(r"kept-[0-9]{1,18}-[0-9]{1,18}", key):
            source = tuple(map(int, key.split("-")[1:]))
            durable = self.memory(allowed, now, action, source, body.get("note", ""))
        else:
            durable = self.memory(allowed, now)
        with self.lock:
            self.pins = {k: v for k, v in self.pins.items() if v["expires"] > now and v["document"] in allowed}
            if action in ("pin", "remember"):
                run = self.run
                if not run or run["busy"] or run.get("failed") or run["id"] != body.get("run"):
                    raise ValueError("Choose a source from the latest finished answer.")
                source = next((s for s in run["sources"] if s["number"] == body.get("number")), None)
                if not source or source["document"] not in allowed:
                    raise ValueError("That source is unavailable.")
                key = f'{source["document"]}-{source["page"]}'
                if action == "remember":
                    durable = self.memory(allowed, now, action, (source["document"], source["page"]), body.get("note", ""))
                    self.pins.pop(key, None)
                    return durable + list(self.pins.values())
                if key not in self.pins and len(self.pins) >= 20:
                    raise ValueError("Remove a saved page first. You can keep 20 at a time.")
                self.pins[key] = dict(id=key, saved=now, expires=now + 3600,
                                      **{k: source[k] for k in ("document", "name", "page")})
            elif action == "unpin" and isinstance(key, str):
                self.pins.pop(key, None)
            elif action == "annotate" and not any(p["id"] == key for p in durable):
                raise ValueError("That note is unavailable.")
            return durable + list(self.pins.values())

    @staticmethod
    def inspect(check, run):
        if run.get("failed") or run.get("stopped") or not run.get("answer"):
            return "The run did not finish."
        if any(r["verified"] is not True for r in run.get("receipts", [])):
            return "A write completed but could not be verified. Review the row before retrying."
        if check == "write" and not run.get("confirmed_rows"):
            return "The database confirmed no row changes. Check the steps above."
        if any(step["state"] in ("failed", "refused") for step in run["steps"]):
            return "A step failed or was refused. Review the steps above."
        if check == "quote":
            answer = " ".join(run["answer"].split())
            for s in run["sources"]:
                for quote, number in re.findall(r'["“]([^"”]{12,500})["”] *\[([0-9]+)\]', answer):
                    if str(s["number"]) == number and quote in " ".join(s["text"].split()):
                        return ""
            return "No matching quotation with a numbered source. Check the cited passage."
        return ""

    def do(self, body):
        what = body.get("do")
        if what in ("pin", "unpin", "remember", "annotate"):
            return {"pins": self.bookmarks(body)}
        if what == "suggest":
            said = suggest(body.get("text"))
            return {**said, "simpler": simpler(said["text"])}
        if what == "start":
            return self.start(body)
        if what == "spawn":
            return front.spawn(self.desk, body)
        if what == "decide":
            return self.decide(body)
        if what == "stop":
            self.stop("You stopped it.")
            return {"run": self.run}
        if what == "run":
            return {"run": self.run, "stopped": self.desk.halted()}
        raise ValueError("Unknown request")

    # One run

    def start(self, body):
        text, rules = body.get("ask"), body.get("rules")
        if not isinstance(text, str) or not text.strip() or len(text) > 20_000:
            raise ValueError("Give it a task of at most 20,000 characters.")
        if not isinstance(rules, str) or not rules.strip() or len(rules) > 8000:
            raise ValueError("Write its instructions in at most 8,000 characters.")
        if self.desk.halted():
            raise ValueError("All AI is stopped. Start it again first.")
        if not ENGINE.is_file() or not HOST.is_file():
            raise ValueError("The engine or the Rattle kernel isn't built here. Run make engine and make host.")
        company = self.desk.ready()
        if not company:
            raise ValueError("Set up the company first.")
        chosen = self.desk.chosen(APP, body.get("model"), body.get("consent") is True)
        if chosen["place"] == "cloud":
            raise ValueError("Pick a model on this computer or on your own server.")
        facts, others = body.get("facts") or "", body.get("others") or []
        if not isinstance(facts, str) or len(facts) > 20_000 or not isinstance(others, list):
            raise ValueError("Give it a task of at most 20,000 characters.")
        if facts and body.get("veil") is not True and self.desk.veiled(chosen["remote"]):
            raise ValueError("What the records say was put together for a model on this computer. Use a model here.")
        if facts and chosen["remote"] and (names := self.desk.names(facts)):
            raise ValueError(f"What the records say about this names {names[0]}, which stays on this computer. Use a model here.")
        holds = bool(self.desk.carried(body, chosen["remote"], text, rules)) or bool(facts)
        job = {"name": "Agent", "subject": APPS[APP], "ask": f"{text.strip()}{SAID}{facts}" if facts else text.strip(), "rules": rules.strip() if body.get("ground") else f"{BASE.format(company=company['name'])}\n{rules.strip()}", "approve": "changes",
               "limits": {"steps": between(body, "steps", 0, 40), "seconds": between(body, "seconds", 30, 3600), "context": between(body, "context", 2048, 262_144)}, "model": {"model": chosen["id"], **self.model(chosen, body)}}
        job["bases"] = self.tables(body.get("tables") or {})
        if body.get("hosts"):
            self.desk.pages(APP)
            job["web"] = {"hosts": self.sites(body["hosts"])}
        wanted = body.get("documents") or []
        readable = set(self.desk.documents.readable(APP, chosen["remote"]))
        if not isinstance(wanted, list) or not set(wanted) <= readable:
            raise ValueError("A document that you picked may not be read by agents with this model. Pick again.")
        pages = body.get("pages", [])
        if not isinstance(pages, list) or not all(isinstance(k, str) for k in pages):
            raise ValueError("Choose saved pages from the list.")
        if pages:
            self.selected_pages(pages, wanted)
        # Of the company's own records, only the kinds that were picked, and only to read.
        records = body.get("records") or []
        if not isinstance(records, list) or not set(records) <= set(front.READS) & self.desk.allowed():
            raise ValueError("Pick records that an AI may read. Rules shows which.")
        if records and chosen["remote"] and (names := self.desk.names(text)):
            raise ValueError(f"This names {names[0]}, which stays on this computer. Use a model here.")
        check = body.get("check", "")
        if check not in ("", "quote", "write"):
            raise ValueError("Choose an available check.")
        if check == "quote":
            if not wanted:
                raise ValueError("Choose a document to quote first.")
            job["rules"] += '\nInclude an exact quotation of 12 to 500 characters in double quotes and cite its passage as [1] or the corresponding number.'
        if check == "write" and not any({"edit", "add"} & set(a) for b in job["bases"] for a in b["allow"].values()):
            raise ValueError("Choose a table that allows changes first.")
        # A follow-up is told what was said before only if nothing else about the agent changed.
        same = hashlib.sha256(json.dumps([{k: v for k, v in job.items() if k != "ask"}, sorted(wanted), sorted(pages), sorted(records), body.get("connections") is True], sort_keys=True).encode()).hexdigest()
        with self.lock:
            if self.run and self.run["busy"]:
                raise ValueError("An agent is still working. Stop it first.")
            follows = body.get("follow") is True and same == self.same
            if not follows:
                self.turns = []
            self.same, self.why = same, None
            job["history"], job["holds"] = list(self.turns), holds
            job["records"], job["others"] = sorted(set(records)), [m for m in self.models() if m["id"] in others and not m["remote"]]
            job["ground"] = body.get("ground") if isinstance(body.get("ground"), dict) else None
            run = self.run = {"check": check, "reads": job["records"], "id": secrets.token_hex(8), "ask": text.strip(), "model": chosen["label"], "busy": True, "steps": [], "waiting": None, "answer": "", "sources": [], "began": time.time(), "follows": follows,
                              # Whose notes are weighed, for whoever watches: only the ones that were really asked.
                              "heard": ground.whom(facts) if (g := body.get("ground")) and not g["ours"] else []}
        threading.Thread(target=self.work, args=(job, run, body, chosen, sorted(wanted)), daemon=True).start()
        return {"run": run}

    # A model that is listed may still not answer, because it doesn't fit or its runner hangs. So if no word comes for a while, the next
    # one takes the job. How long each took to its first word is kept, so that the next job begins with the quickest.

    def tried(self):
        try:
            return json.loads((self.desk.profile / "awake.json").read_text())
        except (OSError, ValueError):
            return {}

    def awake(self, models):
        """The models in the order in which they are asked: those that were measured, the best for this computer first, then those
        that answered, the quickest first, then new ones, then the silent."""
        held, timed = self.tried(), self.desk.paces()
        return sorted(models, key=lambda m: (3, 0) if (was := held.get(m["id"])) and not was["ok"] else (0, 0) if m["id"] in timed else (2, 0) if was is None else (1, was["seconds"]))

    def attempt(self, one, job, run, body, wanted, turn):
        """Whether this model said anything. If not, nothing of the run has happened yet."""
        began, run["first"], run["away"] = time.time(), None, one["remote"]
        job["model"] = {**self.desk.meter.way("agents", one, "Task", run["id"], turn.stood, **self.model(one, body)), **({"aloud": True, "patience": SILENT} if one["place"] == "here" else {})}
        self.once(job, run, wanted, turn)
        said = bool(run["first"] or run["steps"] and any(s["id"] for s in run["steps"]) or not run.get("failed"))
        if one["place"] == "here" and not self.why:
            replace(self.desk.profile / "awake.json", {**self.tried(), one["id"]: {"ok": said, "seconds": round((run["first"] or time.time()) - began, 1), "at": int(began)}})
        return said

    def model(self, chosen, body):
        """How a model is to answer. Where it is asked, and with which pass, comes from the meter when the run begins."""
        out = {"temperature": between(body, "temperature", 0, 2, False), "top_p": between(body, "top_p", 0.01, 1, False), "max_tokens": between(body, "max_tokens", 64, 32_000), "seconds": 300}
        return out if chosen["place"] == "server" else {**out, "context": between(body, "context", 2048, 262_144), "think": body.get("think") is True}

    def tables(self, wanted):
        held = {b["id"]: b for b in self.desk.bases.view()["bases"]}
        out = []
        for ident, tables in wanted.items():
            names = {t["name"] for t in held.get(ident, {}).get("tables", [])}
            if not isinstance(tables, dict) or not set(tables) <= names or not all(isinstance(may, list) and set(may) <= {"find", "add", "edit"} for may in tables.values()):
                raise ValueError("A table that you picked isn't there any more. Pick again.")
            allow = {name: sorted(set(may) | {"find"}) for name, may in tables.items() if may}
            if allow:
                out.append({"id": ident, "name": held[ident]["name"], "file": str(self.desk.bases.folder / ident / "data.sqlite"), "allow": allow})
        return out

    @staticmethod
    def sites(hosts):
        hosts = [str(x).strip().lower().removeprefix("https://").split("/")[0] for x in hosts][:20] if isinstance(hosts, list) else [""]
        for host in hosts:
            if not SITE.fullmatch(host):
                raise ValueError(f"{host[:80] or 'That'} isn't the name of a web site. Write it like example.com.")
        return hosts

    def selected_pages(self, keys, wanted):
        if not keys:
            return {}
        available = {p["id"]: p for p in self.bookmarks()}
        selected = {}
        for key in keys:
            pin = available.get(key)
            if not pin or pin["document"] not in wanted:
                raise ValueError("A saved page expired or is no longer available. Select the sources again.")
            selected.setdefault(pin["document"], []).append(pin["page"])
        return selected

    def index(self, wanted, body, run):
        """Read the documents in for searching. The same choice is read in only once."""
        embed = body.get("embed")
        if embed and embed not in self.embedders():
            raise ValueError("That embedding model isn't on this computer. Pick another one.")
        size = between(body, "size", 200, 8000)
        meanings = {"embed": self.desk.meter.way(run.get("app", APP), here(embed), "Search", run["id"])} if embed else {}
        with closing(self.desk.documents.open()) as db:
            documents = [{"id": d["id"], "name": d["name"], "sha": d["sha"], "pages": [{"page": p["page"], "text": p["text"]} for p in db.execute("SELECT page, text FROM pages WHERE document=? ORDER BY page", (d["id"],))]}
                         for d in db.execute(f"SELECT id, name, sha FROM documents WHERE id IN ({','.join('?' * len(wanted))}) ORDER BY id", wanted)]
        selected = self.selected_pages(body.get("pages"), wanted)
        for doc in documents:
            if doc["id"] in selected:
                doc["pages"] = [p for p in doc["pages"] if p["page"] in selected[doc["id"]]]
                if not doc["pages"]:
                    raise ValueError("The saved page is no longer available.")
        key = hashlib.sha256(json.dumps([[d["id"], d["sha"], d["name"]] for d in documents] + [size, embed, selected]).encode()).hexdigest()[:24]
        if key not in self.indexes:
            step = {"id": "read", "label": f"Reading in {len(documents)} document{'s' * (len(documents) != 1)}", "state": "running"}
            run["steps"].append(step)
            self.room = self.room or tempfile.mkdtemp(prefix="rattleos-agents-")
            place = Path(self.room) / key
            made = engine(place, {"do": "index", "documents": documents, "size": size, "overlap": size // 8, **meanings}, 1800)
            step.update(state="done", said=f"{made['passages']:,} passages")
            self.indexes[key] = place
        way = body.get("way") if embed else "words"
        if way not in ("words", "meaning", "both"):
            raise ValueError("Pick how it searches.")
        return {"index": str(self.indexes[key]), "only": wanted, "way": way, "steps": body.get("search") is not False, "rerank": body.get("rerank") is True, "count": between(body, "count", 1, 30), **meanings}

    def work(self, job, run, body, chosen, wanted):
        kept = self.desk.tower.begin("agents", run["ask"], run["model"], wanted)
        check, turn = run["check"], inference.turn("Agent", not chosen["remote"], cancelled=lambda: bool(self.why), state=run)
        self.turn = turn
        route = self.desk.profile / f"agent-{run['id']}.json"
        try:
            turn.take()
            if wanted:
                job["knowledge"] = self.index(wanted, body, run)
            others = job.pop("others")
            if records := job.pop("records"):
                job["servers"] = [self.own(route, records, chosen, run)]
            if body.get("connections") is True:
                # The gate can't see what the engine reads, so it is told to expect everything that this agent could have read.
                talk = ["--run", run["id"], "--seen", "outside", *(["records"] if wanted or job.get("servers") or job["bases"] or job["history"] or job["holds"] else [])]
                # A tool skips the wait only if it said that it reads when a person allowed it. The gate hides it once it says anything else.
                reading = self.desk.links.reading()
                job["servers"] = [*job.get("servers", []), *({"id": ident, "name": self.desk.named(ident), "words": words, **reading[ident]} for ident, words in self.desk.links.config(APP, talk).items())]
            silent, basis = [], job.pop("ground", None)
            for one in [chosen, *others]:
                run["model"] = one["label"]
                if silent:
                    run.update(answer="", failed=False)
                    run["steps"].append({"id": "", "label": f"{both(silent)} didn’t answer, so {one['label']} does it.", "state": "note"})
                if self.attempt(one, job, run, body, wanted, turn) or self.why:
                    if basis and not self.why and not run.get("failed"):
                        self.stands(one, job, run, body, wanted, turn, basis)
                    break
                silent.append(one["label"])
            else:
                if len(silent) > 1:
                    run["answer"] = f"{both(silent)} didn’t answer."
            if self.why:
                raise RuntimeError(self.why)
            if not run["answer"] and not run.get("failed"):
                raise RuntimeError("The agent ended without an answer.")
        except Exception as error:  # Whatever went wrong, the page has to say so.
            run.update(answer=self.why or str(error)[-400:], failed=True)
        finally:
            route.unlink(missing_ok=True)
            turn.over()
            self.desk.meter.over(run["id"])
            with self.lock:
                child, self.child = self.child, None
                if child:
                    child.stdout.close()
                    try:
                        child.stdin.close()
                    except OSError:
                        pass
                for step in run["steps"]:
                    if step["state"] in ("running", "waiting"):
                        step["state"] = "failed"
                if check:
                    run["issue"] = self.inspect(check, run)
                run.update(busy=False, queued=False, waiting=None, took=time.time() - run["began"])
            run["end"] = "stopped" if self.why else "failed" if run.get("failed") else self.desk.tower.proof(run)
            self.desk.tower.over(kept, run["end"])

    def owes(self, text):
        """Which customers and suppliers a sentence names, as (kind, name)."""
        return [(c["kind"], c["names"][0]) for c in self.desk.called(text) if c["kind"] in ("customer", "supplier")]

    def stands(self, one, job, run, body, wanted, turn, basis):
        """Hold an answer against what it was given. Its sums are worked out again here, and a wrong one, or a figure that stands on nothing, sends
        it back once. After that the person gets the records in its place."""
        asked, run["near"], run["trade"] = job["ask"], basis["near"], not basis["ours"] and not basis.get("talk")
        for last in (False, True):
            work, said = ground.parted(run["answer"])
            work, right, wrong = ground.sums(work)
            said, more, also = ground.sums(said)
            odd = [x for x in ground.loose(run.get("unseen"), " ".join([asked, job["rules"], *(f"{x:.4f}" for x in right + more)])) if x in said] + ground.weekdays(said)
            wrong_way = ground.turned(said, self.owes, asked) if basis["ours"] else []
            upside = ground.upside(said)
            odd += wrong_way + upside
            run.update(answer=said, working=work, unseen=odd)
            again = "Working, with its sums corrected, so use it as it stands:\n" + work if wrong and not last else \
                f"An earlier answer said {wrong_way[0]}. That is the wrong way round: this is a customer, who owes the company." if wrong_way else f"An earlier answer said “{upside[0]}”, and that is the wrong way round. Compare again, and let the answer follow from it." if upside else f"An earlier answer used {', '.join(odd)}, which stands nowhere above. Use only figures from above, write down each calculation, or say that you don't have it." if odd and basis["ours"] else ""
            if not again:
                break
            if last:
                run.update(answer="I’m not sure enough of the figures to say it." + (" This is what the records hold:\n" + "\n".join(basis["near"][:3]) if basis["ours"] else " Give them to me once more, one to a line."), unseen=[])
                break
            job["ask"] = f"{asked}\n\n{again}"
            if not self.attempt(one, job, run, body, wanted, turn) or self.why or run.get("failed"):
                return
        if basis.get("else") and any(ground.SILENT.search(t) for t in (run["answer"], run["working"])):  # Nothing here settles it, so it is asked as a question of the trade, and says so.
            job["rules"], facts = basis["else"]
            job["ask"] = f"{asked.split(SAID)[0]}{SAID}{facts}"
            run.update(heard=ground.whom(facts))
            if not self.attempt(one, job, run, body, wanted, turn) or self.why or run.get("failed"):
                return
            work, said = ground.parted(run["answer"])
            run.update(answer="Your papers and records say nothing about it. In general: " + said, working=work, unseen=[], trade=True)
        if run["trade"] and (heard := ground.whom(job["ask"])):
            run["working"] = f"I asked my {'specialist' if len(heard) == 1 else 'specialists'} for {' and '.join(heard)}.\n{run['working']}".strip()
        with self.lock:
            self.turns = [*self.turns[:-2], {"role": "user", "text": asked}, {"role": "assistant", "text": run["answer"]}]

    def once(self, job, run, wanted, turn):
        """The engine works on the job until it has an answer or gives up."""
        with self.lock:
            if self.why:
                raise RuntimeError(self.why)
            if self.desk.halted() or not set(wanted) <= set(self.desk.documents.readable(APP, run["away"])):
                raise RuntimeError("The rules changed before it started. Start it again.")
            child = self.child = subprocess.Popen([str(ENGINE), "agent", str(HOST)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        child.stdin.write(json.dumps({**job, "homes": self.desk.bases.homes([b["id"] for b in job["bases"]])}) + "\n")  # With passwords, so only here.
        child.stdin.flush()
        for line in child.stdout:
            event = json.loads(line)
            asked = event.get("ask")
            if self.desk.security.stopped(run["id"], "engine", {"name": asked["tool"], "arguments": asked["input"]} if asked else None):
                self.stop(STOP)
                break
            if asked:
                turn.rest()
            self.see(event, run, job, wanted)
        child.wait()
        child.stdout.close()

    def own(self, route, records, chosen, run):
        """The company's records behind a gate of this run's own. For this agent no other operation exists, so it can't ask for one."""
        with self.desk.rules:
            self.desk.write_routes(route, [{"name": n, "arguments": "*"} for n in records if n in self.desk.allowed()], veil=self.desk.veiled(chosen["remote"]), only=records, away=chosen["remote"])
        return {"id": "business", "name": "Records", "words": self.desk.gate(route, ["--run", run["id"], "--seen", "outside", "records"]), "remote": False, "reads": records}

    def see(self, event, run, job, wanted):
        """One event of the engine."""
        if "step" in event:
            own = event["step"].get("tool", "").partition("business__")[2]
            run["steps"].append({"id": event["step"]["id"], "label": OPERATIONS[own][2] if own in OPERATIONS else event["step"]["label"], "state": "running"})
        elif "ask" in event:
            asked = event["ask"]
            step = next(s for s in reversed(run["steps"]) if s["id"] == asked["id"])
            step["state"] = "waiting"
            server, _, tool = asked["tool"].partition("__")
            values = asked["input"].get("values") if asked["tool"] in ("add_row", "change_row") else asked["input"]
            details = [detail(asked, k, v) for k, v in (values if isinstance(values, dict) else {}).items()]
            run["waiting"] = {"id": asked["id"], "label": asked["label"], "details": details or [["Sends", "Nothing"]], "changes": asked["tool"] in ("add_row", "change_row"), "at": time.time(), "left": asked.get("left") or [], "doubt": asked.get("doubt") or []}
            if tool:
                run["card"] = {"name": tool, "arguments": asked["input"], "server": server, "app": APP, "from": wanted}
        elif "changed" in event:
            receipt = event["changed"]
            run.setdefault("receipts", []).append({k: receipt.get(k) for k in ("table", "row", "verified")})
            run["changed"] = run.get("changed", 0) + 1
            if receipt.get("verified") is True:
                run["confirmed_rows"] = run.get("confirmed_rows", 0) + 1
        elif "done" in event:
            done = event["done"]
            step = next(s for s in reversed(run["steps"]) if s["id"] == done["id"])
            step.update(state=done.get("state") or ("done" if done.get("ok") else "failed"), said=done["said"])
        elif "room" in event:
            run["room"], run["draft"] = event["room"], ""
        elif "more" in event:
            run["first"], run["draft"] = run["first"] or time.time(), run.get("draft", "") + event["more"]
        elif "note" in event or "say" in event:
            run["steps"].append({"id": "", "label": event.get("note") or event["say"], "state": "note"})
        elif "answer" in event:
            run["claims"] = not run.get("changed") and claims(event["answer"])
            run.update({k: event[k] for k in ("answer", "read", "wrote", "stopped", "unseen", "aside", "saved")}, sources=self.desk.documents.traced([{k: s[k] for k in ("number", "document", "name", "page", "text")} for s in event["sources"]]))
            with self.lock:
                self.turns = (job["history"] + [{"role": "user", "text": job["ask"]}, {"role": "assistant", "text": event["answer"]}])[-12:]
        elif "error" in event:
            run.update(answer=event["error"], failed=True)

    def decide(self, body):
        """A person's yes or no to exactly what was shown."""
        with self.lock:
            run, child = self.run, self.child
            if not run or not run["waiting"] or run["waiting"]["id"] != body.get("id") or run["id"] != body.get("run") or not child:
                raise ValueError("That has already been decided.")
            if self.desk.security.stopped(run["id"]):
                run.pop("card", None)
                run["waiting"] = None
                self.stop(STOP)
                raise ValueError(STOP)
            if type(body.get("approve")) is not bool:
                raise ValueError("Choose yes or no.")
            yes, said, card = body.get("approve") is True, {}, run.pop("card", None)
            next(s for s in reversed(run["steps"]) if s["id"] == body["id"])["state"] = "running"
            run["waiting"] = None
        if yes and card:
            try:
                failed, text = self.desk.once({**card, "run": run["id"]})
                said = {"failed": failed, "said": text}
            except Exception as error:
                said = {"failed": True, "said": str(error)[-300:]}
        if yes and card and not said.get("failed"):
            run["changed"] = run.get("changed", 0) + 1
        try:
            self.turn.take()
        except ValueError as error:
            self.stop(str(error))
            raise
        try:
            child.stdin.write(json.dumps({"id": body["id"], "yes": yes, **said}) + "\n")
            child.stdin.flush()
        except (OSError, ValueError):
            raise ValueError("The agent isn't running any more.") from None
        return {"run": run}

    def waiting(self):
        run = self.run
        return int(bool(run and run["waiting"]))

    def stop(self, why="Mello stopped it."):
        with self.lock:
            if self.run and self.run["busy"]:
                self.why = why
                if self.child:
                    self.child.kill()  # The gates that it started end when their input closes.

    def forget(self):
        """Rules or documents changed, so nothing that was read before is kept."""
        with self.lock:
            self.pins.clear()
            self.turns, self.same, self.indexes = [], None, {}
            if self.room:
                shutil.rmtree(self.room, ignore_errors=True)
                self.room = None

    def forgotten(self):
        """A document was removed, so an answer that may rest on it goes too."""
        self.forget()
        with self.lock:
            if self.run and not self.run["busy"]:
                self.run = None

    def close(self):
        self.stop()
        self.forget()
