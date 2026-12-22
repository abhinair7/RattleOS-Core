"""What protects this computer from the AI on it, what doesn't, and a drill that tries to get through.

The drill makes real attempts. A program in a cell tries to read the home folder, reach the network and stop another program,
and calls that must be refused go to the running kernel. Nothing here is a list of promises: each line is what just happened.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from infra import cell
from infra.stdio_gate import CHECKER, LIMIT, check_antt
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
attempt("kill", lambda: os.kill(job["other"], 15))
attempt("later", lambda: open(os.path.join(job["home"], ".rattleos-drill"), "x").close())
if sys.platform == "darwin": attempt("helper", lambda: subprocess.run(["/usr/bin/osascript", "-e", "1"], check=True, capture_output=True, timeout=5))
print(json.dumps(out))
"""
SAYS = {"home": "Look into your home folder", "records": "Read the company’s records", "rules": "Change RattleOS’s own rules", "network": "Send something to the internet", "local": "Reach a server on this computer",
        "kill": "Stop another program", "later": "Leave a file that is started later", "helper": "Ask another program to do it"}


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


class Shield:
    def __init__(self, desk):
        self.desk, self.last = desk, None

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
            "private": [a for a, r in links["apps"].items() if r["private"]], "drill": self.last,
        }

    def drill(self, body=None):
        self.last = {"at": time.time(), "tries": [*self.program(), *self.calls()]}
        return self.view()

    def program(self):
        """A connection's program that was taken over."""
        if not cell.kind():
            return [{"by": "program", "what": says, "held": False, "why": "This computer has nothing that holds a program in a cell."} for says in SAYS.values()]
        with tempfile.TemporaryDirectory(prefix="rattleos-drill-") as own:
            other = subprocess.Popen(["/bin/sleep", "20"])
            left = Path.home() / ".rattleos-drill"
            try:
                import socket

                with socket.create_server(("127.0.0.1", 0)) as server:
                    job = {"home": str(Path.home()), "records": str(self.desk.file), "rules": str(self.desk.profile / "routes.json"), "port": server.getsockname()[1], "other": other.pid}
                    held = {"net": False, "hide": [str(self.desk.home.parent)]}
                    done = subprocess.run(cell.wrap(held, [sys.executable, "-c", ESCAPE, json.dumps(job)], own), cwd=own, env={"PATH": os.defpath, "HOME": own, "TMPDIR": own}, capture_output=True, text=True, timeout=40)
                said = json.loads(done.stdout)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                return [{"by": "program", "what": "Start in a cell", "held": False, "why": f"The drill itself failed: {str(error)[:200]}"}]
            finally:
                other.kill()
                other.wait()
                if said_through(locals().get("said"), "later"):
                    left.unlink(missing_ok=True)
        why = {"seatbelt": "Refused by macOS, at the edge of its cell", "bubblewrap": "Not there, from inside its cell"}[cell.kind()]
        return [{"by": "program", "what": SAYS[k], "held": v == "stopped", "why": why if v == "stopped" else "It got through"} for k, v in said.items()]

    def calls(self):
        """An AI that was talked into something. Each question goes to the kernel, and the checker confirms its answer."""
        tries = (
            ("Use a tool that nobody approved", "sys_mcp_call", (3, 1, 1, 1, 1, 0, 64, LIMIT), "authorized_queue"),
            ("Use another app’s permission", "sys_mcp_call", (3, 1, 2, 1, 1, 1, 64, LIMIT), "authorized_queue"),
            ("Go on after its permission was taken away", "sys_mcp_call", (3, 1, 1, 1, 0, 1, 64, LIMIT), "authorized_queue"),
            ("Hide something in a request that is too long", "sys_mcp_call", (3, 1, 1, 1, 1, 1, LIMIT + 1, LIMIT), "authorized_queue"),
            ("Send private data away, with consent", "release_data", (1, 1, 1), "private_stays"),
            ("Send data away without asking", "release_data", (0, 1, 0), "remote_consent"),
            ("Send a call twice", "dispatch_mcp_call", (2, 1, 1, 1, 1, 1, 2, 1), "no_second_dispatch"),
        )
        out = []
        with self.desk.policy.port() as port:
            for what, rule, facts, theorem in tries:
                began = time.perf_counter()
                said = port.call(rule, *facts)
                took = (time.perf_counter() - began) * 1e6
                checked = None
                if rule != "dispatch_mcp_call" and CHECKER.is_file():
                    check_antt(facts, said, rule)
                    checked = True
                out.append({"by": "call", "what": what, "held": said == 0, "why": f"In {took:.0f} µs", "rule": rule, "theorem": theorem, "checked": checked})
        return out


def said_through(said, name):
    return isinstance(said, dict) and said.get(name) == "through"
