#!/usr/bin/env python3
"""Stands between any AI and any MCP server, and holds the AI to rules that are written as sentences.

    python3 gate.py rules.txt -- npx -y some-mcp-server      what a client starts in place of the server
    python3 gate.py --show rules.txt -- npx -y some-server   how each sentence is understood, and nothing else

A key that the server needs is passed on by name: --key GITHUB_TOKEN. What was asked, and what became of it, stays in ~/.rattle-gate.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import launch
from infra import plain

ROOT = Path(__file__).resolve().parent


def tools(command, keys):
    """What the server can do, in its own words."""
    asks = [{"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "RattleOS", "version": "1"}}}, {"method": "notifications/initialized"}]
    found, cursor = [], None
    env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home()), **{k: os.environ[k] for k in keys}}
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env) as server:
        try:
            def say(packet):
                server.stdin.write(json.dumps({"jsonrpc": "2.0", **packet}) + "\n")
                server.stdin.flush()
                while "id" in packet:
                    line = server.stdout.readline()
                    if not line:
                        raise OSError("The server ended without an answer.")
                    answer = json.loads(line)
                    if answer.get("id") == packet["id"]:
                        return answer.get("result") or {}

            for packet in asks:
                say(packet)
            for n in range(1, 50):
                said = say({"id": n, "method": "tools/list", "params": {"cursor": cursor} if cursor else {}})
                found, cursor = found + said.get("tools", []), said.get("nextCursor")
                if not cursor:
                    return found
            raise OSError("The server's list of tools has no end.")
        finally:
            server.kill()


def main():
    words = sys.argv[1:]
    if "--" not in words:
        sys.exit(__doc__.strip())
    cut = words.index("--")
    parser = argparse.ArgumentParser(prog="gate.py")
    parser.add_argument("rules", type=Path)
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--key", action="append", default=[])
    parser.add_argument("--home", type=Path, default=Path.home() / ".rattle-gate")
    args, command = parser.parse_args(words[:cut]), words[cut + 1:]
    if not command:
        sys.exit("Write the server's command after the two dashes.")
    if missing := [k for k in args.key if k not in os.environ]:
        sys.exit(f"There is no {missing[0]} in the environment.")
    try:
        text = args.rules.read_text()
        listed = tools(command, args.key)
        rules = plain.read(text, listed)
    except (OSError, ValueError) as error:  # Nothing starts on a rule that isn't clear.
        sys.exit(f"The gate stays shut. {error}")
    if args.show:
        wide = max(len(t["name"]) for t in listed)
        print("\n".join(f"{name:{wide}}  {means}" for name, means in plain.explain(rules, listed)))
        return
    if not launch.install_prebuilt() and not (ROOT / ".build/host/policy-host").is_file():
        sys.exit("The kernel isn't built for this computer yet. Run python3 launch.py once.")
    home = args.home / hashlib.sha256(json.dumps([str(args.rules.resolve()), command]).encode()).hexdigest()[:16]
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    routes = home / "routes.json"
    routes.touch(mode=0o600)
    routes.write_text(json.dumps({"tools": {"argv": command, "allow": [], "rules": text, **({"secrets": {k: f"env:{k}" for k in args.key}} if args.key else {})}}))
    os.execv(sys.executable, [sys.executable, str(ROOT / "mcp_gate.py"), str(routes), "tools", "--host-projection"])


if __name__ == "__main__":
    main()
