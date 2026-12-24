"""Workflows: steps that a person lays out, checked before they start and run by the Rust engine (engine/src/flow.rs).

A person starts every run. The kernel decides each use of a tool, and whatever changes something waits for a yes. A
workflow is a plain JSON file that a person saves and opens, so it can be read, compared and kept with other code.
"""

import json
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
import urllib.request

from apps import business
from infra.decoys import STOP

from .agents import APP, BASE, USUAL, detail
from .bases import ENGINE
from .connections import APPS
from .model_queue import models as inference
from .policy import HOST

COMPANY = "business"
WRITES = {name for name, op in business.OPERATIONS.items() if op[1]}
STARTS = Path(__file__).with_name("flows.json")
LARGEST = 400_000
# Two worked plans. A small model copies a good shape far better than it follows rules.
SHOWN = [
    ("Someone emails to ask what they still owe. Look it up and prepare an answer that I check first.", {"name": "Answer what a customer owes", "input": "Email from the customer", "steps": [
        {"name": "Read the email", "kind": "read", "text": "Which company writes, and what do they ask?", "gives": [{"name": "customer", "kind": "text"}, {"name": "question", "kind": "text"}]},
        {"name": "Find their invoices", "kind": "invoices", "text": "", "gives": []},
        {"name": "Write the answer", "kind": "read", "text": "Answer the customer's question from their invoices, in a few friendly sentences.", "gives": [{"name": "text", "kind": "text"}]},
        {"name": "Check the answer", "kind": "approve", "text": "Is this answer right?", "gives": []}]}),
    ("Every now and then I want to know what is low in stock, in a few sentences.", {"name": "Report low stock", "input": "", "steps": [
        {"name": "Look up stock", "kind": "products", "text": "", "gives": []},
        {"name": "Write the report", "kind": "read", "text": "Say in a few sentences which products are at or under their reorder level.", "gives": [{"name": "text", "kind": "text"}]}]}),
]
# What to read out of a message before something is looked up.
KEYS = {"customers": "customer", "orders": "customer", "invoices": "customer", "products": "product", "stops": "machine", "machines": "machine"}
RULES = "Work only from what you are given."
PLAN = {"type": "object", "required": ["name", "input", "steps"], "properties": {
    "name": {"type": "string"}, "input": {"type": "string", "description": "What the person pastes in to start it. Empty if nothing."},
    "steps": {"type": "array", "minItems": 1, "maxItems": 8, "items": {"type": "object", "required": ["name", "kind", "text", "gives"], "properties": {
        "name": {"type": "string"}, "kind": {"type": "string"}, "text": {"type": "string"},
        "gives": {"type": "array", "items": {"type": "object", "required": ["name", "kind"], "properties": {"name": {"type": "string"}, "kind": {"enum": ["text", "number", "yes_no", "date", "list"]}}}}}}}}}


def engine(given, *words):
    said = subprocess.run([str(ENGINE), "flow", *words], input=json.dumps(given), capture_output=True, text=True, timeout=20)
    out = json.loads(said.stdout or "{}")
    if "error" in out or said.returncode:
        raise ValueError(out.get("error") or "The engine stopped.")
    return out


def short(name, taken):
    """A short name that sums can use, such as read_order."""
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:24] or "step"
    base = base if base[0].isalpha() and base not in ("item", "yes", "no", "and", "or", "not", "input") else f"s_{base}"
    out, n = base, 1
    while out in taken:
        n += 1
        out = f"{base}_{n}"
    taken.add(out)
    return out


def strings(value):
    """Every text inside a plan, as it is and not as JSON writes it."""
    if isinstance(value, dict):
        value = [*value, *value.values()]
    return [value] if isinstance(value, str) else [text for item in value for text in strings(item)] if isinstance(value, list) else []


NOT_TOLD = "The records refused this. Look at them here, since this workflow uses a model elsewhere that isn't told of every record."


class Flows:
    def __init__(self, desk):
        self.desk = desk
        self.lock, self.child, self.run, self.why = threading.RLock(), None, None, None
        self.reach = None  # Which documents and which model that run had. Another reach may not use what it gave.
        self.veil = False  # Whether that run's model is elsewhere, and something may not be told to it.
        self.gone = None  # A run that has to leave nothing behind.
        self.held = {}  # What each step of the last run gave, so that a run can go on from where it stopped.

    # What a step can use

    def tools(self):
        may = self.desk.allowed()
        out = [{"id": f"{COMPANY}__{name}", "label": label, "about": about, "from": "Company", "changes": changes, "asks": changes or name not in may,
                "fields": [{"name": k, "about": f.get("description", ""), "kind": f.get("type"), "choices": f.get("enum"), "needed": k in needed} for k, f in fields.items()]}
               for name, (_, changes, label, about, fields, needed) in business.OPERATIONS.items()]
        for c in self.desk.links.view()["connections"]:
            if c["says"][APP] == 1:
                out += [{"id": f"{c['id']}__{name}", "label": name.replace("_", " "), "about": t.get("about") or "", "from": c["name"], "changes": not t.get("reads"), "asks": t["mode"] != "allow" or not t.get("reads"), "fields": None}
                        for name, t in c["tools"].items() if t["mode"] != "off"]
        return out

    def view(self):
        seen = self.desk.agents.view()
        return {"run": self.run, "stopped": seen["stopped"], "models": seen["models"], "documents": seen["documents"], "bases": self.desk.bases.view()["bases"], "tools": self.tools(), "starts": json.loads(STARTS.read_text())}

    def read(self, flow):
        if not isinstance(flow, dict) or len(json.dumps(flow)) > LARGEST or not isinstance(flow.get("steps"), list) or not all(isinstance(s, dict) for s in flow["steps"]) or not all(isinstance(f, dict) for f in flow.get("input") or []):
            raise ValueError("This isn't a workflow file.")
        return flow

    def check(self, body):
        flow = self.read(body.get("flow"))
        said = engine(flow, "check")
        wrong, tools = said.get("wrong", []), {t["id"]: t for t in self.tools()}
        tables = {(b["id"], t["name"]) for b in self.desk.bases.view()["bases"] for t in b["tables"]}
        say = lambda step, what: wrong.append({"step": step.get("id", ""), "says": what})
        for s in flow["steps"]:
            given = s.get("with") if isinstance(s.get("with"), dict) else {}
            if s.get("kind") == "tool" and s.get("tool"):
                tool = tools.get(s["tool"])
                if not tool:
                    say(s, "What it uses isn't here, or workflows may not use it.")
                for f in (tool or {}).get("fields") or []:
                    if f["needed"] and given.get(f["name"]) in (None, "", []):
                        say(s, f"Fill in “{f['name'].replace('_', ' ')}”.")
            if s.get("kind") in ("rows", "add", "change") and given.get("table") and (s.get("base"), given["table"]) not in tables:
                say(s, "That table isn't there.")
        return {**said, "ok": not wrong, "wrong": wrong}

    # A run

    def start(self, body):
        flow, given = self.read(body.get("flow")), body.get("given") or {}
        if self.desk.halted():
            raise ValueError("All AI is stopped. Start it again first.")
        if not ENGINE.is_file() or not HOST.is_file():
            raise ValueError("The engine or the Rattle kernel isn't built here. Run make engine and make host.")
        company = self.desk.ready()
        if not company:
            raise ValueError("Set up the company first.")
        said = self.check(body)
        if not said["ok"]:
            raise ValueError(f"{len(said['wrong'])} thing{'s' * (len(said['wrong']) != 1)} to fix first: {said['wrong'][0]['says']}")
        if not isinstance(given, dict) or any(not isinstance(v, (str, int, float)) or len(str(v)) > 200_000 for v in given.values()):
            raise ValueError("What it starts with is too long.")
        for f in flow.get("input") or []:
            if not f.get("optional") and not str(given.get(f["name"], "")).strip():
                raise ValueError(f"Fill in “{f.get('label') or f['name']}” first.")
        kinds = {s["kind"] for s in flow["steps"]}
        job = {"flow": flow, "given": {f["name"]: given.get(f["name"]) for f in flow.get("input") or []}, "name": flow.get("name") or "Workflow", "subject": APPS[APP], "approve": "changes", "bases": self.tables(flow), "model": {},
               "rules": f"{BASE.format(company=company['name'])}\n{RULES}"}
        chosen = None
        if "ask" in kinds:
            chosen = self.desk.chosen(APP, body.get("model"), body.get("consent") is True)
            if chosen["place"] == "cloud":
                raise ValueError("Pick a model on this computer or on your own server.")
            job["model"] = self.desk.agents.model(chosen, {**USUAL, "temperature": 0, "max_tokens": 2000, "context": 8192})
        remote = bool(chosen and chosen["remote"])
        self.desk.carried(body, remote, *map(str, given.values()), *strings(flow))
        wanted = body.get("documents")
        readable = self.desk.documents.readable(APP, remote)
        wanted = sorted(readable if wanted is None else wanted) if "search" in kinds else []
        if "search" in kinds and (not wanted or not set(wanted) <= set(readable)):
            raise ValueError("Pick documents that agents may read. Documents has a rule for each one.")
        if "page" in kinds:
            self.desk.pages(APP)
            job["web"] = {"hosts": self.desk.agents.sites(flow.get("sites") or [])}
        with self.lock:
            if self.run and self.run["busy"]:
                raise ValueError("A workflow is still running. Stop it first.")
            again, reach = body.get("on") is True and self.held, (wanted, chosen["id"] if remote else None)
            if again and reach != self.reach:
                raise ValueError("The model or the documents changed since that run, so it can't go on from there. Run it from the start.")
            job["held"] = {k: v for k, v in self.held.items() if k != body.get("from")} if again else {}
            if isinstance(body.get("until"), str):
                job["until"] = body["until"]
            self.why, self.reach = None, reach
            held = self.held = {k: dict(v) for k, v in job["held"].items()}
            run = self.run = {"id": secrets.token_hex(8), "name": job["name"], "model": chosen["label"] if chosen else None, "busy": True, "steps": {}, "waiting": None, "end": None, "said": "", "result": None, "sources": [], "began": time.time(), "uses": said["uses"], "note": None}
        threading.Thread(target=self.work, args=(job, run, held, wanted, remote), daemon=True).start()
        return {"run": run}

    def tables(self, flow):
        want = {}
        for s in flow["steps"]:
            if s["kind"] in ("rows", "add", "change"):
                table = (s.get("with") or {}).get("table")
                want.setdefault(s.get("base"), {}).setdefault(table, set()).add({"rows": "find", "add": "add", "change": "edit"}[s["kind"]])
        names = [t for tables in want.values() for t in tables]
        if len(names) != len(set(names)):
            raise ValueError("Two databases in this workflow have a table with the same name. Rename one of them.")
        return self.desk.agents.tables({b: {t: sorted(may) for t, may in tables.items()} for b, tables in want.items()})

    def work(self, job, run, held, wanted, remote):
        # Whatever a step reads can reach the model of a later one.
        routes, veil = self.desk.profile / f"flow-{run['id']}.json", self.desk.veiled(remote)
        self.veil = veil
        kept = self.desk.tower.begin("flows", run["name"], run["model"], wanted)
        turn = self.turn = inference.turn("Workflow", bool("model" in job and not remote or wanted), cancelled=lambda: bool(self.why), state=run)
        try:
            self.go_on(run)
            if wanted:
                read = {"steps": []}
                run["note"] = "Reading in the documents"
                job["knowledge"] = self.desk.agents.index(wanted, self.search(), read)
                run["note"] = None
            used = {s["tool"].partition("__")[0] for s in job["flow"]["steps"] if s["kind"] == "tool"}
            # The gate can't see what the engine reads, so it is told to expect outside text from the start.
            talk = ["--run", run["id"], "--seen", "outside", "records"]
            job["servers"] = []
            if COMPANY in used:
                may = self.desk.allowed()
                self.desk.write_routes(routes, [{"name": n, "arguments": "*"} for n in sorted(may - WRITES if veil else may)], veil=veil)
                job["servers"].append({"id": COMPANY, "name": "Company", "words": self.desk.gate(routes, talk), "remote": False, "reads": sorted(may - WRITES)})
            if used - {COMPANY}:
                reading = self.desk.links.reading()
                job["servers"] += [{"id": ident, "name": self.desk.named(ident), "words": words, **reading[ident]} for ident, words in self.desk.links.config(APP, talk).items() if ident in used]
            with self.lock:
                if self.why or self.desk.halted() or not set(wanted) <= set(self.desk.documents.readable(APP, remote)) or self.desk.veiled(remote) != veil:
                    raise RuntimeError(self.why or "The rules changed before it started. Start it again.")
                child = self.child = subprocess.Popen([str(ENGINE), "flow", str(HOST)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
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
                self.see(event, run, wanted, held)
            child.wait()
            if self.why or not run["end"]:
                raise RuntimeError(self.why or "The engine ended without a result.")
        except Exception as error:  # Whatever went wrong, the page has to say so.
            run.update(end="failed", said=self.why or str(error)[-400:])
        finally:
            turn.over()
            routes.unlink(missing_ok=True)
            with self.lock:
                child, self.child = self.child, None
                if child:
                    child.stdout.close()
                    try:
                        child.stdin.close()
                    except OSError:
                        pass
                for step in run["steps"].values():
                    if step["state"] in ("running", "waiting"):
                        step["state"] = "failed"
                run.pop("card", None)
                run.update(busy=False, waiting=None, note=None, took=time.time() - run["began"])
                gone = self.gone is run
                if gone:
                    self.empty(run)
                    self.run = None if self.run is run else self.run
                    self.gone = None
            if not gone:  # Of what was removed, not even the name stays.
                run["proof"] = "stopped" if self.why else "failed" if run["end"] == "failed" else self.desk.tower.proof({"id": run["id"]})
                self.desk.tower.over(kept, run["proof"])

    def search(self):
        """How documents are searched: the way that did best on the person's own questions, if it was tested."""
        best = self.desk.tune.setting() or {}
        embed = best.get("embed") if best.get("embed") in self.desk.agents.embedders() else None
        return {**USUAL, **{k: best[k] for k in ("size", "count") if k in best}, "way": best.get("way", "words") if embed else "words", "embed": embed, "search": False, "rerank": False}

    @staticmethod
    def empty(run):
        run.pop("card", None)
        run.update(steps={}, waiting=None, result=None, sources=[], said="It was cleared, because what it had read was removed.")

    def see(self, event, run, wanted, held):
        with self.lock:
            if self.gone is not run:
                self.note(event, run, wanted, held)

    def note(self, event, run, wanted, held):
        """Each run writes into what is held for itself, so one that was cleared or replaced can't bring anything back."""
        if "at" in event:
            at = event["at"]
            step = run["steps"].setdefault(at["id"], {"state": "running", "since": time.time()})
            if "got" in at:  # One item of a list is done. It is kept, so that going on never does it twice.
                held.setdefault(at["id"], {}).setdefault("items", {})[at["key"]] = at["got"]
                return
            step.update({k: v for k, v in at.items() if k not in ("id", "key")})
            if at["state"] == "done":
                held[at["id"]] = {"key": at["key"], "out": at["out"]}
        elif "ask" in event:
            self.wait(event["ask"], run, wanted)
        elif "end" in event:
            run.update({k: event[k] for k in ("end", "result", "said", "read", "wrote") if k in event}, sources=[{k: s[k] for k in ("number", "document", "name", "page", "text")} for s in event.get("sources", [])])
        elif "error" in event:
            run.update(end="failed", said=event["error"])

    def wait(self, asked, run, wanted):
        """Show a person exactly what would happen. A change that the records would refuse anyway is refused without asking."""
        server, _, tool = asked["tool"].partition("__")
        step, given, card = asked["id"].partition(".")[0], asked["input"], None
        waiting = {"id": asked["id"], "at": time.time(), "step": step, "label": asked["label"], "kind": "send" if tool else asked["tool"]}
        if server == COMPANY and tool:
            op = business.OPERATIONS[tool]
            if op[1]:
                try:
                    _, exact, shown, seal, touched = business.propose_all(self.desk.file, [(tool, business.meant(self.desk.file, tool, given) if self.veil else given)])[0]
                except (ValueError, TypeError, KeyError) as error:
                    return self.tell({"id": asked["id"], "yes": True, "failed": True, "said": NOT_TOLD if self.veil else str(error)})
                card, details = {"name": tool, "arguments": exact, "seal": seal}, [[str(k), str(v)] for k, v in shown]
                waiting.update(touched=touched, final=business.final(tool, exact))
            else:
                card, details = {"name": tool, "arguments": given, "seal": ""}, [[k, str(v)] for k, v in given.items()]
            waiting.update(label=op[2], kind="change" if op[1] else "send")
        elif asked["tool"] == "person":
            details = [["", given["shown"]]] if given["shown"] else []
        else:
            values = given.get("values") if asked["tool"] in ("add_row", "change_row") else given
            details = [detail(asked, k, v) for k, v in (values if isinstance(values, dict) else {}).items()] or [["Sends", "Nothing"]]
            waiting["kind"] = "change" if asked["tool"] in ("add_row", "change_row") else waiting["kind"]
            if tool:
                card = {"name": tool, "arguments": given, "server": server, "app": APP, "from": wanted}
        with self.lock:
            run["card"] = card
            run["steps"].setdefault(step, {})["state"] = "waiting"
            run["waiting"] = {**waiting, "details": details, "from": self.beside(asked["tool"], details, asked.get("from") or {})}

    @staticmethod
    def beside(tool, details, parts):
        """Put the source of each value at the line that shows it. Only names decide which line that is. Two equal values can come from
        different places, so a value never does. A source that has no line of its own is shown below them."""
        server, _, name = tool.partition("__")
        names = business.LINES.get(name, {}) if server == COMPANY else None
        shown, lines, rest = {k for k, _ in details if k}, {}, {}
        for field, origin in (parts.get("values") or {}).items():
            (lines if field in shown else rest)[field] = origin
        for field, origin in (parts.get("fields") or {}).items():
            line = None if tool in ("add_row", "change_row", "person") else names.get(field) if names else field
            if line not in shown:
                rest[{"id": "Which row", "table": "Which table", "shown": "What is shown", "question": "The question"}.get(field, field)] = origin
            elif line in lines:  # One line can show two things, such as "3 × Radar".
                lines[line] = {k: sorted({*lines[line][k], *origin[k]}) for k in ("data", "choice")}
            else:
                lines[line] = origin
        return {"lines": lines, "rest": rest, "why": parts.get("why") or []}

    def go_on(self, run):
        """Take the model's turn, or take it again after a person has decided."""
        if self.turn.needed and not self.turn.held:
            run["note"] = "Waiting for the model"
            self.turn.take()
            run["note"] = None

    def tell(self, said):
        try:
            self.go_on(self.run)
        except ValueError as error:
            self.stop(str(error))
            raise
        try:
            self.child.stdin.write(json.dumps(said) + "\n")
            self.child.stdin.flush()
        except (OSError, ValueError, AttributeError):
            raise ValueError("The workflow isn't running any more.") from None

    def decide(self, body):
        """A person's yes or no to exactly what was shown."""
        with self.lock:
            run = self.run
            if not run or run is self.gone or not run["waiting"] or run["waiting"]["id"] != body.get("id") or run["id"] != body.get("run") or not self.child:
                raise ValueError("That has already been decided.")
            if self.desk.security.stopped(run["id"]):
                run.pop("card", None)
                run["waiting"] = None
                self.stop(STOP)
                raise ValueError(STOP)
            if type(body.get("approve")) is not bool:
                raise ValueError("Choose yes or no.")
            yes, said, card, asked = body.get("approve") is True, {}, run.pop("card", None), run["waiting"]
            run["steps"][asked["step"]]["state"] = "running"
            run["waiting"] = None
        if yes and card:
            try:
                failed, text = self.desk.once({**card, "run": run["id"]})
                said = {"failed": failed, "said": text if isinstance(text, str) else json.dumps(text)}
            except Exception as error:
                said = {"failed": True, "said": str(error)[-300:]}
            if said["failed"] and self.veil and not card.get("server"):
                said["said"] = NOT_TOLD
        elif asked["kind"] == "person":
            said = {"note": str(body.get("note") or "")[:4000]}
        self.tell({"id": asked["id"], "yes": yes, **said})
        return {"run": run}

    # A first version from a description

    def draft(self, body):
        words = body.get("words")
        if not isinstance(words, str) or not 8 <= len(words.strip()) <= 2000:
            raise ValueError("Describe what it should do in a sentence or two.")
        if self.desk.halted():
            raise ValueError("All AI is stopped. Start it again first.")
        # What someone describes may be private, so it is never sent away to be laid out.
        here = [m["id"] for m in self.desk.agents.models() if m["place"] == "here" and not m["remote"]]
        if not here:
            raise ValueError("Download a model first, or start from one of the others.")
        best = (self.desk.tune.setting() or {}).get("model")
        chosen = self.desk.chosen(APP, next((m for m in (body.get("model"), best) if m in here), here[0]))
        if chosen["place"] != "here" or chosen["remote"]:
            raise ValueError("A first version is written by a model on this computer.")
        tools = {t["id"].partition("__")[2] if t["from"] == "Company" else t["id"]: t for t in self.tools()}
        kinds = ["read", "documents", "check", "approve", *tools]
        shape = json.loads(json.dumps(PLAN))
        shape["properties"]["steps"]["items"]["properties"]["kind"] = {"enum": kinds}
        listed = "\n".join(f"- {k}: {t['about']} Needs: {', '.join(f['name'] for f in t['fields'] or [] if f['needed']) or 'nothing'}." for k, t in tools.items())
        rules = (f"Plan a short workflow of 1 to 6 steps that run one after another. Kinds of step:\n- read: an AI reads or writes text. `text` says what it does and `gives` lists what it returns, such as customer (text) or lines (list).\n"
                 f"- documents: search the company's documents. `text` is what to look for.\n- check: go on only if something is true. `text` says what.\n- approve: a person decides. `text` is the question.\n{listed}\n"
                 "Use as few steps as will do. Look things up before writing about them. End with what the person wants to see. `gives` is empty for every kind but read. `input` is what the person pastes in, such as “Email from the customer”.")
        request = {"model": chosen["id"], "stream": False, "think": False, "format": shape, "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 1500}, "messages": [{"role": "system", "content": rules}, *({"role": who, "content": said} for asked, plan in SHOWN for who, said in (("user", asked), ("assistant", json.dumps(plan)))), {"role": "user", "content": words.strip()}]}
        try:
            with inference.use("Flows draft", timeout=15), urllib.request.urlopen(urllib.request.Request(f"{self.desk.agents.ollama}/api/chat", json.dumps(request).encode(), {"Content-Type": "application/json"}), timeout=180) as answer:
                said = json.loads(json.loads(answer.read(4_000_000))["message"]["content"])
            flow = self.lay(self.mend(said, words.strip()), tools)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ValueError(f"The model gave no usable plan ({type(error).__name__}). Start from one of the others, or from an empty one.") from None
        return {"flow": flow, **self.check({"flow": flow})}

    @staticmethod
    def mend(said, words):
        """What small models forget: to read a message before looking something up, and to write what a person then approves."""
        steps, out, wrote, read = [s for s in said["steps"] if isinstance(s, dict)][:8], [], False, False
        for one in steps:
            key = KEYS.get(one["kind"])
            if key and not read and str(said.get("input") or "").strip():
                out.append({"name": "Read the message", "kind": "read", "text": f"Which {key} is this about, and what is asked?", "gives": [{"name": key, "kind": "text"}, {"name": "question", "kind": "text"}]})
                read = True
            if one["kind"] == "read":
                read, wrote = True, bool(out) or not str(said.get("input") or "").strip()
            if one["kind"] == "approve" and not wrote:
                out.append({"name": "Write it", "kind": "read", "text": f"Write what is asked for here: {words}", "gives": [{"name": "text", "kind": "text"}]})
                wrote = True
            out.append(one)
        if not wrote and out and out[-1]["kind"] in (*KEYS, "documents", "summary", "work_orders"):
            out.append({"name": "Write it", "kind": "read", "text": f"Do this from what was found: {words}", "gives": [{"name": "text", "kind": "text"}]})
        return {**said, "steps": out}

    @staticmethod
    def lay(said, tools):
        """Join the steps of a plan. The model says what happens, and this decides what is handed on, so that every reference exists."""
        taken, steps, known = set(), [], []
        start = [{"name": "text", "label": str(said["input"])[:80], "kind": "long"}] if str(said.get("input") or "").strip() else []
        if start:
            known.append(("input.text", start[0]["label"], "text"))
        after = []
        for one in said["steps"][:12]:
            kind, text, name = one["kind"], str(one["text"]).strip(), str(one["name"]).strip()[:60] or "Step"
            step = {"id": short(name, taken), "name": name, "after": after}
            given = "\n\n".join(f"{label}:\n{{{{{path}}}}}" for path, label, _ in known)
            after = [{"step": step["id"]}]
            if kind in ("read", "check"):
                made = set()
                fields = [{"name": short(str(f["name"]), made), "kind": f["kind"]} for f in one.get("gives") or []][:12] if kind == "read" else [{"name": "true", "kind": "yes_no"}, {"name": "why", "kind": "text"}]
                fields = fields or [{"name": "text", "kind": "text"}]
                ask = text if kind == "read" else f"Is this true? {text}"
                step.update(kind="ask", fields=fields, **{"with": {"prompt": f"{ask}\n\n{given}".strip()}})
                known += [(f"{step['id']}.{f['name']}", f"{name}, {f['name'].replace('_', ' ')}", f["kind"]) for f in fields]
                if kind == "check":
                    steps.append(step)
                    step = {"id": short(f"{name} yes", taken), "name": name, "kind": "check", "sum": f"{step['id']}.true", "after": after}
                    after = [{"step": step["id"], "when": "yes"}]
            elif kind == "documents":
                asked = next((path for path, _, k in reversed(known) if k == "text"), None)
                step.update(kind="search", **{"with": {"question": f"{{{{{asked}}}}}" if asked else text}})
                known.append((f"{step['id']}.text", "From the documents", "text"))
            elif kind == "approve":
                step.update(kind="person", **{"with": {"question": text, "shown": f"{{{{{known[-1][0]}}}}}" if known else ""}})
                after = [{"step": step["id"], "when": "yes"}]
            else:
                tool = tools[kind]
                fits = lambda f: next((path for path, _, k in reversed(known) if k in ("text", "number") and path.rpartition(".")[2] in (f["name"], f["name"].rstrip("s"), f["name"] + "s") or f["name"] == "search" and path.rpartition(".")[2] in ("customer", "product", "name", "sku", "code", "order", "order_number")), None)
                filled = {f["name"]: f"{{{{{fits(f)}}}}}" for f in tool["fields"] or [] if fits(f)}
                step.update(kind="tool", tool=tool["id"], **{"with": filled})
                known.append((step["id"], tool["label"], "rows"))
            steps.append(step)
        # What a person approved is what they want to see, or else the last step says it.
        last = next((s for s in reversed(steps) if s["kind"] == "ask" and any(f["name"] == "text" for f in s["fields"])), None)
        if last and steps[-1]["kind"] in ("person", "check"):
            return {"name": str(said["name"])[:80] or "Workflow", "input": start, "steps": steps, "result": f"{{{{either({last['id']}.text, \"Nothing was written.\")}}}}"}
        return {"name": str(said["name"])[:80] or "Workflow", "input": start, "steps": steps}

    # From outside

    def waiting(self):
        return int(bool(self.run and self.run["waiting"]))

    def stop(self, why="You stopped it."):
        with self.lock:
            if self.run and self.run["busy"]:
                self.why = why
                if self.child:
                    self.child.kill()

    def forget(self):
        """Rules or documents changed, so nothing that was read before is used again."""
        with self.lock:
            self.held = {}

    def forgotten(self):
        self.forget()
        with self.lock:
            if self.run and self.run["busy"]:
                self.gone = self.run
                self.stop("It was stopped, because what it had read was removed.")
                self.empty(self.run)
            else:
                self.run = None

    def do(self, body):
        def stop(_):
            self.stop()
            return {"run": self.run}
        what = {"check": self.check, "start": self.start, "decide": self.decide, "draft": self.draft, "stop": stop, "run": lambda b: {"run": self.run, "stopped": self.desk.halted()}}.get(body.get("do"))
        if not what:
            raise ValueError("Unknown request")
        return what(body)
