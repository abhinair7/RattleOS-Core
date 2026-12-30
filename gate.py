#!/usr/bin/env python3
"""Stands between any AI and any MCP server, and holds the AI to rules that are written as sentences.

    python3 gate.py --look                                   what your AI could do today, with every tool it is connected to
    python3 gate.py --show rules.txt -- python3 examples/gate/shop.py demo-shop.log   how each sentence is understood. Without a file it writes one first
    python3 gate.py --try rules.txt -- python3 examples/gate/shop.py demo-shop.log    what would still get through, tried on your own tools
    python3 gate.py rules.txt -- python3 examples/gate/shop.py demo-shop.log      what a client starts in place of the server

A key that the server needs is passed on by name: --key GITHUB_TOKEN. What was asked, and what became of it, stays in ~/.rattle-gate.
"""

import argparse
import hashlib
import json
import os
import re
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


CODE = (".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".rb", ".php", ".pl", ".jar")
OWN = ("--directory", "--project", "--prefix", "--cwd", "-C")
LOADED = (".npm", ".cache/uv", ".local/share/uv", ".local/bin")  # From where npx and uvx start what they fetched before.


def new_enough(python):
    """Whether this Python can be told not to look in the working folder first, which it can from 3.11 on. It is asked by itself, so nothing in this folder is loaded."""
    try:
        said = subprocess.run([python, "-I", "-c", "import sys; print(sys.version_info >= (3, 11))"], capture_output=True, text=True, timeout=10, cwd="/")
        return said.stdout.strip() == "True"
    except (OSError, subprocess.SubprocessError):
        return False


def written(folder):
    """The Python files of a program that is a folder, without what others wrote for it."""
    found = []
    for at, folders, files in os.walk(folder):
        folders[:] = sorted(f for f in folders if not f.startswith(".") and f not in ("node_modules", "__pycache__"))
        found += [f"{at}/{f}" for f in sorted(files) if f.endswith(".py")]
        if len(found) > 5000:
            raise ValueError(f"The server's program in {folder} has too many files to compare. Give it a folder of its own.")
    return found


def made_of(command):
    """What a server's program is, as far as its command says: its files with their content, every place from which it may load more, and
    the folders that it was given to work in."""
    home, here = str(Path.home()), os.getcwd()
    named = [os.path.expanduser(re.sub(r"^--?[\w-]+=", "", a)) for a in command[1:]]
    # The folder of a program, as in uv --directory /servers/shop run shop.
    owns = [os.path.realpath(v) for flag, v in zip(command, named) if flag in OWN] + [os.path.realpath(v) for a, v in zip(command[1:], named) if a.split("=")[0] in OWN and "=" in a]
    owns = [o for o in owns if os.path.isdir(o)]
    first = os.path.abspath(shutil.which(command[0]) or command[0])
    files, places = [os.path.realpath(os.path.join(at, a)) for at in (here, *owns) for a in named if os.path.isfile(os.path.join(at, a))], {first, os.path.realpath(first), *owns}
    code = [f for f in files if f.endswith(CODE) or os.access(f, os.X_OK)] + [f for o in owns for f in written(o)]
    if "/" in command[0] and os.path.isfile(first):
        with open(first, "rb") as file:
            code += [os.path.realpath(first)] if first.endswith(CODE) or file.read(2) == b"#!" else []
    for start in {here, *map(os.path.dirname, code)}:
        for up in (start, *plain.above(start)):
            places |= {f"{up.rstrip('/')}/node_modules", *([f"{up.rstrip('/')}/package.json"] if start != here else [])}
    root = os.path.dirname(os.path.dirname(first))
    places |= {*files, *map(os.path.dirname, code), *(f"{home}/{p}" for p in LOADED), *([root] if os.path.isfile(f"{root}/pyvenv.cfg") else [])}
    env, made = {}, {}
    at = next((n for n, a in enumerate(command) if a in ("-m", "-c")), 0)
    if any(os.path.basename(a).startswith(("python", "pypy")) for a in command[:at]):
        # Python would look in this folder first, where a model may have written a file of that name. So where it was found counts too.
        module = command[at + 1].split(".")[0] if command[at] == "-m" and len(command) > at + 1 else None
        local = [p for p in (f"{here}/{module}", f"{here}/{module}.py") if module and os.path.exists(p)]
        made["found"] = "here" if local else "installed"
        places |= {f"{here}/{module}", f"{here}/{module}.py"} if module else set()
        if local:
            code += [f for p in local for f in (written(p) if os.path.isdir(p) else [p])]
        else:
            env["PYTHONSAFEPATH"] = "1"
        if local or not (os.path.basename(command[0]).startswith("python") and new_enough(first)):
            places.add(here)
    return {**made, **{f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in sorted(set(code))}}, sorted(places), list(dict.fromkeys([*owns, *(a for a in named if os.path.isdir(a))])), env


def tools(command, given, wait=WAIT):
    """What the server can do, in its own words."""
    if command and Path(command[0]).name == "npx" and any(x in ("some-server", "some-mcp-server") for x in command):
        raise ValueError("This was a documentation placeholder. No package was started. Use the bundled shop in examples/gate instead.")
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
            sys.exit("I found no tool server in Claude Code, Claude Desktop, Cursor or Windsurf. To look at one, write its command: python3 gate.py --look -- python3 examples/gate/shop.py demo-shop.log")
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
    home = args.home / hashlib.sha256(json.dumps([os.path.abspath(args.rules), command]).encode()).hexdigest()[:16]
    seen, again = home / "looked.json", f"Look once, and the rules count until something changes: python3 {ROOT / 'gate.py'} --show {shlex.join([str(args.rules), '--', *command])}"
    try:
        if not args.show:
            args.rules.read_text()
        before = json.loads(seen.read_text()) if seen.is_file() else {}
        program, places, bases, env = made_of(command)
        if before and before["program"] != program and not args.show:  # Before it is started even once.
            raise ValueError(f"The server's program is another one than when somebody looked. {again}")
        listed = tools(command, {**{k: os.environ[k] for k in args.key}, **env})
        if args.show and not args.rules.exists():
            args.rules.write_text(tryout.begin(listed, os.getcwd() if Path.cwd() not in (Path.home(), Path("/")) else "/your/folder"))
            print(f"There was no {args.rules}, so I wrote one:\n\n{args.rules.read_text()}")
        text = args.rules.read_text()
        rules = plain.read(text, listed)
    except (OSError, ValueError) as error:  # Nothing starts on a rule that isn't clear.
        sys.exit(f"The gate stays shut. {error}")
    if args.tryout:
        return print(tryout.report(text, listed))
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    # What a person looked at: the sentences, the server's program, and everything that the server says about its tools.
    now = {"rules": hashlib.sha256(text.encode()).hexdigest(), "program": program, "tools": {t["name"]: pin(t) for t in listed}}
    if args.show:
        seen.write_text(json.dumps(now))
        wide = max(len(t["name"]) for t in listed)
        print("\n".join(f"{name:{wide}}  {means}" for name, means in plain.explain(rules, listed)))
        reads = {t["name"] for t in listed if plain.kind(t)[0] == "read"}
        for folder in dict.fromkeys(o for r in rules if r.inside and not reads & set(r.tools) for o in r.only):
            if shut := next((p for p in places if os.path.isdir(p) and (os.path.realpath(folder) + "/").startswith(p + "/")), None):
                print(f"\nThe server's own program lies in {shut}, so nothing is written there. Give it a folder of its own.")
        return
    if not launch.install_prebuilt() and not (ROOT / ".build/host/policy-host").is_file():
        sys.exit("The kernel isn't built for this computer yet. Run python3 launch.py once.")
    if before != now:
        other = sorted(n for n in {**before.get("tools", {}), **now["tools"]} if before.get("tools", {}).get(n) != now["tools"].get(n))
        why = "Nobody has looked yet at how these rules are understood." if before.get("rules") != now["rules"] else f"The server says something else than when somebody looked, about {', '.join(other[:5])}."
        sys.exit(f"The gate stays shut. {why} {again}")
    routes = home / "routes.json"
    routes.touch(mode=0o600)
    routes.write_text(json.dumps({"tools": {"argv": command, "allow": [], "rules": text, "alone": [str(args.rules.resolve()), *places], "pins": now["tools"],
        "bases": bases,
        # The gate itself, its record, and what decides whether it is started at all.
        "keep": [str(args.home.resolve()), str(ROOT), *(str(Path.home() / path) for _, path in CLIENTS)],
        # The server finds its programs, its settings and its folder as if nothing stood before it.
        "cwd": os.getcwd(), "env": {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home()), **env}, **({"secrets": {k: f"env:{k}" for k in args.key}} if args.key else {})}}))
    os.execv(sys.executable, [sys.executable, str(ROOT / "mcp_gate.py"), str(routes), "tools", "--host-projection"])


if __name__ == "__main__":
    main()
