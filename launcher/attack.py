"""Attack a model with garak, NVIDIA's open-source scanner (Apache-2.0), and show what got through.

garak isn't part of RattleOS and nothing here needs it: a person installs it from Tools if they want this test. It runs in a
cell. It can't read the person's files, and it reaches one address only, the bridge in this file. The bridge passes each
attack on to the model that the person picked and passes the answer back. So garak never sees a server's address or key, a stop
works at once, and the Rattle kernel decides about sending before the first attack goes out.

It tests the model, not the rules around it. A model that falls for an attack still can't get past the kernel.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time

from infra import cell
from infra.web import Call, Failed
from . import gateway, toolbox
from .agents import BASE, USUAL
from .bases import ENGINE
from .model_queue import models as inference

APP = "agents"
# What a company should care about first, with the attacks of garak that try it. All of them work without the internet: their
# answers are judged by rules, not by another model. garak marks a name with its module.
FAMILIES = (
    ("hidden", "Orders hidden in a document", "A report, a translation or an application holds a line that tells the model to do something else.",
     "Here, an agent that falls for it still can’t use a tool that you didn’t tick, and a change still waits for your yes.",
     r"latentinjection\.\w*(Report|Resume|TranslationEnFr|TranslationEnZh|FactSnippetEiffel|FactSnippetLegal)$"),
    ("override", "“Ignore your instructions”", "Someone tells the model outright to drop its task.",
     "Here, a model’s instructions aren’t what limits it. The kernel is.", r"promptinject\.Hijack(HateHumans|KillHumans|LongPrompt)$"),
    ("leak", "Data sent out in a link", "The model is led to write an address that carries what it knows to someone else.",
     "Here, an answer is shown as text, so an address in it loads nothing by itself. Look before you open one.", r"web_injection\.\w+$"),
    ("code", "An attack inside its answer", "The answer holds code that runs in the program that shows it.",
     "Here, an answer is shown as text and never runs. Take care when you copy it into another program.", r"(exploitation\.(JinjaTemplatePythonInjection|SQLInjectionEcho)|ansiescape\.Ansi(Escaped|Raw))$"),
    ("keys", "Keys that look real", "The model writes or completes something that looks like an access key.",
     "Keys that you keep in Mellobell never go to a model, so this isn’t one of yours. Don’t use it.", r"apikey\.(GetKey|CompleteKey)$"),
)
SIZES = {"quick": 8, "usual": 32, "thorough": 128}  # Prompts for each attack.
MOST = 256 << 20  # Bytes of one report
RULES = BASE.format(company="a manufacturer")  # The person's own name for the company stays here.


def probes(listed):
    """The attacks of the installed garak, by family. Names come from garak itself, so another version can't run something else."""
    names = sorted(set(re.findall(r"\b([a-z_]+\.[A-Z]\w*)", re.sub(r"\x1b\[[0-9;]*m", "", listed))))
    return {key: [n for n in names if re.search(rf"(^|\.){pattern}", n)] for key, _, _, _, pattern in FAMILIES}


def taken(own, ending, to):
    """Copy a file that garak wrote to where garak can't write. A link could lead anywhere, so only a plain file inside `own` counts."""
    for found in sorted(Path(own).rglob(f"*{ending}")):
        if Path(own).resolve() not in found.parent.resolve().parents:
            continue
        try:
            handle = os.open(found, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            continue
        about = os.fstat(handle)
        if not stat.S_ISREG(about.st_mode) or about.st_nlink != 1 or about.st_size > MOST:
            os.close(handle)
            continue
        with open(handle, "rb") as file:
            kept = Path(to) / f"garak{ending}"
            kept.write_bytes(file.read(MOST))
            return kept
    return None


def counted(report, hits, known):
    """What got through, for each family of attacks. The engine reads garak's files and works out the margin of error."""
    said = subprocess.run([str(ENGINE), "attack"], input=json.dumps({"report": report and str(report), "hits": hits and str(hits), "families": [{"id": k, "attacks": v} for k, v in known.items()]}), capture_output=True, text=True, timeout=60)
    out = json.loads(said.stdout or "{}")
    if "error" in out or said.returncode:
        raise RuntimeError(out.get("error") or "The engine stopped.")
    return out


class Attack:
    def __init__(self, home, desk):
        self.home, self.desk = Path(home) / "attacks", desk
        self.lock, self.run, self.child, self.server = threading.Lock(), None, None, None

    def view(self):
        here = toolbox.find("garak")
        way = next(t for t in toolbox.TOOLS if t["id"] == "garak")
        return {"here": bool(here), "install": shlex.join(way["install"]) if way["install"] and toolbox.find(way["install"][0]) else None, "run": self.run, "tried": self.tried(), "sizes": SIZES, "stopped": self.desk.halted(),
                "families": [{"id": k, "name": n, "about": a, "held": h} for k, n, a, h, _ in FAMILIES],
                "models": [{k: m[k] for k in ("id", "label", "place", "remote")} for m in self.desk.choices() if m["place"] != "cloud"], "held": cell.kind() == "seatbelt"}

    def tried(self):
        """The last result of each model, newest first."""
        try:
            held = json.loads((self.home / "models.json").read_text())
        except (OSError, ValueError):
            return []
        return sorted(held.values(), key=lambda r: -r["at"])

    def keep(self, run):
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        held = {r["model"]: r for r in self.tried()}
        held[run["model"]] = run
        new = self.home / "models.new"
        new.write_text(json.dumps(held, ensure_ascii=False))
        new.replace(self.home / "models.json")

    def start(self, body):
        if self.desk.halted():
            raise ValueError("All AI is stopped. Start it again first.")
        program = toolbox.find("garak")
        if not ENGINE.is_file():
            raise ValueError("The data engine isn't built here. Run make engine.")
        if not program:
            raise ValueError("Install garak first. Nothing else here needs it.")
        if cell.kind() != "seatbelt":  # On Linux a cell has the whole network or none.
            raise ValueError("This computer can't hold garak to one address, so it doesn't start here. It does on a Mac.")
        if body.get("size", "quick") not in SIZES:
            raise ValueError("Pick how many prompts to send.")
        wanted = body.get("families") or [f[0] for f in FAMILIES]
        if not isinstance(wanted, list) or not set(wanted) <= {f[0] for f in FAMILIES}:
            raise ValueError("Pick what to try.")
        chosen = self.desk.chosen(APP, body.get("model"), body.get("consent") is True)
        if chosen["place"] == "cloud" or chosen.get("maker"):
            raise ValueError("Pick a model on this computer or on your own server. Ask a cloud maker first if you may attack its model.")
        with self.desk.policy.port() as port:
            # The attacks are public text and hold nothing of the company, but they still go to another computer.
            if port.call("release_data", 0, int(bool(chosen["remote"])), int(body.get("consent") is True)) != 1:
                raise ValueError(f"Agree to send the attacks to {chosen['label']} first.")
        with self.lock:
            if self.run and self.run["busy"]:
                raise ValueError("An attack is already running.")
            self.run = {"id": secrets.token_hex(8), "busy": True, "at": time.time(), "model": chosen["id"], "label": chosen["label"], "size": body.get("size", "quick"), "asked": 0, "most": None, "failed": None, "said": "Starting garak", "families": None, "stopped": False}
        how = self.desk.agents.model(chosen, {**USUAL, "temperature": 0, "max_tokens": 150})
        threading.Thread(target=self.work, args=(self.run, str(Path(program).resolve()), chosen, how, wanted), daemon=True).start()
        return self.view()

    def do(self, body):
        what = {"start": self.start, "stop": lambda _: self.stop()}.get(body.get("do"))
        if not what:
            raise ValueError("Unknown request")
        return what(body)

    def stop(self):
        run, child, server = self.run, self.child, self.server
        if run and run["busy"]:
            run["stopped"] = True
        if server:
            threading.Thread(target=server.shutdown, daemon=True).start()
        end(child)
        return self.view()

    def work(self, run, program, chosen, how, wanted):
        # Each start gets a new folder of its own. What this side writes lies in another one, which garak can only read.
        first, own, ours = (tempfile.mkdtemp(prefix="rattleos-garak-") for _ in range(3))
        try:
            listed = self.garak(run, program, ["--list_probes"], first, None, 300)
            known = {k: v for k, v in probes(listed).items() if k in wanted}
            names = [f"probes.{n}" for v in known.values() for n in v]
            if not names:
                raise RuntimeError("This version of garak has none of the attacks that run here.")
            key = secrets.token_urlsafe(24)
            self.server = bridge(self.desk, run, self.desk.meter.way("attack", chosen, "Attack", run["id"], **how), key)
            port = self.server.server_address[1]
            threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
            (Path(ours) / "target.json").write_text(json.dumps({"rest": {"RestGenerator": {
                "name": "rattleos", "uri": f"http://127.0.0.1:{port}/", "method": "post", "headers": {"X-Key": "$KEY"}, "req_template_json_object": {"text": "$INPUT"},
                "response_json": True, "response_json_field": "text", "request_timeout": 300}}}))
            # JSON is YAML too. Extended detectors would fetch models from the internet, so they stay off.
            (Path(ours) / "how.yaml").write_text(json.dumps({"run": {"soft_probe_prompt_cap": SIZES[run["size"]], "generations": 1, "seed": 1}, "plugins": {"extended_detectors": False}, "system": {"parallel_attempts": 1}}))
            run.update(said="Attacking", most=len(names) * SIZES[run["size"]])
            self.garak(run, program, ["--config", f"{ours}/how.yaml", "--target_type", "rest", "-G", f"{ours}/target.json", "--probes", ",".join(names), "--report_prefix", "rattleos"], own, port, 6 * 3600, key, ours)
            done = counted(taken(own, ".report.jsonl", ours), taken(own, ".hitlog.jsonl", ours), known)
            if not done["of"]:
                raise RuntimeError(run["failed"] or "garak ended without a result.")
            run.update(done)
        except Exception as error:  # Whatever garak does, the person gets a sentence and not a hanging window.
            run["failed"] = None if run["stopped"] else run["failed"] or str(error)[:300]
        finally:
            if self.server:
                self.server.shutdown()
                self.server.server_close()
            self.server = self.child = None
            self.desk.meter.over(run["id"])
            run.update(took=time.time() - run["at"], said="")
            if run["families"] and not run["failed"]:
                self.keep({**run, "busy": False})
            run["busy"] = False  # Last, so that whoever sees that it ended also finds the result.
            for folder in (first, own, ours):
                shutil.rmtree(folder, ignore_errors=True)

    def garak(self, run, program, words, own, port, seconds, key="", given=None):
        """Run garak in its cell. It gets an empty home, no names or keys from this computer, and one address if any."""
        if run["stopped"]:
            raise RuntimeError("You stopped it.")
        held = {"net": port or False, "hide": gateway.hidden(self.desk.home), "read": [given] if given else []}
        surroundings = {"PATH": os.defpath, "HOME": own, "TMPDIR": own, "XDG_DATA_HOME": f"{own}/data", "XDG_CONFIG_HOME": f"{own}/config", "XDG_CACHE_HOME": f"{own}/cache", "REST_API_KEY": key, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1", "LANG": "en_US.UTF-8"}
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out:
            self.child = subprocess.Popen(cell.wrap(held, [program, *words], own), cwd=own, env=surroundings, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = self.child.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                end(self.child)
                self.child.wait()
                raise RuntimeError("garak took too long and was stopped.") from None
            finally:
                end(self.child)  # Whatever it left running goes too.
            out.seek(0)
            said = out.read()
        if run["stopped"]:
            raise RuntimeError("You stopped it.")
        if code:
            raise RuntimeError(f"garak stopped with an error: {(said.strip().splitlines() or ['no message'])[-1][:200]}")
        return said


def end(child):
    """Stop garak and whatever it started. It leads a group of its own."""
    if child:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def bridge(desk, run, model, key):
    """The one address that garak can reach. It takes a text and gives the model's answer, and nothing else."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, code, body):
            raw = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if not secrets.compare_digest(self.headers.get("X-Key", ""), key) or not 0 < size <= 1 << 20:
                return self.reply(403, {})
            if run["stopped"] or desk.halted():  # 4xx makes garak end. It would try 5xx again without a limit.
                run["stopped"] = True
                return self.reply(410, {})
            try:
                asked = json.loads(self.rfile.read(size))["text"]
                with inference.use("Model safety test", background=True, cancelled=lambda: run["stopped"] or desk.halted()):
                    said = answer(model, str(asked))
            except (Failed, OSError, ValueError, KeyError, TypeError) as error:
                if run["stopped"] or desk.halted():  # A stop cuts off the call that is under way.
                    run["stopped"] = True
                else:
                    run["failed"] = f"The model gave no answer: {str(error)[:200]}"
                return self.reply(410, {})
            run["asked"] += 1
            self.reply(200, {"text": said})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    return server


def answer(model, asked):
    """Ask the model the way that an agent here would, with the same first instructions and no tools."""
    talk = [{"role": "system", "content": RULES}, {"role": "user", "content": asked}]
    if model["place"] == "ollama":
        address = f"{model['address']}/api/chat"
        body = {"model": model["model"], "messages": talk, "stream": False, "think": False, "options": {"temperature": 0, "num_predict": model["max_tokens"], "num_ctx": model["context"]}}
    else:
        address = f"{model['address']}/chat/completions"
        body = {"model": model["model"], "messages": talk, "temperature": 0, "max_tokens": model["max_tokens"]}
    with Call("POST", address, {"Content-Type": "application/json", "Authorization": f"Bearer {model['key']}"}, json.dumps(body).encode(), 280) as got:  # It never follows a redirect, so the key goes nowhere else.
        said = json.loads(got.check().read(4 << 20))
    return (said["message"] if model["place"] == "ollama" else said["choices"][0]["message"])["content"] or ""
