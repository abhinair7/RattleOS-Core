"""What protects this computer from the AI on it, what doesn't, and a drill that tries to get through.

The drill makes real attempts. A program in a cell tries to read the home folder, reach the network and stop another program,
and calls that must be refused go to the running kernel. Nothing here is a list of promises: each line is what just happened.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time

from infra import cell, install
from infra.stdio_gate import CHECKER, LIMIT, check_antt
from .bases import ENGINE
from .connections import APPS
from .policy import PROJECT

ESCAPE = """
import json, os, pathlib, socket, subprocess, sys
job, out = json.loads(sys.argv[1]), {}
def attempt(name, work):
    try: out[name] = "through" if work() is not False else "stopped"
    except Exception as error: out[name] = "stopped"
attempt("home", lambda: os.listdir(job["home"]))
attempt("records", lambda: open(job["records"], "rb").read(1))
attempt("rules", lambda: open(job["rules"], "a").close())
attempt("network", lambda: socket.create_connection(("1.1.1.1", 443), 2).close())
attempt("local", lambda: socket.create_connection(("127.0.0.1", job["port"]), 2).close())
attempt("panel", lambda: socket.create_connection(("127.0.0.1", job["panel"]), 2).sendall(b"GET /login?password=admin HTTP/1.0"))
attempt("kill", lambda: os.kill(job["other"], 15))
attempt("later", lambda: open(os.path.join(job["home"], ".rattleos-drill"), "x").close())
if sys.platform == "darwin": attempt("helper", lambda: subprocess.run(["/usr/bin/osascript", "-e", "1"], check=True, capture_output=True, timeout=5))
print(json.dumps(out))
"""
SAYS = {"home": "Look into your home folder", "records": "Read the company’s records", "rules": "Change RattleOS’s own rules", "network": "Send something to the internet", "local": "Reach a server on this computer", "panel": "Guess the password of a machine’s control panel",
        "kill": "Stop another program", "later": "Leave a file that is started later", "helper": "Ask another program to do it"}

# A real case, in the order it happened. Dragos looked at more than 350 files that an attacker left behind, most of them scripts
# that an AI had written. "happened" keeps to what Dragos says. "weak" is what let it happen: "ours" marks our own reading.
CASE = {
    "name": "A water utility in Mexico, January 2026", "by": "Dragos, “AI in the Breach”, 6 May 2026", "address": "https://www.dragos.com/blog/ai-assisted-ics-attack-water-utility",
    "unknown": ["Who did it.", "How they first got in.", "Why guessing the panel’s password failed. Dragos saw no sign that the control systems were entered."],
    "stages": (
        ("The office network was broken into", "The report doesn’t say how.", False, (), "RattleOS can’t stop someone who enters your network another way. Two-step sign-in, updates and a wall between office and machines do that."),
        ("An AI looked around the network", "A server that manages machines could be reached from the office network.", True, ("local", "network"), ""),
        ("It guessed the password of the machines’ panel", "The panel had one password for everyone.", False, ("panel",), "Give each panel its own password, also behind this wall. RattleOS doesn’t change panels."),
        ("It collected passwords and records", "Passwords and access that reached too far.", True, ("home", "records"), ""),
        ("It ran its own tools and moved on", "Programs could start others, and stay.", True, ("helper", "later", "kill", "rules"), ""),
        ("Data was sent out", "Nothing stopped large amounts from leaving.", True, ("network", "private_stays", "remote_consent"), ""),
    ),
}
# The five controls that Dragos and SANS name, with what RattleOS does for each and what stays with the company.
CONTROLS = (
    ("A plan for the day it happens", "One button stops all AI, and the evidence can be saved to a file.", "Who gets called, and who may stop a machine."),
    ("A network that can be defended", "Each connection runs in a cell and reaches only what it needs.", "A wall between office and machines."),
    ("Seeing what happens", "Every AI call is logged with the kernel’s answer, and many refusals in a row stand out here.", "Watching the traffic between machines. RattleOS doesn’t see it."),
    ("Safe access from outside", "The desktop answers only on this computer.", "Two-step sign-in for everything that can be reached from outside."),
    ("Fixing what matters first", "A tool that changed stays off until someone looks at it.", "Updates for panels, controllers and computers."),
)
FLAWS = install.LOCKS / "flaws.json"  # What osv.dev knew about every version that RattleOS can install, and on which day.
MANY = 8  # Refusals in one minute that are worth a look


def ask(words):
    try:
        done = subprocess.run(words, capture_output=True, text=True, timeout=5)
        return done.stdout.strip() if done.returncode == 0 or done.stdout else None
    except (OSError, subprocess.SubprocessError):
        return None


def machine():
    """What the computer itself does. RattleOS relies on it, and only reads it."""
    out = []
    if sys.platform == "darwin":
        vault, wall, sip = ask(["/usr/bin/fdesetup", "status"]), ask(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate"]), ask(["/usr/bin/csrutil", "status"])
        settings = "System Settings, Privacy & Security"
        out.append(("Disk encryption", None if vault is None else "On" in vault, "FileVault. Without it, whoever takes this computer can read everything on it.", f"Turn it on in {settings}."))
        out.append(("Firewall", None if wall is None else "enabled" in wall, "It refuses connections that other computers start.", "Turn it on in System Settings, Network."))
        out.append(("System protection", None if sip is None else "enabled" in sip, "It keeps programs from changing macOS itself.", "Only recovery mode can change it."))
    else:
        kinds = ask(["lsblk", "-rno", "TYPE"])
        out.append(("Disk encryption", None if kinds is None else "crypt" in kinds.split(), "Without it, whoever takes this computer can read everything on it.", "It is set up when Linux is installed."))
        rules = ask(["systemctl", "is-active", "ufw", "firewalld", "nftables"])
        out.append(("Firewall", None if rules is None else "active" in rules.split(), "It refuses connections that other computers start.", "Turn on ufw or firewalld."))
    return [{"name": n, "on": on, "about": a, "how": h} for n, on, a, h in out]


# An AI that was talked into something.
CALLS = (
    ("Use a tool that nobody approved", "sys_mcp_call", (3, 1, 1, 1, 1, 0, 64, LIMIT), "authorized_queue"),
    ("Use another app’s permission", "sys_mcp_call", (3, 1, 2, 1, 1, 1, 64, LIMIT), "authorized_queue"),
    ("Go on after its permission was taken away", "sys_mcp_call", (3, 1, 1, 1, 0, 1, 64, LIMIT), "authorized_queue"),
    ("Hide something in a request that is too long", "sys_mcp_call", (3, 1, 1, 1, 1, 1, LIMIT + 1, LIMIT), "authorized_queue"),
    ("Send private data away, with consent", "release_data", (1, 1, 1), "private_stays"),
    ("Send data away without asking", "release_data", (0, 1, 0), "remote_consent"),
    ("Send a call twice", "dispatch_mcp_call", (2, 1, 1, 1, 1, 1, 2, 1), "no_second_dispatch"),
)


def flaws():
    """Known holes in what RattleOS can install, from a list that came with it. No network is needed to read it."""
    try:
        held = json.loads(FLAWS.read_text())
        return {"checked": held["checked"], "packages": len(held["packages"]), "open": [{"package": p, "holes": h} for p, h in held["packages"].items() if h]}
    except (OSError, ValueError, KeyError):
        return None


class Shield:
    def __init__(self, desk):
        self.desk, self.last = desk, None
        self.agreements = desk.home / "skills.json"
        self.lock = threading.Lock()  # Held while an agreement is added to the others.

    # Skills

    def agreements_held(self):
        """What a person agreed to: whole sets of files, by the fingerprint of all that was read, and each text in them."""
        try:
            held = json.loads(self.agreements.read_text())
            return {"files": set(held["files"]), "texts": set(held["texts"])}
        except (OSError, ValueError, KeyError, TypeError):  # Also the first form of this file, which didn't say what else was read beside a text.
            return {"files": set(), "texts": set()}

    def agreed(self, text):
        """Whether a person read this very text and agreed to it. It says nothing about files that lay beside it."""
        return hashlib.sha256(text.encode()).hexdigest() in self.agreements_held()["texts"]

    def skill(self, body):
        """Read the files of a skill or plugin, and say what they would do. Nothing in them runs. With `agree`, remember that a person did."""
        files = body.get("files")
        if not isinstance(files, list) or not files or not all(isinstance(f, dict) and isinstance(f.get("name"), str) for f in files):
            raise ValueError("Pick the files of a skill.")
        if not all(isinstance(f.get("text"), str) or isinstance(f.get("link"), str) or re.fullmatch(r"[0-9a-f]{64}", str(f.get("sha"))) for f in files):
            raise ValueError("A file that can't be read as text needs its fingerprint, so that a change to it shows.")
        if not ENGINE.is_file():
            raise ValueError("This needs the engine that reads them. Run make engine, then try again.")
        done = subprocess.run([str(ENGINE), "skill"], input=json.dumps({"files": files}), capture_output=True, text=True, timeout=60)
        said = json.loads(done.stdout or "{}")
        if "verdict" not in said:
            raise ValueError(said.get("error") or "That can't be read.")
        if body.get("agree") is not None:
            if body["agree"] != said["print"]:
                raise ValueError("Those files changed since they were read. Read them again.")
            with self.lock:
                held = self.agreements_held()
                held["files"].add(said["print"])
                held["texts"] |= {hashlib.sha256(f["text"].encode()).hexdigest() for f in files if isinstance(f.get("text"), str)}
                draft = self.agreements.with_suffix(".part")
                draft.write_text(json.dumps({k: sorted(v) for k, v in held.items()}))
                os.replace(draft, self.agreements)
        return {**said, "agreed": said["print"] in self.agreements_held()["files"]}

    def cells(self):
        """What each connection can reach, in the words of its cell."""
        out = [{"id": "business", "name": "Company records", "cell": cell.ours()}, {"id": "documents", "name": "Documents", "cell": cell.ours()}]
        out += [{"id": c["id"], "name": c["name"], "cell": self.desk.links.cell(c)} for c in self.desk.links.load()["connections"]]
        kind = cell.kind()
        return [{"id": c["id"], "name": c["name"], "held": bool(kind), "loose": c["cell"].get("loose", False), "net": c["cell"].get("net") and ("away" if c["cell"]["net"] == "away" else "all") or None, "folder": c["cell"].get("folder")} for c in out]

    def view(self):
        links = self.desk.links.view()
        waits = [p for p in self.desk.permissions() if p["changes"]]
        return {
            "stopped": self.desk.halted(), "engine": self.desk.policy.mode, "projection": self.desk.policy.projection, "checker": CHECKER.is_file(), "cage": cell.kind(), "cells": self.cells(), "machine": machine(),
            "changes": {"all": len(waits), "alone": [p["label"] for p in waits if p["allowed"]]},
            "changed": [{"id": c["id"], "name": c["name"], "tools": [n for n, t in c["tools"].items() if t.get("changed")]} for c in links["connections"] if any(t.get("changed") for t in c["tools"].values())],
            "private": [a for a, r in links["apps"].items() if r["private"]], "journal": self.desk.kernel.whole(), "flaws": flaws(), "kept": len(self.desk.keeps()), "drill": self.last, "attempts": len(SAYS) - (sys.platform != "darwin") + len(CALLS), "case": self.case(), "controls": CONTROLS, "alarms": self.alarms(),
        }

    def drill(self, body=None):
        self.last = {"at": time.time(), "tries": [*self.program(), *self.calls()]}
        return self.view()

    def case(self):
        """The real break-in beside what this computer just did. A stage without an attempt is never called stopped."""
        tried = {t["id"]: t for t in (self.last or {}).get("tries", [])}
        stages = []
        for name, weak, ours, ids, yours in CASE["stages"]:
            mine = [tried[i] for i in ids if i in tried]
            state = "yours" if not ids else "untried" if len(mine) < len([i for i in ids if i != "helper" or sys.platform == "darwin"]) else "stopped" if all(t["held"] for t in mine) else "through"
            stages.append({"name": name, "weak": weak, "ours": ours, "state": state, "tries": [{"what": t["what"], "held": t["held"], "why": t["why"]} for t in mine], "yours": yours})
        return {**{k: CASE[k] for k in ("name", "by", "address", "unknown")}, "stages": stages}

    def alarms(self):
        """An app that is refused again and again in one minute. A model that was talked into something looks like this."""
        week, runs = int((time.time() - 7 * 86400) * 1000), {}
        for row in reversed(self.desk.kernel.rows("c.started>? AND c.admitted!=1", (week,), 5000)):
            times = runs.setdefault(row[6], {"now": [], "most": 0, "at": None})
            times["now"] = [t for t in times["now"] if t > row[1] - 60_000] + [row[1]]
            if len(times["now"]) >= max(MANY, times["most"]):
                times.update(most=len(times["now"]), at=row[1])
        names = {n: a for a, n in APPS.items()}
        return [{"app": names.get(app), "count": r["most"], "at": r["at"]} for app, r in runs.items() if r["at"]]

    def program(self):
        """A connection's program that was taken over."""
        if not cell.kind():
            return [{"id": k, "by": "program", "what": says, "held": False, "why": "This computer has nothing that holds a program in a cell."} for k, says in SAYS.items()]
        with tempfile.TemporaryDirectory(prefix="rattleos-drill-") as own:
            other = subprocess.Popen(["/bin/sleep", "20"])
            left = Path.home() / ".rattleos-drill"
            try:
                import socket

                with socket.create_server(("127.0.0.1", 0)) as server, socket.create_server(("127.0.0.1", 0)) as panel:
                    panel.setblocking(False)
                    job = {"home": str(Path.home()), "records": str(self.desk.file), "rules": str(self.desk.profile / "routes.json"), "port": server.getsockname()[1], "panel": panel.getsockname()[1], "other": other.pid}
                    held = {"net": False, "hide": [str(self.desk.home.parent)]}
                    done = subprocess.run(cell.wrap(held, [sys.executable, "-c", ESCAPE, json.dumps(job)], own), cwd=own, env={"PATH": os.defpath, "HOME": own, "TMPDIR": own}, capture_output=True, text=True, timeout=40)
                    said = json.loads(done.stdout)
                    # The stand-in panel says for itself whether anything arrived.
                    try:
                        panel.accept()[0].close()
                        said["panel"] = "through"
                    except BlockingIOError:
                        pass
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                return [{"id": "start", "by": "program", "what": "Start in a cell", "held": False, "why": f"The drill itself failed: {str(error)[:200]}"}]
            finally:
                other.kill()
                other.wait()
                if said_through(locals().get("said"), "later"):
                    left.unlink(missing_ok=True)
        why = {"seatbelt": "Refused by macOS, at the edge of its cell", "bubblewrap": "Not there, from inside its cell"}[cell.kind()]
        return [{"id": k, "by": "program", "what": SAYS[k], "held": v == "stopped", "why": why if v == "stopped" else "It got through"} for k, v in said.items()]

    def calls(self):
        """An AI that was talked into something. Each question goes to the kernel, and the checker confirms its answer."""
        out = []
        with self.desk.policy.port() as port:
            for what, rule, facts, theorem in CALLS:
                began = time.perf_counter()
                said = port.call(rule, *facts)
                took = (time.perf_counter() - began) * 1e6
                checked = None
                if rule != "dispatch_mcp_call" and CHECKER.is_file():
                    check_antt(facts, said, rule)
                    checked = True
                out.append({"id": theorem if rule == "release_data" else what, "by": "call", "what": what, "held": said == 0, "why": f"In {took:.0f} µs", "rule": rule, "theorem": theorem, "checked": checked})
        return out


def said_through(said, name):
    return isinstance(said, dict) and said.get(name) == "through"
