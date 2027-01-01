"""Runs the whole desktop with every way to the internet blocked, uses each department, and fails if anything tried to get out.

    python3 ci/offline.py                this checkout
    python3 ci/offline.py FOLDER         an unpacked download
    python3 ci/offline.py --model NAME   every AI window too, with a model that Ollama has on this computer
    python3 ci/offline.py --stick NAME   from a USB stick with that name, and then looks for anything readable outside of memory

It starts with an empty home and only the programs that every computer has: no Ollama, no Node, no Claude Code. What tries to reach
another computer is refused and written down with the line of code that did it. Nothing is installed, and the folder is thrown away.
With a model, a second Ollama starts that macOS itself keeps off the network. Rattle OS reaches it by its address alone.
"""

import argparse
import atexit
import hashlib
from datetime import date, timedelta
import http.client
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROGRAMS = "curl wget git npm npx node uv uvx pip pip3 brew docker podman ollama claude codex gh aws gcloud az kubectl ssh scp cargo".split()
# Python programs, with their children: only this computer can be reached, and a name is looked up only if it is this computer's.
GUARD = '''
import os, socket, traceback
def _near(host):
    host = str(host or "").strip("[]").lower()
    return host in ("", "localhost", "::1", "0.0.0.0", "::") or host.startswith("127.") or host.endswith(".localhost")
def _note(what):
    lines = [f"{f.filename.split('RattleOS-Core/')[-1]}:{f.lineno}" for f in traceback.extract_stack()[:-2] if "sitecustomize" not in f.filename]
    with open(os.environ["RATTLEOS_GUARD"], "a") as out:
        out.write(f"{what}  from {' < '.join(reversed(lines[-6:]))}\\n")
_connect, _look = socket.socket.connect, socket.getaddrinfo
def connect(self, address):
    if self.family != socket.AF_UNIX and not _near(address[0]):
        if self.type != socket.SOCK_DGRAM or address[0] != "192.0.2.1":  # Asks this computer whether it has a route, and sends nothing.
            _note(f"connect {address[0]}:{address[1]}")
        raise OSError(51, "Network is unreachable")
    return _connect(self, address)
def getaddrinfo(host, *more, **named):
    if not _near(host.decode() if isinstance(host, bytes) else host):
        _note(f"look up {host}")
        raise socket.gaierror(8, "The network is off")
    return _look(host, *more, **named)
socket.socket.connect, socket.getaddrinfo = connect, getaddrinfo
socket.socket.connect_ex = lambda self, address: _connect(self, address) or 0 if self.family == socket.AF_UNIX or _near(address[0]) else (_note(f"connect {address[0]}:{address[1]}"), 51)[1]
'''
# What people do on an ordinary day, one of each kind of work. Nothing here may need a model or a network.
DAY = [
    ("Set up a company", "start", {"name": "Offline", "currency": "USD", "tax": "0", "sample": True}),
    ("Ask the records", "answer", {"text": "which orders are late"}),
    ("Speak a change", "say", {"text": "stop mill 1 because of coolant"}),
    ("Promise a date", "promise", {"quantity": 20}),
    ("Where time goes", "time", {"days": 28}),
    ("Early signals", "signals", {"do": "example"}),
    ("Look for a part number in a manual", "find", {"text": "heat K7741 yield"}),
    ("Answer from the manuals", "document-answer", {"text": "what is the yield of heat K7741"}),
    ("Work out where AI pays", "industry", {"do": "say", "text": "We are an HVAC company with 120 technicians"}),
    ("Say anything to the one field", "say", {"text": "why does the lathe produce so much scrap?"}),
    ("Argue about what to build", "builder", {"do": "say", "text": "Every morning somebody copies late orders into an email"}),
    ("Describe a circuit board", "pcb", {"do": "words", "words": "A board with a temperature sensor and RS-485"}),
    ("Cut a part before the machine does", "cut", {"sample": True}),
    ("Ask the kernel", "judge", {"approved": False}),
    ("Replay the attacks", "shield", {}),
    ("Check every store", "care", {"do": "check"}),
    ("Back up", "backups", {"make": True}),
    ("Query", "sql", {"text": "SELECT count(*) FROM orders"}),
    ("Make a database", "bases", {"do": "create", "sample": "castings"}),
    ("Train a model on it", "bases", {"do": "train", "id": "castings-made-up", "table": "Castings", "target": "Strength", "together": "Heat"}),
    ("Read a skill", "skill", {"files": [{"name": "SKILL.md", "text": "---\nname: sums\n---\nRead the file and add it up."}]}),
]
# The same for a model on this computer. What it says is printed, since only a person can judge the wording.
THOUGHT = [
    ("Ask the records", "ask", {"text": "Which orders are late?"}),
    ("Ask for a change", "ask", {"text": "Set the stock of $product to 40."}),
    ("Ask the documents", "ask", {"text": "What torque do our documents give for the housing screws?"}),
    ("Ask about an open window", "ask", {"text": "Which machine runs hottest?", "screen": {"window": "production", "name": "Production", "private": False, "picked": "", "text": "Mill 1 | 61.5 C\nMill 2 | 88.0 C\nLathe | 47.2 C"}}),
    ("Run an agent", "agents", {"do": "start", "ask": "What does the procedure say about torque? Quote it.", "rules": "Answer from the documents in one sentence.", "documents": ["$document"], "search": True}),
    ("Draft a workflow", "flows", {"do": "draft", "words": "Every morning, list the orders that are late and write a short note to the planner."}),
    ("Draft a database", "bases", {"do": "draft", "words": "Calibration of our measuring tools: which tool, when it was checked, when it is due and who did it"}),
    ("Read a board from words", "pcb", {"do": "words", "words": "A battery powered board that measures temperature and talks over RS-485"}),
    ("Write test questions", "tune", {"do": "draft", "documents": ["$document"]}),
]
SHUT = """(version 1)(allow default)(deny network*)(allow network* (remote unix-socket) (local unix-socket))
(allow network-bind network-inbound (local ip "localhost:*"))(allow network-outbound (remote ip "localhost:*"))"""


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def end(child):
    """A program and everything that it started, also when this one breaks off."""
    try:
        os.killpg(child.pid, signal.SIGTERM)
        child.wait(20)
    except (OSError, subprocess.TimeoutExpired):
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)


class Ollama:
    """Ollama with this computer's models, and no way out: macOS refuses it every address but this computer's."""

    def __init__(self, box):
        real = shutil.which("ollama") or "/Applications/Ollama.app/Contents/Resources/ollama"
        if sys.platform != "darwin" or not os.path.exists(real):
            sys.exit("This part needs a Mac with Ollama.")
        self.port, self.log = free(), open(Path(box) / "ollama", "w")
        self.on = subprocess.Popen(["/usr/bin/sandbox-exec", "-p", SHUT, os.path.realpath(real), "serve"], env={**os.environ, "OLLAMA_HOST": f"127.0.0.1:{self.port}"}, stdout=self.log, stderr=self.log, start_new_session=True)
        atexit.register(end, self.on)


def think(desk, model, product, only):
    """Every window that uses a model. Gives the names of those that failed."""
    trouble, document = [], json.loads(desk.ask("/api/desk/documents")[1])["rows"][0]["id"]
    # Every app may read it, as a person would allow. The scan stays closed.
    for row in json.loads(desk.ask("/api/desk/documents")[1])["rows"]:
        status, said = desk.ask("/api/desk/document", {"id": row["id"], "stays": True, "apps": ["assistant", "agents"]})
        if status != 200:
            sys.exit(f"The document's rule wasn't taken: {said[:300].decode()}")
    for name, path, body in THOUGHT:
        if only and only.lower() not in name.lower():
            continue
        body = json.loads(json.dumps(body).replace('"$document"', json.dumps(document)).replace("$product", product))
        began, bad = time.time(), ""
        status, said = desk.ask(f"/api/desk/{path}", {**body, "model": model}, 200)
        held = json.loads(said)
        if status != 200:
            bad = said[:300].decode()
        elif path == "ask":
            while held["busy"] and time.time() - began < 300:
                time.sleep(.3)
                held = json.loads(desk.ask("/api/desk/assistant")[1])
            last = [t for t in held["chat"] if t["who"] == "assistant"][-1]
            bad = last["text"] if last.get("failed") or held["busy"] else ""
            if name == "Ask for a change" and not [c for c in held["cards"] if c["state"] == "waiting"]:
                bad = bad or f"No card waits for a person. {last['text']}"
            said = f"{[s['label'] for s in last['steps']]} {last['text']}"
        elif path == "agents":
            while held["run"]["busy"] and time.time() - began < 300:
                time.sleep(.3)
                held = json.loads(desk.ask("/api/desk/agents", {"do": "run"})[1])
            bad = held["run"]["answer"] if held["run"].get("failed") or held["run"]["busy"] else ""
            said = held["run"]["answer"]
        else:
            said = json.dumps({k: v for k, v in held.items() if k not in ("runs", "now", "models")})[:900]
        print(f"{'FAIL' if bad else 'ok  '}  {name}: {time.time() - began:.1f} s\n        {bad or said}", flush=True)
        if bad:
            trouble.append(name)
    return trouble


def on_stick(desk, name):
    """Moves the company that was just set up to a stick, and waits until it is open again."""
    status, said = desk.ask("/api/desk/stick", {"do": "make", "stick": f"/Volumes/{name}" if sys.platform == "darwin" else name})
    if status != 200:
        sys.exit(f"The stick wasn't taken: {said[:300].decode()}")
    for _ in range(100):
        time.sleep(.2)
        try:
            now = json.loads(desk.ask("/api/desk/stick")[1])
        except (OSError, http.client.HTTPException, ValueError):
            continue
        if now["state"] == "open":
            return
        if now["state"] == "whole" and now["said"]:
            sys.exit(now["said"])
    sys.exit("The stick never opened.")


def readable(desk, words, stick):
    """Files outside of memory with words that only the records and the questions have."""
    places = [desk.box, desk.profile, Path("/Volumes") / stick if sys.platform == "darwin" else Path(stick)]
    return [f"{f} has {w}" for top in places for f in top.rglob("*") if f.is_file() and f.suffix != ".pyc" and "before the stick" not in str(f) for w in words if w.encode() in f.read_bytes()]


class Desk:
    def __init__(self, folder, box, more=None):
        self.box, self.port, self.out = Path(box), free(), Path(box) / "out"
        (self.box / "guard").mkdir()
        (self.box / "guard/sitecustomize.py").write_text(GUARD)
        (self.box / "bin").mkdir()
        self.tried = self.box / "tried"
        self.tried.touch()
        for name in PROGRAMS:
            # A program from this computer that is asked for its version, or to speak to this computer, does no harm. The rest would leave it.
            real = next((p for p in (f"/usr/bin/{name}", f"/bin/{name}") if name in ("curl", "git") and os.path.exists(p)), "")
            allowed = 'case "$*" in *127.0.0.1*|*localhost*|"-q -K -"|--version) exec %s "$@";; esac; ' % real if real else ""
            (self.box / "bin" / name).write_text(f'#!/bin/sh\n{allowed}echo "program {name} $*" >> "{self.tried}"\nexit 7\n' if real else f"#!/bin/sh\necho 'program {name}' \"$*\" >> \"{self.tried}\"\nexit 7\n")
            (self.box / "bin" / name).chmod(0o755)
        home = self.box / "home"
        home.mkdir()
        (self.box / "temporary").mkdir()
        work = (home / "work").resolve()  # Not the usual name, so that this checkout's own permissions and journal stay out of it.
        self.profile = folder / ".local" / f"company-{hashlib.sha256(str(work).encode()).hexdigest()[:8]}"
        self.env = {"HOME": str(home), "TMPDIR": str(self.box / "temporary"), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "PYTHONPATH": str(self.box / "guard"), "RATTLEOS_GUARD": str(self.tried), **(more or {})}
        self.on = subprocess.Popen([sys.executable, "launch.py", "--port", str(self.port), "--no-open", "--home", str(work)], cwd=folder, env=self.env, stdout=open(self.out, "w"), stderr=subprocess.STDOUT, start_new_session=True)
        atexit.register(end, self.on)
        # Match only this launcher's loopback URL. Never print its bearer link on failure.
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            status = self.on.poll()
            if status is not None:
                sys.exit(f"Offline launcher exited before readiness (status {status}).")
            match = re.search(rf"(?m)^Mello is at http://127[.]0[.]0[.]1:{self.port}/#([A-Za-z0-9_-]+)$", self.out.read_text())
            if match:
                self.token = match[1]
                break
            time.sleep(.25)
        else:
            sys.exit("Offline launcher did not announce its loopback URL within 120 seconds.")

    def give(self, file):
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=90)
        try:
            line.request("POST", "/api/desk/documents", file.read_bytes(), {"X-Token": self.token, "X-Name": file.name})
            answer = line.getresponse()
            return answer.status, answer.read()
        finally:
            line.close()

    def ask(self, path, body=None, wait=90):
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=wait)
        try:
            line.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), {"X-Token": self.token, "Content-Type": "application/json"})
            answer = line.getresponse()
            return answer.status, answer.read()
        finally:
            line.close()


def pages(folder):
    """Every page that the desktop gives out, read from the program itself, so that a new one is tried too."""
    code = "import re,json,launcher.desk as d,launcher.workbench as w,inspect; print(json.dumps(sorted(set(re.findall(r'\"(/api/desk[a-z/-]*)\":', inspect.getsource(d.Desk.get))) | {'/api/desk/' + n for n in re.findall(r'\"([a-z]+)\":', inspect.getsource(w.Workbench.pages))})))"
    done = subprocess.run([sys.executable, "-c", code], cwd=folder, capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def main(folder=ROOT, model=None, only=None, stick=None):
    trouble = []
    with tempfile.TemporaryDirectory() as box:
        ollama = Ollama(box) if model else None
        desk = Desk(folder, box, {"OLLAMA_HOST": f"127.0.0.1:{ollama.port}"} if model else None)
        try:
            for name, path, body in DAY[:1] if only else DAY:
                began = time.time()
                if path == "promise":
                    body = {**body, "product": json.loads(desk.ask("/api/desk")[1])["products"][0]["name"], "day": (date.today() + timedelta(days=90)).isoformat()}
                status, said = desk.ask(f"/api/desk/{path}", body)
                print(f"{'ok  ' if status == 200 else 'FAIL'}  {name}: {time.time() - began:.1f} s" + ("" if status == 200 else f"  {said[:200].decode()}"))
                if status != 200:
                    trouble.append(name)
                if path == "start":
                    for file in sorted((folder / "tests/documents").iterdir()):
                        status, said = desk.give(file)
                        # Pictures are still read by the Mac alone. Anywhere else it has to say so, and nothing worse may happen.
                        later = sys.platform != "darwin" and b"Pictures can only be read on a Mac" in said
                        print(f"{'ok  ' if status == 200 else 'none' if later else 'FAIL'}  Read {file.name}" + ("" if status == 200 else f"  {said[:200].decode()}"))
                        if status != 200 and not later:
                            trouble.append(file.name)
                    if stick:
                        on_stick(desk, stick)
            if model:
                trouble += think(desk, model, json.loads(desk.ask("/api/desk")[1])["products"][0]["name"], only)
            all_pages = [] if only else pages(folder)
            for path in all_pages:
                try:
                    status, said = desk.ask(path)
                except (OSError, http.client.HTTPException) as error:
                    status, said = 0, f"No answer: {error}".encode()
                if status != 200:
                    trouble.append(path)
                    print(f"FAIL  {path}: {said[:200].decode()}")
            print(f"{len(all_pages)} pages opened")
            if stick:
                end(desk.on)
                left = readable(desk, ["Atlas Test Range", "K7741", "housing screws", "runs hottest"], stick)
                print("\n".join(left) or "Nothing readable is left on this computer or on the stick")
                trouble += left
        finally:
            end(desk.on)
            if ollama:
                end(ollama.on)
            shutil.rmtree(desk.profile, ignore_errors=True)
        if trouble:
            print(desk.out.read_text()[-3000:])
        tried = sorted(set(desk.tried.read_text().splitlines()))
        for line in tried:
            print("OUT  ", line)
    return not trouble and not tried


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # So that what it started ends too.
    asked = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    asked.add_argument("folder", nargs="?", type=Path, default=ROOT)
    asked.add_argument("--model")
    asked.add_argument("--only", help="part of the name of an AI step")
    asked.add_argument("--stick", help="the name of a USB stick that is plugged in")
    asked = asked.parse_args()
    sys.exit(not main(asked.folder.resolve(), asked.model, asked.only, asked.stick))
