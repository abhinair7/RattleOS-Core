#!/usr/bin/env python3
"""Stands between any AI and any MCP server, and holds the AI to rules that are written as sentences.

    python3 gate.py --look                                   what your AI could do today, with every tool it is connected to
    python3 gate.py --show rules.txt -- python3 examples/gate/shop.py   how each sentence is understood. Without a file it writes one first
    python3 gate.py --try rules.txt -- python3 examples/gate/shop.py    what would still get through, tried on your own tools
    python3 gate.py rules.txt -- python3 examples/gate/shop.py      what a client starts in place of the server

A key that the server needs is passed on by name: --key GITHUB_TOKEN. What was asked, and what became of it, stays in ~/.rattle-gate.
"""

import argparse
from collections import namedtuple
import glob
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
from urllib.parse import unquote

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


DATA = (".db", ".sqlite", ".sqlite3", ".log", ".csv", ".tsv", ".jsonl", ".parquet")  # Changes while a server works. Every other file counts as its program.
OWN = ("--directory", "--project", "--prefix", "--cwd", "-C")
SHELLS = set("sh bash zsh dash ash ksh mksh fish csh tcsh busybox pwsh powershell".split())
RUNS = SHELLS | set("python pypy node nodejs deno bun ruby php perl java tsx ts-node".split())  # The word after these is the program, a file or a folder.
GETS = set("npx bunx pnpx uvx pipx uv npm pnpm yarn poetry pdm hatch pipenv rye".split())  # And after these a package.
SAYS = set("run x exec dlx tool start".split())
VALUE = set("""-m -p -r -W -X -C -cp -e --python --package --registry --index --index-url --default-index --extra-index-url --with --with-editable
    --with-requirements --from --directory --project --prefix --cwd --require --import --loader --experimental-loader --env-file --conditions --title
    --eval --print --import-map --config --config-file --tsconfig --cache --cache-dir --extra --group --pip-args --spec""".split())
# A flag that is followed by code. What this code starts or loads can't be seen in the command.
LINE = {**dict.fromkeys(("python", "pypy"), r"-[bBdEhiIOPqsSuvx]*c.*"), **dict.fromkeys(("node", "nodejs", "tsx", "ts-node", "bun"), r"-(?:[ep]+|-eval|-print)(?:=.*)?"), "ruby": r"-[a-z]*e.*", "perl": r"-[a-z0-9]*e.*",
        "php": r"-r.*|--run.*", "deno": r"eval", **dict.fromkeys(("npx", "npm", "pnpm", "pnpx"), r"-c.*|--cal?l?(?:=.*)?|--shell-mode")}
BARE = re.compile(r"-(?:[ABEIOPSbdiqsuvxy]+|[WX].+|jar|-(?:yes|quiet|silent|offline|isolated|refresh|upgrade|locked|frozen|verbose|(?:no|enable|allow|experimental|trace|inspect|preserve|unstable)(?:-.*)?))")
# What these programs look for in the folder they start in, and in every folder above it.
SOUGHT = tuple("""node_modules package.json .npmrc .yarnrc .yarnrc.yml .pnp.cjs .pnpmfile.cjs pnpm-workspace.yaml bunfig.toml deno.json deno.jsonc tsconfig.json
    pyproject.toml uv.toml poetry.toml Pipfile .venv venv .python-version .env""".split())
# And in a person's own folder: their settings, and what was fetched before.
LOADED = tuple(""".npm .npmrc .yarnrc .yarnrc.yml .yarn .bunfig.toml .bun .deno .config/uv .config/pip .pip .config/pypoetry .config/pnpm .config/npm .config/yarn .cache/uv .cache/deno
    .cache/pnpm .local/share/uv .local/share/pnpm .local/share/pipx .local/pipx .local/lib .local/bin Library/Python Library/pnpm Library/Caches/deno Library/Caches/pnpm""".split())
Made = namedtuple("Made", "program places bases command cwd")


def called(word):
    return re.sub(r"[\d.]+$", "", os.path.basename(word).lower())


def ends(command):
    """How many words of a command say which program is started. What follows is what the program works on. Then the Python module, if it is
    one. With no number it isn't clear, and then every folder in it counts as the program. A command that hides its program is refused."""
    hidden = ValueError("I can't tell which program this command starts, since that is inside a line for a shell or another program. Write the server's own command.")
    for n, word in enumerate(command):
        name, after = called(word), command[n + 1:]
        if name in SHELLS and any(re.fullmatch(r"-[a-z]*c.*|--(?:init-)?command.*|--(?:rcfile|init-file).*", w, re.S | re.I) for w in after) or name == "env" and any(re.fullmatch(r"-[a-zA-Z0]*S.*|--s.*", w, re.S) for w in after):
            raise hidden
    at = 0
    while at < len(command):
        name, at = called(command[at]), at + 1
        if name in ("env", "nohup", "time") and at < len(command) and not command[at].startswith("-"):
            while name == "env" and at < len(command) and "=" in command[at]:
                at += 1
            continue
        if name not in RUNS | GETS:  # It may only start another one, as timeout does. That one is read the same way.
            later = [n for n in range(at, len(command)) if called(command[n]) in RUNS | GETS and not os.path.isdir(command[n])]
            for n in later:
                ends(command[n:])
            return None if later or name in ("env", "nohup", "nice", "time") else at, None
        code = re.compile(LINE.get(name, "(?!)"), re.S | re.I if name == "perl" else re.S)
        while at < len(command):
            word = command[at]
            flag = word.split("=")[0]
            if code.fullmatch(word):
                raise hidden
            if name in ("python", "pypy") and (module := re.fullmatch(r"-[bBdEhiIOPqsSuvx]*m(.*)", word)):
                return at + (1 if module[1] else 2), module[1] or (command[at + 1] if at + 1 < len(command) else "")
            if word == "--" or name in GETS | {"deno", "bun"} and word in SAYS:
                at += 1
            elif not word.startswith("-"):
                if name in GETS and re.search(r"\s", word) and not os.path.exists(word):
                    raise hidden
                break
            elif flag in VALUE:
                at += 1 if "=" in word else 2
            elif "=" in word or BARE.fullmatch(flag):
                at += 1
            elif any(map(code.fullmatch, command[at:])):
                raise hidden
            elif any(os.path.exists(os.path.expanduser(w.split("=", 1)[-1])) for w in command[at:]):
                return None, None
            else:
                raise ValueError(f"I can't tell which program this command starts, since I don't know its flag {flag}. Write the server's own command.")
        if at < len(command) and name in GETS and called(command[at]) in RUNS:
            continue
        return min(at + 1, len(command)), None
    return len(command), None


def linked(folder):
    """What a folder of installed packages loads from elsewhere: links in it, projects that were installed in place, and folders that its .pth files name."""
    sites = [s for x in ("lib/python*/site-packages", "lib/python/site-packages") for s in glob.glob(f"{glob.escape(folder)}/{x}")]
    found = [p for at in (folder, *sites) for x in ("*", "@*/*") for p in glob.glob(f"{glob.escape(at)}/{x}") if os.path.islink(p)]
    for site in map(glob.escape, sites):
        for note in glob.glob(f"{site}/*.dist-info/direct_url.json"):
            said = json.loads(Path(note).read_text())
            if said.get("url", "").startswith("file://") and (said.get("dir_info") or {}).get("editable"):
                found.append(unquote(said["url"][7:]))
        for note in (*glob.glob(f"{site}/*.pth"), *glob.glob(f"{site}/*.egg-link")):
            lines = Path(note).read_text(errors="replace").splitlines()
            found += [os.path.join(os.path.dirname(note), line.strip()) for line in lines if line.strip() and not line.startswith(("#", "import ", "import\t"))]  # Also one that isn't there yet.
    return list(dict.fromkeys(map(os.path.realpath, found)))


def pythons(command, files):
    """The folder of each Python that a command starts, by its name or in the first line of a script, as it is written and as it really is."""
    found = [shutil.which(w) or w for w in command if called(w) in ("python", "pypy")]
    for file in files:
        with open(file, "rb") as f:
            line = f.readline(500).decode(errors="replace")
        words = shlex.split(line[2:].strip()) if line.startswith("#!") else []
        found += [shutil.which(w) or w for w in words if called(w) in ("python", "pypy")]
    return {os.path.dirname(os.path.dirname(p)) for f in found for p in (os.path.abspath(f), os.path.realpath(f))}


def written(folder, most=5000):
    """The files of a program that is a folder, without what others wrote for it and without its data. Then every folder that they lie in, since
    a link in a program can lead anywhere."""
    found, roots, todo, seen = [], [], [os.path.realpath(folder)], set()
    while todo:
        top = todo.pop()
        if top in seen:
            continue
        roots.append(top)
        for at, folders, files in os.walk(top):
            if at in seen:
                folders[:] = []
                continue
            seen.add(at)
            skip = [f for f in folders if f in (".git", ".venv", "venv", "node_modules", "__pycache__")]
            folders[:] = sorted(f for f in folders if f not in skip)
            links = [os.path.realpath(f"{at}/{f}") for f in (*folders, *files) if os.path.islink(f"{at}/{f}") and not f.endswith(DATA)]
            roots += [os.path.realpath(f"{at}/{f}") for f in skip if os.path.islink(f"{at}/{f}")]
            roots += [os.path.dirname(p) for p in links if os.path.isfile(p)]
            for f in skip:
                links += linked(os.path.realpath(f"{at}/{f}"))
            todo += [p for p in links if p not in seen and not p.startswith(f"{top}/")]
            found += [os.path.realpath(f"{at}/{f}") for f in sorted(files) if not f.endswith(DATA) and f != ".DS_Store" and os.path.isfile(f"{at}/{f}")]
            if len(found) > most:
                raise ValueError(f"The server's program in {folder} has too many files to compare. Give it a folder of its own.")
    return found, roots


def placed(command):
    """The command with each file and folder in it as a whole path, so that it means the same wherever it is started. Then these paths, each
    with its place in the command, and what `ends` says."""
    here, (end, module) = os.getcwd(), ends(command)
    until = len(command) if end is None else end
    gets, words, named = any(called(w) in GETS for w in command[:until]), list(command), []
    for n, word in enumerate(command):
        flag, said = re.fullmatch(r"(--?[\w-]+=)?(.*)", word, re.S).groups()
        path = os.path.expanduser(said)
        # A package may have the name of a folder that is here. Only what is written as a path is one.
        if not said or n == 0 and "/" not in word or module and n == until - 1 or gets and 0 < n < until and not re.match(r"[./~]|[^@].*/", said) or not os.path.exists(os.path.join(here, path)):
            continue
        path = os.path.normpath(os.path.join(here, path))
        named.append((n, path))
        if not os.path.isabs(os.path.expanduser(said)):
            words[n] = (flag or "") + path
    return words, named, end, module


def made_of(command, run):
    """What a server's program is, as far as its command says: its files with their content, every place from which it may load more, and the
    folders that it was given to work in. It starts in `run`, an empty folder that no model can write to, so nothing that a model left where it
    works can become part of the program."""
    home, here, (words, named, end, module) = str(Path.home()), os.getcwd(), placed(command)
    first = os.path.abspath(shutil.which(command[0]) or command[0])
    folders = [(n, os.path.realpath(p)) for n, p in named if os.path.isdir(p)]
    owns = [p for n, p in folders if end is None or n < end or command[n - 1] in OWN or command[n].split("=")[0] in OWN]
    local = module and any(os.path.exists(f"{here}/{module.split('.')[0]}{x}") for x in ("", ".py"))
    if local:  # Python finds a module of this folder only from this folder, so then all of it is the program.
        owns.append(os.path.realpath(here))
    files = [os.path.realpath(p) for n, p in named if n and os.path.isfile(p)] + [os.path.realpath(f"{o}/{w}") for o in owns for w in command[1:] if os.path.isfile(f"{o}/{w}")]
    code = [f for f in files if not f.endswith(DATA)]
    if "/" in command[0] and os.path.isfile(first) and called(command[0]) not in RUNS | GETS:
        code.append(os.path.realpath(first))
    scripts = [first] if os.path.isfile(first) and called(command[0]) not in RUNS | GETS else []
    shared = pythons(command, [*files, *scripts])
    venv = [p for p in {os.path.dirname(os.path.dirname(first)), *shared} if os.path.isfile(f"{p}/pyvenv.cfg")]
    beside = set(map(os.path.dirname, code))  # A program that is a file may load what lies beside it, and what that links to.
    beside |= {os.path.dirname(os.path.realpath(s)) for s in scripts}
    whole = {*owns, *(p for v in venv for p in linked(v))}  # Of these every file is compared.
    reach, todo, done = [], [*beside, *whole], set()
    while todo:  # From each of these to the packages in the folders above it, and on to what those lead to.
        if (at := todo.pop()) in done:
            continue
        done.add(at)
        inside, roots = written(at, 5000 if at in whole else 50000)
        code, reach = code + (inside if at in whole else []), reach + roots
        folder = at if os.path.isdir(at) else os.path.dirname(at)
        led = {p for up in (folder, *plain.above(folder)) for x in ("node_modules", ".venv", "venv") if os.path.isdir(f"{up.rstrip('/')}/{x}") for p in linked(os.path.realpath(f"{up.rstrip('/')}/{x}"))}
        todo, whole, done = todo + sorted(led), whole | led, done - (led - whole)
    # What other projects put into the Python of this computer is only kept as it is, since most of it has nothing to do with this server.
    shared |= {f"{home}/.local", *glob.glob(f"{glob.escape(home)}/Library/Python/*")} if shared else set()
    reach += [p for s in shared for p in linked(s)]
    places = {first, os.path.realpath(first), *owns, *files, *venv, *reach, *map(os.path.dirname, code), *(f"{home}/{p}" for p in LOADED)}
    places |= {f"{up.rstrip('/')}/{x}" for up in (str(run), *plain.above(str(run))) for x in SOUGHT}
    settings = {f"{up.rstrip('/')}/{x}" for at in {*owns, *beside, *reach} for up in (at, *plain.above(at)) for x in SOUGHT}
    real = [os.path.realpath(s) for s in settings if os.path.isfile(s)]
    places |= {*settings, *real}
    code += real
    return Made({f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in sorted(set(code))}, sorted(places), list(dict.fromkeys([*owns, *(p for _, p in folders)])), words, here if local else str(run))


def tools(command, given, wait=WAIT, cwd=None):
    """What the server can do, in its own words."""
    if command and Path(command[0]).name == "npx" and any(x in ("some-server", "some-mcp-server") for x in command):
        raise ValueError("This was a documentation placeholder. No package was started. Use the bundled shop in examples/gate instead.")
    asks = [{"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "RattleOS", "version": "1"}}}, {"method": "notifications/initialized"}]
    found, cursor = [], None
    env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home()), **given}
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env, cwd=cwd) as server:
        late = threading.Timer(wait, server.kill)
        late.start()
        try:
            def say(packet):
                server.stdin.write(json.dumps({"jsonrpc": "2.0", **packet}) + "\n")
                server.stdin.flush()
                while "id" in packet:
                    line = server.stdout.readline()
                    if not line:
                        lost = called(command[0]) in GETS - {"npx", "bunx", "pnpx", "uvx", "pipx"} and not {w.split("=")[0] for w in command} & set(OWN)
                        raise OSError("The server gave no answer." + (" It starts in an empty folder, so its command has to name its project, as in uv --directory /servers/shop run shop." if lost and cwd else ""))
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
            sys.exit("I found no tool server in Claude Code, Claude Desktop, Cursor or Windsurf. To look at one, write its command: python3 gate.py --look -- python3 examples/gate/shop.py")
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
        home = args.home / hashlib.sha256(json.dumps([os.path.abspath(args.rules), placed(command)[0]]).encode()).hexdigest()[:16]
    except ValueError as error:
        sys.exit(f"The gate stays shut. {error}")
    seen, again = home / "looked.json", f"Look once, and the rules count until something changes: python3 {ROOT / 'gate.py'} --show {shlex.join([str(args.rules), '--', *command])}"
    try:
        if not args.show:
            args.rules.read_text()
        before = json.loads(seen.read_text()) if seen.is_file() else {}
        run = Path(os.path.realpath(home)) / "run"
        for folder in (args.home, home, run):  # One by one, because a folder that is made on the way to another isn't private by itself.
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        home.chmod(0o700)  # Also one that an earlier version left open. Everything that is kept lies in it.
        (run / "package.json").write_text("{}\n")  # Here npm stops looking further up.
        program, places, bases, command, cwd = made_of(command, run)
        if before and before["program"] != program and not args.show:  # Before it is started even once.
            other = sorted(f for f in {**before["program"], **program} if before["program"].get(f) != program.get(f))
            raise ValueError(f"The server's program is another one than when somebody looked, at {', '.join(other[:3])}. {again}")
        listed = tools(command, {k: os.environ[k] for k in args.key}, cwd=cwd)
        if args.show and not args.rules.exists():
            args.rules.write_text(tryout.begin(listed, os.getcwd() if Path.cwd() not in (Path.home(), Path("/")) else "/your/folder"))
            print(f"There was no {args.rules}, so I wrote one:\n\n{args.rules.read_text()}")
        text = args.rules.read_text()
        rules = plain.read(text, listed)
    except (OSError, ValueError) as error:  # Nothing starts on a rule that isn't clear.
        sys.exit(f"The gate stays shut. {error}")
    if args.tryout:
        return print(tryout.report(text, listed))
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
        # The server finds its programs and its settings as if nothing stood before it, but it starts in an empty folder.
        "cwd": cwd, "env": {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home())}, **({"secrets": {k: f"env:{k}" for k in args.key}} if args.key else {})}}))
    os.execv(sys.executable, [sys.executable, str(ROOT / "mcp_gate.py"), str(routes), "tools", "--host-projection"])


if __name__ == "__main__":
    main()
