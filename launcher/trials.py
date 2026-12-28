"""Run private evaluations against the assistant's business tools, without approval cards."""

import contextlib
from contextlib import closing
from datetime import date
from functools import partial
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import tempfile
import threading
import time

from apps import business
from infra.decoys import Decoys
from .model_queue import models as inference
from . import evals, gateway

DATABASE = "evals.sqlite"
READS = {name for name, operation in business.OPERATIONS.items() if not operation[1]}


def _answer(output):
    """Read stream-json without invoking Desk.follow's approval or chat callbacks."""
    from .desk import DENIED

    calls, steps, text = {}, [], None
    for line in output.splitlines():
        event = json.loads(line)
        if event.get("type") == "result":
            if event.get("is_error"):
                raise RuntimeError("The model could not answer.")
            text = event.get("result")
        if event.get("type") not in ("assistant", "user"):
            continue
        content = (event.get("message") or {}).get("content")
        for part in content if isinstance(content, list) else ():
            if part.get("type") == "tool_use":
                name = part["name"].removeprefix("mcp__business__")
                step = dict(name=name, state="running")
                calls[part["id"]] = step
                steps.append(step)
            elif part.get("type") == "tool_result":
                step = calls[part["tool_use_id"]]
                if part.get("is_error"):
                    step["state"] = "refused" if DENIED in json.dumps(part.get("content")) else "failed"
                else:
                    step["state"] = "done"
    if isinstance(text, str):
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if not text:
        raise RuntimeError("The model returned no answer.")
    return dict(text=text, steps=steps)


def _last(output):
    """What Claude Code says at the end about the whole answer: its cost, its tokens and its time. Empty if it never said so."""
    for line in reversed(output.splitlines()):
        with contextlib.suppress(ValueError, AttributeError):
            said = json.loads(line)
            if type(said.get("total_cost_usd")) in (int, float):
                return said
    return {}


class Trials:
    """One runner per desk. SQLite connections are local to the calling thread."""

    def __init__(self, desk):
        self.desk = desk
        self.path = desk.home / DATABASE
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.worker = self.child = None
        self.progress, self.began = dict(done=0, total=0), None
        self.report = self.ident = self.error = None
        self.cost = 0  # What a wrong answer costs, as a person said.

    def price(self, cost):
        """Judge the last comparison again, with another price for a wrong answer. Nothing is asked again."""
        self.cost = evals.priced(cost)
        with self.lock:
            if self.worker is None:
                self.ident = self.report = None
        return self.view()

    def going(self):
        """What it is at, or None if it isn't running."""
        with self.lock:
            return {"began": self.began, "now": f"{self.progress['done']} of {self.progress['total']} answers"} if self.worker is not None else None

    def view(self):
        with self.lock:
            info = dict(running=self.worker is not None, progress=self.progress.copy(),
                        id=self.ident, report=self.report, error=self.error)
        history = []
        if self.path.is_file():
            with closing(evals.Runs(self.path)) as runs:
                history = runs.history()
                if history and not info["running"] and info["id"] is None and not info["error"]:
                    info["id"] = history[0]["id"]
                    info["report"] = evals.report(runs.load(info["id"]), cost=self.cost)
        return dict(info, history=history)

    def start(self, body):
        with self.lock:
            if self.worker is not None:
                raise ValueError("An evaluation is already running.")
            self.cancel.clear()  # Before anything is read, so that whatever ends it from here on counts.
        models, repeats, consent = body.get("models"), body.get("repeats", 1), body.get("consent", False)
        if (not isinstance(models, list) or not models or not all(isinstance(m, str) and m.strip() for m in models)
                or len(set(models)) != len(models)):
            raise ValueError("Choose distinct models.")
        if type(repeats) is not int or repeats < 1 or type(consent) is not bool:
            raise ValueError("Give a positive repeat count and a yes or no for consent.")
        if self.desk.halted():
            raise ValueError("All AI is stopped.")
        if not self.desk.ready():
            raise ValueError("Set up the company first.")
        if not gateway.available():
            raise ValueError("The kernel is missing, so nothing may use a tool.")
        path = body.get("suite")
        if path is not None and not isinstance(path, (str, Path)):
            raise ValueError("Give a suite file.")
        # Every model gets the same records. If one of them runs elsewhere, that is the records without those that stay here.
        away = {m["id"] for m in self.desk.choices() if m["remote"]}
        veil = self.desk.veiled(bool(away & set(models)))
        suite = evals.load(Path(path).expanduser()) if path is not None else evals.starter(self.desk.state(veil))
        if not suite["cases"] or any(len(c["question"]) > 4000 for c in suite["cases"]):
            raise ValueError("Give at least one question and limit each to 4,000 characters.")
        if veil and (names := self.desk.names(*(c["question"] for c in suite["cases"]))):
            raise ValueError(f"A question names {names[0]}, which stays on this computer. Take it out, or compare only models here.")
        # Validate every destination before starting a potentially expensive run.
        for model in models:
            self._choose(model, consent)
        with self.lock:
            if self.worker is not None:
                raise ValueError("An evaluation is already running.")
            if self.cancel.is_set():
                raise ValueError("The rules changed while it was starting. Start it again.")
            self.report = self.ident = self.error = None
            self.progress = dict(done=0, total=len(models)*repeats*len(suite["cases"]))
            self.began = time.time()
            self.worker = threading.Thread(target=self._run, args=(suite, list(models), repeats, consent, veil), daemon=True)
            try:
                self.worker.start()
            except RuntimeError:
                self.worker = None
                raise
        return self.view()

    def _choose(self, name, consent):
        chosen = self.desk.chosen("assistant", name, consent)
        if chosen["id"] != name:
            raise ValueError("The chosen model changed.")
        if chosen["remote"] and not consent:
            raise ValueError("Give consent for this evaluation before using a remote model.")
        return chosen

    def stop(self):
        with self.lock:
            self.cancel.set()
            if self.child is not None:
                self._kill(self.child)
        return self.view()

    @staticmethod
    def _kill(child):
        if child.poll() is None:
            try:
                if os.name == "posix":
                    os.killpg(child.pid, signal.SIGKILL)
                else:
                    child.kill()
            except (ProcessLookupError, PermissionError):  # It has just ended by itself. macOS says it the second way.
                pass

    def wait(self):
        with self.lock:
            worker = self.worker
        if worker:
            worker.join()
        return self.view()

    def _stopped(self):
        if self.desk.halted():
            self.cancel.set()
        return self.cancel.is_set()

    def _run(self, suite, models, repeats, consent, veil=False):
        def ask(model, question):
            began = time.monotonic()
            try:
                result = self._ask(model, question, consent, veil)
                return dict(result, ms=round((time.monotonic() - began)*1000))
            finally:
                with self.lock:
                    self.progress["done"] += 1

        try:
            with closing(evals.Runs(self.path)) as runs:
                result = evals.run(suite, ask, models, repeats, stop=self._stopped)
                # evals.run checks before each attempt. Catch a stop during the final answer too.
                result["stopped"] |= self._stopped()
                ident = runs.save(result)
                report = evals.report(result, cost=self.cost)
            with self.lock:
                self.ident, self.report = ident, report
        except Exception:
            with self.lock:
                self.error = "The evaluation could not be completed or saved."
        finally:
            with self.lock:
                self.worker = None

    def _ask(self, name, question, consent, veil=False):
        from .desk import DENIED, RULES

        desk = self.desk
        if self._stopped():
            raise RuntimeError("Evaluation stopped.")
        chosen = self._choose(name, consent)
        company = desk.ready()
        rules = RULES.format(company=company["name"], currency=company["currency"], denied=DENIED,
                             today=date.today().strftime("%A %d %B %Y"), place="")
        # The gate looks beside its route for the halt marker and journal.
        # Never use the live allow list directly, even if a person allowed writes.
        run = secrets.token_hex(16)
        route = desk.profile / f"trial-{run}.json"
        held, share = desk.spend.hold("assistant", chosen["id"]) if chosen["cloud"] else (None, None)
        said = {}
        with contextlib.ExitStack() as later, tempfile.TemporaryDirectory() as folder:
            later.callback(route.unlink, missing_ok=True)
            later.callback(desk.meter.over, run)
            if held:
                later.callback(lambda: desk.spend.settle(held, said.get("total_cost_usd")))
                later.callback(lambda: said and desk.meter.result("trials", chosen, said, "Test", run))
            began = time.monotonic()
            if not chosen["remote"]:
                later.enter_context(inference.use("Evaluation", background=True, cancelled=self._stopped))
            way = partial(desk.meter.way, "trials", chosen, "Test", run, time.monotonic() - began)
            config = Path(folder) / "mcp.json"
            gate, *args = desk.gate(route, ["--run", run])
            command, given, env, reads = desk.asks(chosen, "assistant", rules, "person: " + question, {"business": {"command": gate, "args": args}}, config, share, question, way)
            with desk.rules:
                if self._stopped():
                    raise RuntimeError("Evaluation stopped.")
                allowed = desk.allowed() & READS
                desk.write_routes(route, [dict(name=n, arguments="*") for n in sorted(allowed)], veil=veil, away=chosen["remote"])
                if desk.veiled(chosen["remote"]) and not veil:
                    self.cancel.set()
                    raise RuntimeError("Evaluation stopped.")
            with desk.rules, self.lock:
                # A person may have kept a record here since the questions were read.
                if self._stopped() or not allowed <= desk.allowed() or chosen["remote"] and (desk.veiled(True) and not veil or desk.names(question)):
                    self.cancel.set()
                    raise RuntimeError("Evaluation stopped.")
                child = self.child = subprocess.Popen(
                    command, cwd=folder, env=env, start_new_session=True, text=True,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            return self._collect(child, given, allowed, said, run, reads)

    def _collect(self, child, prompt, allowed, said=None, run=None, reads=iter):
        deadline = time.monotonic() + 300
        security = Decoys(self.desk.profile)
        try:
            while not self._stopped():
                if run and security.path.exists() and security.stopped(run):
                    self.cancel.set()
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("The model took more than five minutes.")
                if not allowed <= self.desk.allowed():
                    self.cancel.set()
                    break
                try:
                    output, _ = child.communicate(prompt, timeout=.2)
                except subprocess.TimeoutExpired:
                    prompt = None
                    continue
                if run and security.path.exists() and security.stopped(run):
                    self.cancel.set()
                    break
                if said is not None:
                    said.update(_last(output))
                if child.returncode:
                    raise RuntimeError("The model stopped without an answer.")
                return _answer("\n".join(reads(output.splitlines())))
            raise RuntimeError("Evaluation stopped.")
        finally:
            with self.lock:
                self._kill(child)
                self.child = None
            child.wait()
            child.stdin.close()
            child.stdout.close()
