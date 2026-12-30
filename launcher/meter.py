"""Every call to a model, whoever makes it: whether it may be made, what it took, and what it cost.

No program is told where a model really is, or its key. It gets the address of a door on this computer (engine/src/door.rs) and a pass
that is good for one model. The door asks here about each single call. So "nothing leaves this computer", a model that was turned off and a
limit that is reached hold from the next call on, also in the middle of a run, and a call that isn't allowed any more is cut off.

What a call took is measured at the door, from outside. It is kept in a database like any other here, "AI use", so it can be filtered,
asked and exported. No word of what was said is in it.

Claude is asked by Claude Code, which signs in by itself and doesn't come through the door. It says what each of its calls took.
"""

from collections import deque
from contextlib import closing, nullcontext
from datetime import datetime
import hashlib
from http.client import HTTPConnection, HTTPException
import json
import queue
import secrets
import socket
import sqlite3
import statistics
import subprocess
import threading
import time
from urllib.parse import urlsplit

from apps.store import reading
from .bases import ENGINE, PROJECT, ask as engine
from .model_queue import models as inference
from .spend import REPORTS
from .workbench import replace

PORT = urlsplit(REPORTS).port  # 4181, where other programs find the models. Not 4190: browsers and Node refuse that one. RattleOS's own runs take any free port.
NAME, TABLE = "AI use", "AI calls"
WHERE = {"here": "This computer", "server": "Own server", "cloud": "Cloud"}
ENDS = {"done": "Done", "cut": "Cut short", "stopped": "Stopped", "failed": "Failed"}
COUNTED = {True: "The model", False: "RattleOS"}
COLUMNS = [("Day", "date"), ("Time", "text"), ("Asked by", "text"), ("For", "text"), ("Model", "text"), ("Where", "choice", list(WHERE.values())), ("Result", "choice", list(ENDS.values())), ("Seconds", "number"), ("Waited", "number"),
           ("Loading", "number"), ("First word", "number"), ("Tokens read", "whole"), ("From cache", "whole"), ("Tokens written", "whole"), ("Counted by", "choice", list(COUNTED.values())), ("Cost", "number"), ("Run", "text")]
NAMES = {"flows": "Workflows", "tune": "Model tests", "trials": "Model tests", "attack": "Attack tests", "bases": "Databases", "pcb": "Circuit boards", "setup": "Terminal"}  # The others go by their own.
PRICES = PROJECT / "infra/prices.json"
KEEP = 200_000  # Calls. The oldest go first.
LASTS = 7 * 86_400  # Seconds that a pass stays good after it was used last, if its run never said that it ended.
LONGEST = 900
FRESH = 60  # Seconds that the address and key of a server are kept, so that the keychain isn't asked for each call.
LETTERS = 3  # A token has about as many letters or more, so this says what a call can cost at most.
LIKE = 50  # Calls to a model whose counts say what one of its calls took that nobody counted.
WRITES = 4000  # Tokens that an answer is taken to have at most, if the program sets no end.


def called(app):
    return NAMES.get(app, app.capitalize())


def here(name):
    """A model on this computer, of which only the name is known."""
    return {"id": name, "label": name, "place": "here", "remote": False}


def hashed(key):
    return hashlib.sha256(key.encode()).hexdigest()


class Door:
    """The program that passes calls on, and the calls that are going through it now. `stays` is for a door that others count on: should
    it ever break, it is there again at once."""

    def __init__(self, port, decide, done, stays=False):
        self.port, self.decide, self.done, self.stays = port, decide, done, stays
        self.lock, self.child, self.at, self.calls, self.ears = threading.RLock(), None, None, {}, None

    def address(self):
        with self.lock:
            if not self.child or self.child.poll() is not None:
                if not ENGINE.is_file():
                    raise ValueError("The engine isn't built here. Run make engine.")
                child = subprocess.Popen([str(ENGINE), "door", str(self.port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
                said = json.loads(child.stdout.readline() or "{}")
                if "port" not in said:
                    child.stdin.close()
                    child.stdout.close()
                    child.wait()
                    raise ValueError(said.get("error", "The door for models didn't start."))
                self.child, self.at, self.calls = child, said["port"], {}
                self.ears = threading.Thread(target=self.listen, args=(child, self.calls), daemon=True)
                self.ears.start()
            return f"http://127.0.0.1:{self.at}"

    def listen(self, child, calls):
        since = time.monotonic()
        for line in child.stdout:
            try:
                said = json.loads(line)
            except ValueError:
                continue  # It ended in the middle of a line.
            if "asks" in said:
                call = {"id": said["id"], "at": time.time(), "began": time.monotonic(), "gone": False, "sent": False, "size": said["asks"]["size"]}
                with self.lock:
                    calls[call["id"]] = call
                threading.Thread(target=self.answer, args=(child, calls, call, said["asks"]), daemon=True).start()
                continue
            with self.lock:
                call = calls.get(said["id"])
                if call and "gone" in said and not call["sent"]:  # Whoever decides about it sees that it came too late.
                    call["gone"] = True
                    continue
                calls.pop(said["id"], None)
            if call:
                self.done(call, said.get("did") or {"state": "stopped", "total": 0})
        broke = child.wait()  # 0 if it was closed.
        with self.lock:  # The door is gone, and with it everything that was under way.
            left = [c for c in calls.values() if c["sent"]]
            for call in calls.values():
                call["gone"] = True
            calls.clear()
        for call in left:
            self.done(call, {"state": "failed" if broke else "stopped", "total": round((time.monotonic() - call["began"]) * 1000)})
        for end in (child.stdin, child.stdout):
            try:
                end.close()
            except OSError:
                pass  # Something was still to be said to it.
        if self.stays and self.child is child and time.monotonic() - since > 5:  # Not one that breaks as soon as it starts.
            try:
                self.address()
            except ValueError:
                pass  # The window says that it is closed.

    def answer(self, child, calls, call, asks):
        try:
            word = self.decide(asks, call)
        except Exception as error:  # Whatever went wrong, the program has to hear something.
            word = {"no": [503, str(error)[-300:]]}
        call["waited"] = call.get("before", 0) + time.monotonic() - call["began"]
        with self.lock:
            call["sent"] = "to" in word and not call["gone"]
            if not call["sent"]:
                calls.pop(call["id"], None)
            if not call["gone"]:
                self.tell(child, {"id": call["id"], **word})
        if not call["sent"]:
            self.done(call, {"state": "stopped" if call["gone"] else "failed", "total": 0})

    @staticmethod
    def tell(child, said):
        try:
            child.stdin.write(json.dumps(said) + "\n")
            child.stdin.flush()
        except (OSError, ValueError):
            pass  # It is gone, and `listen` ends what it was doing.

    def cut(self, wrong):
        """End each call that `wrong` says may not go on."""
        with self.lock:
            for call in [c for c in self.calls.values() if c["sent"] and wrong(c)]:
                self.tell(self.child, {"id": call["id"], "stop": True})

    def close(self):
        with self.lock:
            child, self.child = self.child, None
        if child:
            try:
                child.stdin.close()
                child.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                child.kill()
                child.wait()
            self.ears.join(3)


class Meter:
    def __init__(self, desk):
        self.desk, self.lock, self.passes, self.places, self.file, self.trouble, self.shut, self.added = desk, threading.RLock(), {}, {}, None, None, None, 0
        self.paced = None
        self.held = desk.home / "programs.json"  # Other programs that may use the models here, and what models elsewhere charge.
        self.inner, self.outer = Door(0, self.decide, self.done), Door(PORT, self.decide, self.done, stays=True)
        self.rows, self.writer, self.habits = queue.Queue(), None, {}

    # Who may ask

    def where(self, chosen):
        """Where a model really is, without its key."""
        if chosen["place"] != "server":
            return {"place": "ollama", "address": self.desk.agents.ollama, "model": chosen["id"]}
        address = self.server(chosen["server"])[0].rstrip("/")
        return {"place": "openai", "address": address if address.endswith(("/v1", "/openai")) else f"{address}/v1", "model": chosen["model"]}

    def way(self, app, chosen, what="Question", run="", waited=0.0, **settings):
        """How a run reaches its model: the door, and a pass for this model only. `waited` is how many seconds it stood in the line before,
        or what says so for each call."""
        key, now, ours = secrets.token_urlsafe(24), time.time(), chosen["place"] != "server"
        address = self.inner.address()
        with self.lock:
            self.passes = {k: p for k, p in self.passes.items() if now - p["used"] < LASTS}
            self.passes[hashed(key)] = {"app": app, "name": called(app), "what": what, "run": run, "model": chosen, "used": now, "waited": waited}
        settings = {**settings, "newer": True} if chosen.get("maker") == "openai" else settings  # It has another word for the longest answer.
        return {**settings, "place": "ollama" if ours else "openai", "address": address if ours else f"{address}/v1", "model": chosen["id"] if ours else chosen["model"], "key": key}

    def over(self, run):
        """A run ended, and with it its passes."""
        with self.lock:
            self.passes = {k: p for k, p in self.passes.items() if p["run"] != run}

    def ask(self, app, chosen, request, seconds=180, what="Draft", wait=15, errand=None, whole=False, background=False):
        """One question to a model on this computer or the company's server. Returns what the model wrote, and with `whole` also how much it
        read and wrote and how long that took. `wait` is how long it may stand in the line before, and `errand` a dict by which `leave`
        ends it from elsewhere."""
        run, began, errand, ours = secrets.token_hex(8), time.monotonic(), {} if errand is None else errand, chosen["place"] != "server"
        if not ours:  # A server speaks the other language.
            how = request.get("options") or {}
            request = {"messages": request["messages"], **({"max_completion_tokens": how.get("num_predict", 1500)} if chosen.get("maker") == "openai" else {"temperature": how.get("temperature", 0), "max_tokens": how.get("num_predict", 1500)})}
        try:
            with inference.use(f"{called(app)} {what.lower()}", timeout=wait, background=background, cancelled=lambda: "left" in errand) if ours else nullcontext():
                way = self.way(app, chosen, what, run, time.monotonic() - began)
                at = urlsplit(way["address"])
                with closing(HTTPConnection(at.hostname, at.port, timeout=seconds)) as line:
                    line.connect()
                    errand["line"] = line.sock
                    if "left" in errand:
                        raise ValueError("It was stopped.")
                    asked = time.monotonic()
                    line.request("POST", f"{at.path}/{'api/chat' if ours else 'chat/completions'}", json.dumps({**request, "model": way["model"], "stream": False}).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {way['key']}"})
                    answer = line.getresponse()
                    said = answer.read(4_000_000)
                    if answer.status != 200:
                        raise OSError(f"HTTP Error {answer.status}: {answer.reason}")
                    said = json.loads(said)
                    text = (said if ours else said["choices"][0])["message"]["content"] or ""
                    if not whole:
                        return text
                    count = {"read": said.get("prompt_eval_count"), "wrote": said.get("eval_count")} if ours else {"read": (said.get("usage") or {}).get("prompt_tokens"), "wrote": (said.get("usage") or {}).get("completion_tokens")}
                    return {"text": text, **count, "seconds": time.monotonic() - asked - (said.get("load_duration") or 0) / 1e9}
        except (OSError, HTTPException) as error:
            raise ValueError("It was stopped.") if "left" in errand else error if isinstance(error, OSError) else OSError(str(error)) from None
        finally:
            errand.pop("line", None)
            self.over(run)

    def leave(self, errand):
        """End a question that is under way. The model stops working on it too."""
        errand["left"] = True
        line = errand.get("line")
        if line:
            try:
                line.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # It has just come to its end.

    def speeds(self):
        """How many tokens a second each model on this computer wrote in the last 30 days, by its name. A call that took minutes and was
        broken off counts as slow, or the slowest model would never be found out."""
        if self.paced and time.monotonic() - self.paced[0] < 60:
            return self.paced[1]
        found, file = {}, self.place(make=False)
        if file:
            try:
                with closing(reading(file)) as db:
                    found = dict(db.execute(f"""SELECT "Model", sum(CASE WHEN "Result"='{ENDS['done']}' THEN "Tokens written" END) / sum(max("Seconds" - "First word", .01)) FROM "{TABLE}"
                        WHERE "Where"=? AND "Day" >= date('now', '-30 days') AND ("Result"='{ENDS['done']}' AND "Tokens written" >= 8 AND "First word" IS NOT NULL OR "Result"<>'{ENDS['done']}' AND "Seconds" > 120)
                        GROUP BY 1""", (WHERE["here"],)))
            except sqlite3.Error:
                pass  # Then the order stays as it is.
        self.paced = (time.monotonic(), {k: v or 0.0 for k, v in found.items()})
        return self.paced[1]

    def settings(self):
        try:
            held = json.loads(self.held.read_text())
            return {"programs": list(held["programs"]), "sessions": list(held["sessions"]), "prices": dict(held["prices"])}
        except FileNotFoundError:
            return {"programs": [], "sessions": [], "prices": {}}
        except (OSError, ValueError, KeyError, TypeError):
            raise ValueError("programs.json can't be read, so no other program gets a model.") from None

    def names(self):
        """What each program is called, by the name that its limit goes by."""
        try:
            return {f"program {p['id']}": p["name"] for p in self.settings()["programs"]}
        except ValueError:
            return {}

    def program(self, key):
        """Another program that a person gave a key, or None."""
        return next(({**p, "app": f"program {p['id']}", "what": "Program", "run": "", "model": None} for p in self.settings()["programs"] if p["hash"] == key), None)

    def server(self, ident):
        """The address and key of a server."""
        held = self.places.get(ident)
        if not held or time.monotonic() - held[0] > FRESH:
            held = self.places[ident] = (time.monotonic(), self.desk.links.server(ident))
        return held[1]

    def decide(self, asks, call):
        """What the door does with one call."""
        path = asks["path"]
        if path == "v1/logs":  # A session of Claude Code in a terminal tells about its calls. Its key is good for nothing else.
            told = next((s for s in self.settings()["sessions"] if s["hash"] == asks["key"]), None)
            if not told:
                return {"no": [401, "Mellobell doesn't know this session."]}
            for one in asks["calls"]:
                self.heard(told, one)
            return {"says": {}}
        with self.lock:
            who = self.passes.get(asks["key"])
            if who:
                who["used"] = time.time()
        who = who or self.program(asks["key"])
        if not who:
            return {"no": [401, "Mellobell doesn't know this key. A person makes one in the window AI cost and speed."]}
        if self.desk.halted():
            return {"no": [503, "All AI is stopped. Start it again in Mellobell first."]}
        held = self.desk.bounds.read()
        may = [who["model"]] if who["model"] else [m for m in self.desk.every() if m["id"] in who["models"] and m["place"] != "cloud"]
        names = [m["id"] for m in may if not self.desk.bounds.against(m, held)]
        if path in ("v1/models", "api/tags"):
            return {"says": {"object": "list", "data": [{"id": n, "object": "model", "owned_by": "rattleos"} for n in names]} if path == "v1/models" else {"models": [{"name": n, "model": n} for n in names]}}
        model = who["model"] or next((m for m in may if asks["model"] in (m["id"], m["id"].removesuffix(":latest"))), None)
        if not model:
            return {"no": [404, f"{who['name']} may not use {asks['model']}, or it isn't there. It may use: {', '.join(names) or 'nothing now'}."]}
        if why := self.desk.bounds.against(model, held):
            return {"no": [403, why]}
        ours = model["place"] != "server"
        if path.startswith("api/") and not ours:
            return {"no": [400, f"{model['id']} is asked at /v1/chat/completions. The addresses under /api are Ollama's own."]}
        if ours:
            address, key = self.desk.agents.ollama, ""
        else:
            address, key = self.server(model["server"])
            if price := self.price(model):  # Set aside what it can cost at most, so that a limit holds while many calls go on at once.
                try:
                    call["held"] = self.desk.spend.hold(who["app"], model["id"], (asks["size"] / LETTERS * price[0] + (asks.get("most") or WRITES) * price[1]) / 1e6)[0]
                except ValueError as error:
                    return {"no": [402, str(error)]}  # Payment required, which no library tries again by itself.
        call.update(who=who, model=model)  # From here on it counts. A call that wasn't let through took nothing.
        if who["model"]:  # A run of RattleOS has its turn already. What it waited for that belongs to its next call.
            waited, who["waited"] = who["waited"], who["waited"] if callable(who["waited"]) else 0
            call["before"] = waited() if callable(waited) else waited
        elif ours:
            inference.enter(who["name"], cancelled=lambda: call["gone"] or self.desk.halted())
            call["turn"] = True
        return {"to": {"url": address, "model": model["id"] if ours else model["model"], "key": "" if key == "none" else key, "seconds": LONGEST}}

    # What it took

    def price(self, model):
        """Dollars for a million tokens [read, written, read again from a cache], or None."""
        return self.settings()["prices"].get(model["id"]) or model.get("price")

    def done(self, call, did):
        if call.get("turn"):
            inference.release()
        if "model" not in call:
            return
        who, model = call["who"], call["model"]
        read, cached, wrote = did.get("read"), did.get("cached"), did.get("wrote")
        with self.lock:
            before = self.habits.setdefault(model["id"], deque(maxlen=LIKE))
            if read:
                before.append((call["size"], read, cached or 0))
            elif call["sent"] and (did["state"] == "stopped" or did.get("status") == 200):
                # The maker never said, for instance because the program hung up. So the call is taken to be like the ones before it.
                read = round(call["size"] / (statistics.median(size / r for size, r, _ in before) if before else LETTERS + 1))
                cached = round(read * sum(c for _, _, c in before) / sum(r for _, r, _ in before)) if before else None
        cost = 0.0 if model["place"] == "here" or not (read or wrote) else None
        if cost is None and (price := self.price(model)):
            again = cached or 0
            cost = (((read or 0) - again) * price[0] + again * (price[0] if len(price) < 3 or price[2] is None else price[2]) + (wrote or 0) * price[1]) / 1e6
        if call.get("held"):
            self.desk.spend.settle(call["held"], cost)
        self.add(at=call["at"], app=who["name"], what=who["what"], model=model, state=did["state"], total=did["total"], waited=round(call.get("waited", 0) * 1000), load=did.get("load"), first=did.get("first"), read=read, cached=cached,
                 wrote=wrote, counted=bool(did.get("counted")), cost=cost, run=who["run"])

    def heard(self, session, told):
        """What a session of Claude Code that a person started in a terminal says about one of its calls."""
        name = told.get("model") or "Claude"
        cost = 0.0 if session["place"] == "here" else None if told.get("cost") is None else told["cost"] / 1e6
        if cost:
            self.desk.spend.note("setup", name, cost)
        self.add(at=told["at"] / 1000 if told.get("at") else time.time(), app=f"Terminal {session['name']}", what="Terminal", model={"id": name, "place": session["place"]}, state=told["state"], total=told.get("total") or 0, first=told.get("first"),
                 read=told.get("read"), cached=told.get("cached"), wrote=told.get("wrote"), counted=True, cost=cost, run=told.get("run") or "")

    def cloud(self, app, model, row, what="Question", waited=0.0):
        """What Claude Code said about the calls behind one answer (see traces.py). It names the cost of the whole answer only, so each call
        gets the share that its tokens have at Claude's prices."""
        spans, price = [s for s in json.loads(row["spans"]) if s["kind"] == "model"], model.get("price") or [1, 5]
        weight = [((s.get("input") or 0) * price[0] + (s.get("output") or 0) * price[1]) or 1 for s in spans]
        for n, (s, w) in enumerate(zip(spans, weight)):
            self.add(at=(row["at"] + s["start"]) / 1000, app=called(app), what=what, model=model, state="done" if s["state"] == "done" else "stopped", total=s["end"] - s["start"], waited=0 if n else round(waited * 1000),
                     first=None if s["first"] is None else s["first"] - s["start"], read=s.get("input"), cached=s.get("cached"), wrote=s.get("output"), counted=True, cost=None if row["cost"] is None else row["cost"] * w / sum(weight), run=row["id"])

    def result(self, app, model, said, what, run=""):
        """The same for an answer of which only the end is known: Claude Code's last word, with the sums of all its calls."""
        usage = said.get("usage") or {}
        parts = [usage.get(k) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")]
        total = said.get("duration_api_ms") or said.get("duration_ms") or 0
        self.add(at=time.time() - total / 1000, app=called(app), what=what, model=model, state="failed" if said.get("is_error") else "done", total=total, read=sum(p or 0 for p in parts) if any(p is not None for p in parts) else None, cached=parts[2],
                 wrote=usage.get("output_tokens"), counted=True, cost=said.get("total_cost_usd"), run=run)

    def add(self, at, app, what, model, state, total, waited=0, load=None, first=None, read=None, cached=None, wrote=None, counted=True, cost=None, run=""):
        when, seconds = datetime.fromtimestamp(at), lambda ms: None if ms is None else ms / 1000
        with self.lock:
            if not self.writer:
                self.writer = threading.Thread(target=self.write, daemon=True)
                self.writer.start()
        self.rows.put([when.strftime("%Y-%m-%d"), when.strftime("%H:%M:%S"), app, what, model.get("label") or model["id"], WHERE["cloud" if model.get("maker") else model["place"]], ENDS[state], seconds(total), seconds(waited), seconds(load), seconds(first), read, cached, wrote,
                       COUNTED[counted], None if cost is None else round(cost, 8), run])

    def write(self):
        """Put the calls into the table, all that are there at once. Nobody waits for it."""
        while True:
            rows = [self.rows.get()]
            while len(rows) < 1000:
                try:
                    rows.append(self.rows.get_nowait())
                except queue.Empty:
                    break
            try:
                with closing(sqlite3.connect(self.place(), timeout=10)) as db, db:
                    db.executemany(f'INSERT INTO "{TABLE}" VALUES((SELECT coalesce(max(id), 0) + 1 FROM "{TABLE}"){", ?" * len(COLUMNS)})', rows)
                    if self.added // 1000 != (self.added + len(rows)) // 1000:
                        db.execute(f'DELETE FROM "{TABLE}" WHERE id <= (SELECT max(id) FROM "{TABLE}") - ?', (KEEP,))
                self.added, self.trouble = self.added + len(rows), None
            except Exception as error:  # Nobody's answer fails because it couldn't be counted. The window says so.
                self.trouble = f"The last {len(rows)} calls couldn't be counted. {error}"
            finally:
                for _ in rows:
                    self.rows.task_done()

    def place(self, make=True):
        """The file of the database with all calls. It is one of the company's own databases, but only RattleOS writes it."""
        if self.file and self.file.is_file():
            return self.file
        bases = self.desk.bases
        with bases.lock:
            self.file = next((f for f in sorted(bases.folder.glob("ai-use*/data.sqlite")) if bases.about(f).get("kept")), None)
            if not self.file and make:
                columns = [{"name": c[0], "kind": c[1], **({"choices": c[2]} if len(c) > 2 else {})} for c in COLUMNS]
                self.file = bases.folder / bases.place("ai-use", lambda file: engine(file, {"do": "create", "name": NAME, "kept": True, "tables": [{"name": TABLE, "columns": columns}]})) / "data.sqlite"
        return self.file

    # What a person sees and decides

    def now(self):
        """What is under way at this moment, and how many calls were counted since the start, so that a window knows when to look again."""
        with self.inner.lock, self.outer.lock:
            calls = [c for door in (self.inner, self.outer) for c in door.calls.values() if c["sent"] and "model" in c]
            said = [{"who": c["who"]["name"], "model": c["model"].get("label") or c["model"]["id"], "seconds": round(time.monotonic() - c["began"], 1)} for c in calls]
        cloud = {m["label"] for m in self.desk.every() if m["place"] == "cloud"}
        said += [{"who": r["who"], "model": r["model"], "seconds": round(time.time() - r["began"], 1) if r["began"] else None} for r in self.desk.tower.running() if r["model"] in cloud]  # Claude isn't asked through the door.
        return {"calls": said, "counted": self.added, "trouble": self.trouble, "stopped": self.desk.halted()}

    def view(self, body=None):
        self.rows.join()  # What just ended is in it too.
        file, held, models = self.place(make=False), self.settings(), self.desk.every()
        known = json.loads(PRICES.read_text())
        asks = [{"name": m["name"], "price": m["price"], **{k: m[k] for k in ("over", "then") if k in m}} for m in known["claude"]] + [{"name": f"{t['model']} at {t['from']}", "price": [t["read"], t["write"], None]} for t in known["token"]]
        said = engine(file, {"do": "used", "from": (body or {}).get("from"), "at": datetime.now().isoformat(timespec="seconds"), "prices": asks}, seconds=60) if file else None
        near = lambda m: next((t for t in known["token"] if t["like"] in m["id"].lower()), None) if m["place"] == "server" else None
        spent, names = self.desk.spend.view(), self.names()
        return {"used": said, "base": file and file.parent.name, "table": TABLE, "trouble": self.trouble, "shut": self.shut, "limits": {**spent, "rows": [{**r, **({"name": names[r["app"]]} if r["app"] in names else {})} for r in spent["rows"]]},
                "programs": [{k: p[k] for k in ("id", "name", "models", "at")} for p in held["programs"]], "sessions": [{k: s[k] for k in ("id", "name", "place", "at")} for s in held["sessions"]],
                "address": f"http://127.0.0.1:{self.outer.at or PORT}", "open": bool(self.outer.child and self.outer.child.poll() is None), "read": known["read"], "sources": sorted({known["claude"][0]["source"], *(t["source"] for t in known["token"])}),
                "models": [{**{k: m[k] for k in ("id", "label", "place", "remote")}, "price": held["prices"].get(m["id"]) or m.get("price"), "own": m["id"] in held["prices"], "like": near(m)} for m in models]}

    def do(self, body):
        what, made = body.get("do"), None
        if what is None:
            return self.view(body)
        may = {m["id"] for m in self.desk.every() if m["place"] != "cloud"}
        with self.lock:
            held = self.settings()
            if what == "add":
                made = self.admit(held["programs"], body.get("name"), models=self.those(body, may))
            elif what == "models":
                next(iter(self.named(held["programs"], body)))["models"] = self.those(body, may)
            elif what == "remove":
                for kind in ("programs", "sessions"):
                    held[kind] = [p for p in held[kind] if p["id"] != body.get("id")]
            elif what == "price":
                price = [body.get(k) for k in ("read", "written", "again")]
                if body.get("model") not in {m["id"] for m in self.desk.links.models()} or not (all(p is None for p in price) or all(type(p) in (int, float) and 0 <= p <= 10_000 or n == 2 and p is None for n, p in enumerate(price))):
                    raise ValueError("Enter dollars for a million tokens, such as 0.08.")
                held["prices"].pop(body["model"], None)
                if price[0] is not None:
                    held["prices"][body["model"]] = price
            elif what != "open":
                raise ValueError("There is no such setting.")
            self.keep(held)
        self.review()
        self.serve()
        return {**self.view(), **({"key": made} if made else {})}

    def keep(self, held):
        self.held.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        replace(self.held, held)

    @staticmethod
    def admit(rows, name, **more):
        """Put a program on the list. Returns its key, of which only the fingerprint is kept."""
        name = " ".join(str(name or "").split())
        if not 0 < len(name) <= 60 or any(p["name"].lower() == name.lower() for p in rows):
            raise ValueError("Give the program a name of its own, with at most 60 letters.")
        key = f"rattleos-{secrets.token_urlsafe(24)}"
        rows.append({"id": secrets.token_hex(6), "name": name, "hash": hashed(key), "at": int(time.time()), **more})
        return key

    @staticmethod
    def named(rows, body):
        found = [p for p in rows if p["id"] == body.get("id")]
        if not found:
            raise ValueError("That program isn't there any more.")
        return found

    @staticmethod
    def those(body, may):
        wanted = body.get("models")
        if not isinstance(wanted, list) or not wanted or not all(isinstance(m, str) for m in wanted) or not set(wanted) <= may:
            raise ValueError("Pick at least one model for it.")
        return sorted(set(wanted))

    def session(self, name, place):
        """A key with which a session in a terminal can say what its calls took. It can't ask anything with it."""
        with self.lock:
            held = self.settings()
            held["sessions"] = [s for s in held["sessions"] if s["name"] != name]
            key = self.admit(held["sessions"], name, place=place)
            self.keep(held)
        self.serve()
        return key

    def serve(self):
        """Open the door for other programs while there is one, and close it otherwise."""
        try:
            held = self.settings()
            if held["programs"] or held["sessions"]:
                self.outer.address()
            else:
                self.outer.close()
            self.shut = None
        except ValueError as error:
            self.shut = str(error)  # The window and Health say so. RattleOS's own calls go on.

    def review(self):
        """What AI may do has changed. Calls that are under way and wouldn't be let through any more end now."""
        self.places, halted, held = {}, self.desk.halted(), self.desk.bounds.read()
        try:
            known = {p["hash"]: p["models"] for p in self.settings()["programs"]}
        except ValueError:
            known = {}
        wrong = lambda c: halted or self.desk.bounds.against(c["model"], held) or not c["who"]["model"] and c["model"]["id"] not in known.get(c["who"]["hash"], ())  # noqa: E731
        self.inner.cut(wrong)
        self.outer.cut(wrong)

    def close(self):
        self.inner.close()
        self.outer.close()
        self.rows.join()
