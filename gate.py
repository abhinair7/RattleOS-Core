#!/usr/bin/env python3
"""Stands between any AI and any MCP server, and holds the AI to rules that are written as sentences.

    python3 gate.py --look                                   what your AI could do today, with every tool it is connected to
    python3 gate.py --show rules.txt -- npx -y some-server   how each sentence is understood. Without a file it writes one first
    python3 gate.py --try rules.txt -- npx -y some-server    what would still get through, tried on your own tools
    python3 gate.py rules.txt -- npx -y some-mcp-server      what a client starts in place of the server

A key that the server needs is passed on by name: --key GITHUB_TOKEN. What was asked, and what became of it, stays in ~/.rattle-gate.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import threading

import launch
from infra import plain, tryout
from infra.stdio_gate import pin

ROOT = Path(__file__).resolve().parent


WAIT = 60  # Seconds for a server to say what it can do. Its first start can include a download.
# Where the programs keep the servers that a person added. The folder's own .mcp.json isn't read: somebody else may have written it.
CLIENTS = (
    ("Claude Code", ".claude.json"),
    ("Claude Desktop", "Library/Application Support/Claude/claude_desktop_config.json"),
    ("Claude Desktop", ".config/Claude/claude_desktop_config.json"),
    ("Cursor", ".cursor/mcp.json"),
    ("Windsurf", ".codeium/windsurf/mcp_config.json"),
)
CAN = {"delete": "Delete", "pay": "Pay", "send": "Send", "change": "Change", "add": "Add", None: "Unclear", "read": "Read"}


def tools(command, given, wait=WAIT):
    """What the server can do, in its own words."""
    asks = [{"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "RattleOS", "version": "1"}}}, {"method": "notifications/initialized"}]
    found, cursor = [], None
    env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home()), **given}
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env) as server:
        late = threading.Timer(wait, server.kill)
        late.start()
        try:
            def say(packet):
                server.stdin.write(json.dumps({"jsonrpc": "2.0", **packet}) + "\n")
                server.stdin.flush()
                while "id" in packet:
                    line = server.stdout.readline()
                    if not line:
                        raise OSError("The server gave no answer.")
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
            late.cancel()
            server.kill()


def connected(home):
    """The servers that a person's own programs start, each once: who uses it, its name, its command and what it is given."""
    seen = {}
    for client, path in CLIENTS:
        try:
            said = json.loads((home / path).read_text())
            groups = [said, *(said.get("projects") or {}).values()]
            for name, server in ((n, s) for g in groups for n, s in (g.get("mcpServers") or {}).items() if not s.get("disabled")):
                command = [server["command"], *map(str, server.get("args") or [])] if server.get("command") else None
                key = json.dumps(command or server.get("url") or name)
                seen.setdefault(key, (client, name, command, {k: os.path.expandvars(str(v)) for k, v in (server.get("env") or {}).items()}))
        except (OSError, ValueError, AttributeError, TypeError):  # Not there, or not in a form that I know.
            continue
    return list(seen.values())


def look(servers):
    """What an AI could do with these, sorted by what a person would worry about first. Nothing is called."""
    count = dict.fromkeys(CAN, 0)
    for client, name, command, given in servers:
        print(f"\n{name}" + (f", in {client}" if client else ""))
        if command is None:
            print("  It runs somewhere else, so I can't ask it from here.")
            continue
        try:
            listed = tools([os.path.expandvars(part) for part in command], given)
        except (OSError, ValueError) as error:
            print(f"  I couldn't ask it. {error}")
            continue
        for what, word in CAN.items():
            mine = [t["name"] for t in listed if plain.kind(t)[0] == what]
            count[what] += len(mine)
            if mine:
                print(f"  {word:8} {', '.join(mine[:12])}" + (f" and {len(mine) - 12} more" if len(mine) > 12 else ""))
    risky = [f"{count[k]} can {word.lower()}" for k, word in CAN.items() if k not in (None, "read") and count[k]]
    if not any(count.values()):
        return
    print(f"\nOf {sum(count.values())} tools, " + (", ".join(risky) if risky else "none says that it changes anything") + (f", and {count[None]} don't say what they do" if count[None] else "") + ".")
    print("This goes by their names and marks. Nothing was called.")
    if risky or count[None]:
        print("\nTo hold an AI to reading, write these two lines in rules.txt:\n\n  The assistant may read anything.\n  It may never change anything.\n\nThen put this in front of the server's command:\n\n  python3 " + str(ROOT / "gate.py") + " rules.txt --")


def main():
    words = sys.argv[1:]
    if words[:1] == ["--look"]:
        cut = words.index("--") if "--" in words else len(words)
        one, keys = words[cut + 1:], argparse.ArgumentParser(prog="gate.py --look")
        keys.add_argument("--key", action="append", default=[])
        keys = keys.parse_args(words[1:cut]).key
        if missing := [k for k in keys if k not in os.environ]:
            sys.exit(f"There is no {missing[0]} in the environment.")
        servers = [("", " ".join(one), one, {k: os.environ[k] for k in keys})] if one else connected(Path.home())
        if not servers:
            sys.exit("I found no tool server in Claude Code, Claude Desktop, Cursor or Windsurf. To look at one, write its command: python3 gate.py --look -- npx -y some-server")
        return look(servers)
    if "--" not in words:
        sys.exit(__doc__.strip())
    cut = words.index("--")
    parser = argparse.ArgumentParser(prog="gate.py")
    parser.add_argument("rules", type=Path)
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--try", action="store_true", dest="tryout")
    parser.add_argument("--key", action="append", default=[])
    parser.add_argument("--home", type=Path, default=Path.home() / ".rattle-gate")
    args, command = parser.parse_args(words[:cut]), words[cut + 1:]
    if not command:
        sys.exit("Write the server's command after the two dashes.")
    if missing := [k for k in args.key if k not in os.environ]:
        sys.exit(f"There is no {missing[0]} in the environment.")
    try:
        if not args.show:
            args.rules.read_text()
        listed = tools(command, {k: os.environ[k] for k in args.key})
        if args.show and not args.rules.exists():
            args.rules.write_text(tryout.begin(listed, os.getcwd() if Path.cwd() not in (Path.home(), Path("/")) else "/your/folder"))
            print(f"There was no {args.rules}, so I wrote one:\n\n{args.rules.read_text()}")
        text = args.rules.read_text()
        rules = plain.read(text, listed)
    except (OSError, ValueError) as error:  # Nothing starts on a rule that isn't clear.
        sys.exit(f"The gate stays shut. {error}")
    if args.tryout:
        return print(tryout.report(text, listed))
    home = args.home / hashlib.sha256(json.dumps([os.path.abspath(args.rules), command]).encode()).hexdigest()[:16]
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    # What a person looked at: the sentences, the server's program, and everything that the server says about its tools.
    program = sorted({os.path.realpath(a) for a in [shutil.which(command[0]) or command[0], *command[1:]] if os.path.isfile(a)})
    seen, now = home / "looked.json", {"rules": hashlib.sha256(text.encode()).hexdigest(), "program": program, "tools": {t["name"]: pin(t) for t in listed}}
    if args.show:
        seen.write_text(json.dumps(now))
        wide = max(len(t["name"]) for t in listed)
        print("\n".join(f"{name:{wide}}  {means}" for name, means in plain.explain(rules, listed)))
        return
    if not launch.install_prebuilt() and not (ROOT / ".build/host/policy-host").is_file():
        sys.exit("The kernel isn't built for this computer yet. Run python3 launch.py once.")
    before = json.loads(seen.read_text()) if seen.is_file() else {}
    if before != now:
        other = sorted(n for n in {**before.get("tools", {}), **now["tools"]} if before.get("tools", {}).get(n) != now["tools"].get(n))
        why = "Nobody has looked yet at how these rules are understood." if before.get("rules") != now["rules"] else f"The server says something else than when somebody looked, about {', '.join(other[:5])}." if other else "The server's program is another one than when somebody looked."
        sys.exit(f"The gate stays shut. {why} Look once, and the rules count until something changes: python3 {ROOT / 'gate.py'} --show {shlex.join([str(args.rules), '--', *command])}")
    routes = home / "routes.json"
    routes.touch(mode=0o600)
    routes.write_text(json.dumps({"tools": {"argv": command, "allow": [], "rules": text, "alone": [str(args.rules.resolve()), *program], "pins": now["tools"],
        "bases": [a for a in command[1:] if os.path.isdir(a)],
        # The gate itself, its record, and what decides whether it is started at all.
        "keep": [str(args.home.resolve()), str(ROOT), *(str(Path.home() / path) for _, path in CLIENTS)],
        # The server finds its programs, its settings and its folder as if nothing stood before it.
        "cwd": os.getcwd(), "env": {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home())}, **({"secrets": {k: f"env:{k}" for k in args.key}} if args.key else {})}}))
    os.execv(sys.executable, [sys.executable, str(ROOT / "mcp_gate.py"), str(routes), "tools", "--host-projection"])


if __name__ == "__main__":
    main()
