"""Which desktop app may use which API or MCP server, and where its model runs.

Everything here is in connections.json, which people can also edit and copy to other computers. Keys aren't in it.
What the file says is only a request. The kernel decides again for every call, in the gate that stands in front of each server.
"""

import copy
import difflib
import json
import os
from pathlib import Path
import posixpath
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

from infra import vault
from infra.cell import ours
from infra.install import TOOLS, missing
from infra.stdio_gate import LIMIT, VERSION, pin
from infra import fence
from infra.web import Call, Failed, place
from . import gateway
from .policy import PROJECT
from .workbench import replace

# Numbers that the kernel compares. Never give one to another app, because the journal keeps them.
APPS = {"assistant": 1, "production": 2, "customers": 3, "orders": 4, "stock": 5, "invoices": 6, "agents": 8, "supply": 9}  # 7 was an app that is gone. A number is never used again.
PROBE = 4096  # Settings, which look at what a server offers. Its route allows no call.
KINDS = ("ready", "program", "remote", "api")
MODES = ("allow", "ask", "off")
PLACES = ("here", "cloud", "server", "mix")
RULE = {"place": None, "model": None, "fallback": None, "private": False, "consent": False}
DAYS = (30, 90, 180, 365)  # How long a key may stay in use. The gate and the kernel hold to it.
# The packages that RattleOS was tested with, each in one version and with a hash for every file.
KNOWN = {**dict.fromkeys(("@modelcontextprotocol/server-filesystem", "@modelcontextprotocol/server-memory", "@modelcontextprotocol/server-sequential-thinking"), "npm"),
         **dict.fromkeys(("mcp-server-git", "mcp-server-fetch", "mcp-grafana", "asyncua", "mcp"), "PyPI")}
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
VERSIONS = 40  # Earlier settings that are kept, so that any change to them can be taken back.
KEEP = 600  # Seconds in which a removal can be undone. Then its key goes too.
# Servers with an address of their own, checked on 2026-12-22. `key` says what a person needs for it.
READY = [
    {"id": "filesystem", "kind": "ready", "name": "Files", "about": "Read a folder on this computer, and change it if you allow that", "needs": "npx", "folder": "Folder"},
    {"id": "git", "kind": "ready", "name": "Git", "about": "The history and changes of a repository on this computer", "needs": "uvx", "folder": "Repository"},
    {"id": "memory", "kind": "ready", "name": "Notes", "about": "Remember facts between conversations, in a file on this computer", "needs": "npx"},
    {"id": "fetch", "kind": "ready", "name": "Web pages", "about": "Read a page on the web as text", "needs": "uvx"},
    {"id": "opcua", "kind": "ready", "name": "Factory machines", "about": "Read live values from controllers that speak OPC UA. It can't change anything", "needs": "uv", "address": "Controller address", "example": "opc.tcp://192.168.1.20:4840"},
    {"id": "grafana", "kind": "ready", "name": "Grafana", "about": "Read dashboards, metrics, logs and alerts. It can't change anything", "needs": "uv", "address": "Grafana address", "example": "https://grafana.example.com", "key": "A service account token with the Viewer role"},
    {"id": "github", "kind": "remote", "name": "GitHub", "about": "Code, issues and pull requests", "target": "https://api.githubcopilot.com/mcp/", "key": "A GitHub access token"},
    {"id": "hugging-face", "kind": "remote", "name": "Hugging Face", "about": "Find models, datasets and papers", "target": "https://huggingface.co/mcp"},
    {"id": "microsoft-learn", "kind": "remote", "name": "Microsoft Learn", "about": "Microsoft's documentation", "target": "https://learn.microsoft.com/api/mcp"},
]


# Makers of models that a person may have an account with. Nothing here needs one. The addresses were looked up on 2026-12-24.
MAKERS = {
    "openai": {"name": "OpenAI", "about": "The models behind ChatGPT", "url": "https://api.openai.com", "keys": "https://platform.openai.com/api-keys"},
    "xai": {"name": "xAI", "about": "Grok", "url": "https://api.x.ai", "keys": "https://console.x.ai"},
    "google": {"name": "Google", "about": "Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai", "keys": "https://aistudio.google.com/apikey"},
    "mistral": {"name": "Mistral", "about": "Mistral and its smaller models", "url": "https://api.mistral.ai", "keys": "https://console.mistral.ai/api-keys"},
}
# A maker lists everything it has. These are for sound, pictures, search or older programs, and can't hold a conversation.
MUTE = re.compile(r"embed|moderation|whisper|transcri|tts|audio|realtime|speech|voxtral|image|imagine|dall-e|sora|veo|video|ocr|davinci|babbage|turbo-instruct|aqa|live|research", re.I)
DAY = re.compile(r"-\d{4}-\d\d-\d\d$")


# Programs that fetch a package and run it. For those that do more, the words that make them do it.
RUNNERS = {"npx": None, "bunx": None, "pnpx": None, "uvx": None, "npm": {"exec", "x", "create", "init", "install", "i", "add"}, "pnpm": {"dlx", "exec", "create", "add", "install", "i"}, "yarn": {"dlx", "create", "add"},
           "bun": {"x", "create", "add", "install"}, "pipx": {"run", "install"}, "pip": {"install"}, "uv": {"tool", "run", "add", "pip"}, "deno": {"run"}}
# What each of them does without fetching anything, said right after its name. Any other word needs a person who looks.
HERE = {"npm": {"run", "run-script", "start", "stop", "restart", "test", "list", "ls", "version", "help", "why"}, "pnpm": {"run", "start", "stop", "restart", "test", "list", "ls", "why"}, "yarn": {"run", "start", "stop", "restart", "test", "list", "why"},
        "pip": {"list", "show", "check", "freeze", "uninstall"}, "uv pip": {"list", "show", "check", "freeze", "tree", "uninstall"}, "uv tool": {"list", "dir", "uninstall"}, "pipx": {"list", "uninstall"}, "bun": {"run"}}
INSTEAD, BESIDE = ("--package", "--from", "--spec"), ("--with",)  # The next word is a package: in place of the one that is run, or as well.
LISTS = ("--requirement", "--requirements", "--with-requirements", "--pip-args", "-r")  # A file or text that names packages, which isn't read here.
TAKING = ("--python", "--index", "--index-url", "--extra-index-url", "--default-index", "--find-links", "--registry", "--userconfig", "--config-file", "--cache", "--cache-dir", "--directory", "--prefix", "--project")  # The next word is a setting.
# The same for one program, before the word that says what it does. After an option that isn't known here, nobody can say which word that is.
BEFORE = {**dict.fromkeys(("npm", "pnpm"), ("--registry", "--userconfig", "--cache", "--prefix")), "uv": tuple(t for t in TAKING if t not in ("--registry", "--userconfig", "--cache", "--prefix")), "pip": ("--index-url", "--extra-index-url", "--find-links", "--cache-dir", "--python")}
PLAIN = {"--yes", "-y", "--quiet", "-q", "--silent", "-s", "--offline"}
# Options of `uv run` without a word after them, and those with one that says nothing about a package.
ALWAYS, WITH = {"--", "-q", "--quiet", "-v", "--verbose", "-s", "--script", "-m", "--module", "--no-project", "--isolated", "--offline", "--refresh", "--active", "--no-sync", "--locked", "--frozen", "--no-dev", "--all-extras"}, ("--extra", "--group", "--env-file")
# The options that leave a package what its name says. With any other, it may come from somewhere else, so the name alone vouches for nothing.
HARMLESS = {"-y", "--yes", "-q", "--quiet", "--silent", "--offline", "--isolated", "--refresh", "--python", "-p", "-w", "--", "-c", *INSTEAD, *BESIDE}
ALONE = re.compile(r"-[itdP]+|--(rm|init|interactive|tty|detach|read-only|privileged|publish-all|no-healthcheck|oom-kill-disable|sig-proxy)")  # Options of docker without a word after them.
PAIRED = re.compile(r"-[evpuwlmhac]|--(env|env-file|volume|mount|name|network|net|publish|entrypoint|user|workdir|platform|pull|label|memory|cpus|add-host|hostname|gpus|restart|cap-drop|cap-add|security-opt|tmpfs|pids-limit|shm-size|device|dns|ulimit|log-driver|log-opt|ip|cidfile|ipc|pid|userns|stop-timeout)")  # And those with one.
NODE = {"npx", "bunx", "pnpx", "npm", "pnpm", "yarn", "bun", "deno"}
SETTING = re.compile(r"(?i)(npm_|uv_|pip_|bun_|yarn_|pnpm_|deno_|node_|corepack_|xdg_config|home=)")  # A variable that can say where packages come from.
# The only variables that may stand before a command without a person who looks. Any other could bring code or options along.
QUIET = {"PORT", "HOST", "DEBUG", "LOG_LEVEL", "NODE_ENV", "TZ", "LANG", "LC_ALL", "CI", "NO_COLOR", "FORCE_COLOR", "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE", "PYTHONUTF8"}
# What a variable that holds a key can't be called, since loaders, shells and languages obey these.
OBEYED = re.compile(r"(?i)LD_|DYLD_|PYTHON|PERL|RUBY|LUA|PHP|NODE_|BASH|ZDOTDIR|ENV$|PS\d$|PROMPT|SHELL|JAVA|JDK|_JAVA|DOTNET|GIT_|GCONV|CLASSPATH|EDITOR$|VISUAL$|PAGER$|IFS$")
# What a shell may be told here: plain commands, one after another. Any other sign can redirect, assign, define or start something out of sight.
SHELLS, PLAINLY, TOLD = {"sh", "bash", "zsh", "dash", "ksh"}, {"cd", "echo", "pwd", "true"}, re.compile(r"(?:[\w\s./:@%+,=;&'\"-]|\|\|)*")
# Options that stand before the script and only tune how it runs. With any other, what runs isn't known here.
TUNES = {"node": re.compile(r"--(?:max-old-space-size|max-semi-space-size|stack-size)=\d+|--(?:no-warnings|no-deprecation|trace-warnings|trace-deprecation|enable-source-maps|experimental-strip-types|expose-gc|use-system-ca)|--env-file(?:-if-exists)?=.+"),
         "perl": re.compile(r"-[wWtT]+"), "ruby": re.compile(r"-w"), "php": None, "lua": re.compile(r"-W")}
SIMPLE, TAKES, MODULE = re.compile(r"-[bBdEiIOPqsSuvx]+"), re.compile(r"-[bBdEiIOPqsSuvx]*[XW](.*)"), re.compile(r"-[bBdEiIOPqsSuvx]*m(.*)")  # Python's own options: alone, with a value, and the module to run.
UNCLEAR = (None, None, None)  # It starts something that can't be followed here.


def PROGRAM(word):
    """What a program is called, without its folder, its ending and its version."""
    name = Path(word).name.lower().removesuffix(".cmd").removesuffix(".exe")
    return "pip" if re.fullmatch(r"pip[\d.]+", name) else {"yarnpkg": "yarn"}.get(name, name)


def handed(script):
    """Whether what stands where a script should isn't a file of its own: an address, another command, or what comes in from outside."""
    return bool(re.match(r"\w+:(?!\\)|\|", script) or re.match(r"(?:/{1,2}|(?:\.\./)+)(?:dev|proc)/", posixpath.normpath(script)))


def named_in(words):
    """Whether a program that fetches packages is named anywhere in a command, also inside a text that a shell would run."""
    return any(PROGRAM(part) in {*RUNNERS, "docker", "podman"} for word in words for part in re.split(r"[\s;&|()<>`$'\"{}=,\[\]]+", word) if part)


def inner(words):
    """The command without what only prepares it, and whether that may change where packages come from. None if it can't be followed."""
    words, moved = list(words), False
    while words:
        first = PROGRAM(words[0])
        if re.match(r"[A-Za-z_]\w*=", words[0]):
            name = words[0].partition("=")[0]
            if named_in(words[:1]) or OBEYED.match(name) and name not in QUIET or name not in QUIET and not SETTING.match(words[0]):
                return None, moved
            moved |= bool(SETTING.match(words.pop(0))) and name not in QUIET
        elif first in ("command", "nohup", "exec"):
            words.pop(0)
            if words and words[0].startswith("-"):
                return None, moved
        elif first == "env":
            words.pop(0)
            while words and words[0].startswith("-"):
                option = words.pop(0)
                if option in ("-S", "--split-string") and words:
                    words[:1] = shlex.split(words[0])
                elif option in ("-u", "--unset", "-C", "--chdir") and words:
                    words.pop(0)
                    moved |= option in ("-C", "--chdir")
                elif option not in ("-i", "-", "--ignore-environment", "--") and not option.startswith("--unset="):
                    return None, moved
        else:
            break
    return words, moved


def fetched(words):
    """Every package that a command would download and run, as (name, exact version or None, where it comes from or None).

    Empty only for the few programs that are known here, told to start something that is already on this computer. What that does later by
    itself can't be seen from its name. Anything else gives UNCLEAR, and a person has to look. So this names what it can follow, never
    what is dangerous: such a list is never complete.
    """
    try:
        words, moved = inner(words)
        found = [UNCLEAR] if not words or not re.fullmatch(r"[\w\s./:@\\+-]+", words[0]) else follow(words, PROGRAM(words[0]), moved)
    except ValueError:
        return [UNCLEAR]
    return found or ([UNCLEAR] if moved else [])


def follow(words, program, moved):
    """The same for one command whose first word is the program."""
    if words[0] in PLAINLY:
        return []
    if program in SHELLS:
        at, command, fine = 1, False, True
        while at < len(words) and words[at][:1] in "-+" and words[at] not in ("-", "--"):
            letters = "" if words[at].startswith("--") else words[at][1:]
            command |= "c" in letters
            named = letters.endswith("o")  # The next word is a setting.
            fine &= bool(words[at] in ("--norc", "--noprofile") or re.fullmatch(r"-[ceflux]*o?", words[at])) and (not named or words[at + 1:at + 2] in (["pipefail"], ["errexit"], ["nounset"]))
            at += 1 + (named or letters.endswith("O") or words[at] in ("--rcfile", "--init-file"))
        if at < len(words) and words[at] in ("-", "--"):
            at += 1
        if at >= len(words):  # It obeys whatever another program hands it.
            return [UNCLEAR]
        if not command:
            return [] if fine and not handed(words[at]) and not named_in(words) else [UNCLEAR]
        parts = [p for p in re.split(r"[;&|\n]+", words[at]) if p.strip()]
        found = [f for part in parts for f in fetched(shlex.split(part))]
        if not fine or not TOLD.fullmatch(words[at]):
            found.append(UNCLEAR)
        # A step before it, such as going to another folder, may count for all that follow.
        return [(n, v, None) for n, v, _ in found] if moved or len(parts) > 1 else found
    if re.fullmatch(r"(python|pypy)[\d.]*w?|py", program):
        at = 1
        while at < len(words) and words[at].startswith("-"):
            option = words[at]
            if option in ("--version", "--help", "-V", "-VV", "-h") and len(words) == 2:
                return []
            if SIMPLE.fullmatch(option) or program == "py" and re.fullmatch(r"-\d[\d.]*", option):
                at += 1
            elif option == "--check-hash-based-pycs":
                at += 2
            elif found := TAKES.fullmatch(option):
                at += 1 if found[1] else 2
            elif found := MODULE.fullmatch(option):
                words = [found[1], *words[at + 1:]] if found[1] else words[at + 1:]
                name = words[0].partition(".")[0] if words else ""  # A package can also be started by one of its parts, such as pip.__main__.
                program = PROGRAM(name)
                if not re.fullmatch(r"\w+(\.\w+)*", words[0] if words else ""):
                    return [UNCLEAR]
                if program not in RUNNERS:  # Python has many modules that fetch or run others, so a person looks.
                    return [UNCLEAR]
                break
            else:  # A program that is written out in the command itself, or an option that nobody here knows.
                return [UNCLEAR]
        if program not in RUNNERS:  # Without a script it obeys whatever it is handed.
            return [UNCLEAR] if at >= len(words) or handed(words[at]) or named_in(words) else []
    elif found := re.fullmatch(r"(node|perl|ruby|php|lua)(?:js)?[\d.]*", program):
        at, fine = 1, TUNES[found[1]]
        while at < len(words) and fine and fine.fullmatch(words[at]):
            at += 1
        if words[1:] in (["--version"], ["-v"], ["--help"]):
            return []
        if at >= len(words) or words[at].startswith("-") or words[at] == "inspect" or handed(words[at]):
            return [UNCLEAR]
        return [UNCLEAR] if named_in(words) else []
    if program in ("docker", "podman"):
        if words[1:2] != ["run"]:
            return [] if words[1:] in (["version"], ["--version"], ["info"], ["ps"], ["images"]) else [UNCLEAR]
        rest = words[2:]
        while rest and rest[0].startswith("-"):
            alone = ALONE.fullmatch(rest[0]) or rest[0].startswith("--") and "=" in rest[0]
            if not alone and not PAIRED.fullmatch(rest[0]):
                return [UNCLEAR]
            rest = rest[1 if alone else 2:]
        image, _, print_ = (rest[0] if rest else "?").partition("@")
        return [(image, print_ if re.fullmatch(r"sha256:[0-9a-f]{64}", print_) else None, "docker")]
    if program not in RUNNERS:
        return [UNCLEAR]
    rest, named, files, more_runs = words[1:], [], [], []
    more = program == "pip"  # Whether every word is a package, not only the first.
    own = False  # Whether the first word is a command or a file of one's own.
    if RUNNERS[program]:
        if rest and all(w in ("--version", "-v", "-V", "--help", "-h") for w in rest):  # A question about itself. Without a word at all, yarn installs.
            return []
        at, taking = 0, BEFORE.get(program, ())
        while at < len(rest) and rest[at].startswith("-"):
            if rest[at].partition("=")[0] not in {*taking, *PLAIN}:
                return [UNCLEAR]
            at += 2 if rest[at] in taking else 1
        if at >= len(rest):
            return [UNCLEAR]
        if rest[at] not in RUNNERS[program]:
            if program == "bun":  # A file or a script of one's own. Bun can also run what stands at an address.
                said = rest[0] == "run"
                script = "".join(rest[said:said + 1])
                own = re.fullmatch(r"[\w.][\w./:-]*", script) and not re.search(r"//|^(npm|jsr|https?|data|file):", script) and (said or re.search(r"\.[cm]?[jt]sx?$", script))
                return [] if own else [UNCLEAR]
            return [] if at == 0 and rest[0] in HERE.get(program, ()) else [UNCLEAR]
        if program == "uv" and rest[at] in ("tool", "pip"):
            then = rest[at + 1] if at + 1 < len(rest) else ""
            if then not in ("run", "install"):  # Looking at what is there fetches nothing.
                return [] if at == 0 and then in HERE[f"uv {rest[at]}"] else [UNCLEAR]
        own, more = program == "uv" and rest[at] == "run", more or rest[at] in ("install", "i", "add", "pip")
        rest = [w for i, w in enumerate(rest) if i != at and not (program == "uv" and rest[at] in ("tool", "pip") and w in ("run", "install"))]
    module = False
    while rest:
        word = rest.pop(0)
        option, given, value = word.partition("=")
        module |= word in ("-m", "--module")
        full = word if option in TAKING else next((o for o in LISTS + INSTEAD + BESIDE if len(option) > 3 and o.startswith(option)), option)  # Some of these programs take the beginning of an option for all of it.
        moved |= word.startswith("-") and full not in HARMLESS and option not in HARMLESS
        if own and word.startswith("-") and program == "uv" and option not in {*ALWAYS, *WITH, *TAKING, *LISTS, *BESIDE, "-p", "-w", "-i", "-f", "-c"}:
            more_runs = [UNCLEAR]  # Whether the next word belongs to it isn't known, so what is run isn't either.
            break
        if full in LISTS or program in ("pip", "uv") and re.match(r"-r.", word):
            files.append((value or (rest.pop(0) if rest and full in LISTS else word), None, None))  # Whatever it is called, nobody read it.
        elif full in INSTEAD + BESIDE or option == "-p" and program in NODE or option == "-w" and program in ("uv", "uvx"):
            named += (value if given else rest.pop(0) if rest else "?").split(",")
            own = own or full not in BESIDE + ("-w",)
        elif word in TAKING or own and word in WITH or word == "-p" or word in ("-i", "-f", "-c") and program in ("pip", "uv"):
            rest = rest[1:]
        elif not word.startswith("-"):
            if own:  # A command that this one starts can fetch something itself, and an address is a program from elsewhere.
                python = ["python3", "-m"] if module else ["python3"] if re.search(r"(?i)\.pyw?$", word) else []
                more_runs = [(word, None, None)] if "://" in word else fetched([*python, word, *rest])
            else:
                named.append(word)
            if not more:
                break
    if program == "deno":  # A file of one's own isn't a package.
        named = [n for n in named if re.match(r"(npm|jsr|https?):", n)]
    exact = r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?" if program in NODE else r"\d+(?:\.\d+)*(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?(?:\+[0-9A-Za-z.]+)?"
    out, source = files, None if moved else "npm" if program in NODE else "PyPI"
    for name in named:
        found = re.fullmatch(rf"(?:npm:)?(@?[^@=<>~!\[\s]+)(?:\[[^\]]*\])?(?:@|==)({exact})", name)
        out.append((found[1], found[2], source) if found else (re.split(r"(?<!^)[@=<>~!\[]", name.removeprefix("npm:") or "?")[0], None, source))
    return out + more_runs


def vouched(words, checked):
    """Refuse a command that would run whatever is newest under a name. A name that nobody here knows needs a person who looked it up:
    models invent names of packages, and attackers register the ones that are invented often."""
    for name, version, source in fetched(words):
        if name is None:
            if not checked:
                raise ValueError("Mellobell can't follow everything that this command starts. Look at what it does, then tick the box. If it fetches a package, write that program first, with one full version.")
            continue
        known = KNOWN.get(name)
        near = [k for k in difflib.get_close_matches(name.lower(), KNOWN, 3, .8) if k != name]
        if not known and near and not checked:
            raise ValueError(f"Mellobell knows {near[0]}, not {name}. A name that is almost right is a common trap. Correct it, or look up who publishes it and tick the box.")
        if not version:
            full = {"docker": "@sha256:… with its whole fingerprint", "npm": "@1.2.3"}.get(source, "==1.2.3")
            raise ValueError(f"This would run whatever is newest under the name {name}, today and at every start. Name one full version, such as {name}{full}.")
        if known and known != source and not checked:
            raise ValueError(f"Mellobell knows {name} from {known}. This would take it from {source or 'somewhere else'}, where another package can have that name. Look up who publishes it there, then tick the box.")
        if not known and not checked:
            raise ValueError(f"Mellobell doesn't know {name}. Models invent such names, and attackers register them. Look up who publishes it, then tick the box.")


class Session:
    """A conversation with one server through the gate, for things that a person started."""

    def __init__(self, words, seconds=150):
        self.child = subprocess.Popen(words, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.timer = threading.Timer(seconds, self.child.terminate)  # Not killed, so that the gate can write down that it isn't known what happened.
        self.timer.start()
        self.count, self.said = 0, []
        self.reader = threading.Thread(target=self.drain, daemon=True)
        self.reader.start()

    def drain(self):
        with self.child.stderr as errors:
            for line in iter(lambda: errors.readline(4096), ""):
                self.said.append(line)
                del self.said[:-32]

    def __enter__(self):
        try:
            hello = {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "Mellobell desktop", "version": "1"}}
            self.server = self.ask("initialize", hello).get("serverInfo") or {}
            self.write({"method": "notifications/initialized"})
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        self.timer.cancel()
        try:
            self.child.stdin.close()
        except OSError:
            pass
        try:
            self.child.wait(8)
        except subprocess.TimeoutExpired:
            self.child.terminate()
            try:
                self.child.wait(3)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
        self.child.stdout.close()
        self.reader.join(timeout=2)

    def write(self, packet):
        try:
            self.child.stdin.write(json.dumps({"jsonrpc": "2.0", **packet}) + "\n")
            self.child.stdin.flush()
        except (OSError, ValueError):
            raise RuntimeError(self.why()) from None

    def why(self):
        """What the server itself said last, without our own trace after it."""
        try:
            status = self.child.wait(5) if self.child.poll() is None else self.child.returncode
        except subprocess.TimeoutExpired:
            status = None
        if status is not None:
            self.reader.join(timeout=.5)
        lines = []
        for line in self.said:
            if line.startswith("Traceback"):
                break
            lines.append(line.strip())
        fallback = "No error output. The process is still running." if status is None else f"No error output. Process exited with status {status}."
        last = next((line for line in reversed(lines) if line), fallback)
        return f"It didn't start, or stopped. {last.split('error: ', 1)[-1][-300:]}"

    def ask(self, method, params, raw=False):
        self.count += 1
        self.write({"id": self.count, "method": method, "params": params})
        line = self.child.stdout.readline()
        if not line:
            raise RuntimeError(self.why())
        reply = json.loads(line)
        if raw:
            return reply
        if "error" in reply:
            raise RuntimeError(str(reply["error"].get("message"))[:300])
        return reply["result"]

    def tools(self):
        out, cursor = [], None
        while len(out) < 512:
            page = self.ask("tools/list", {} if cursor is None else {"cursor": cursor})
            out += page["tools"]
            cursor = page.get("nextCursor")
            if not cursor:
                break
        return out


def slug(name, taken):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32] or "connection"
    return next(s for s in (base, *(f"{base}-{n}" for n in range(2, 999))) if s not in taken)


def text(value, what, most=200):
    if not isinstance(value, str) or not value.strip() or len(value) > most or re.search(r"[\x00-\x08\x0b-\x1f]", value):
        raise ValueError(f"{what} is needed, in at most {most:,} characters.")
    return value.strip()


def openapi(source):
    """The operations that an OpenAPI 3 description lists. It is a file from someone else, so it is only read."""
    try:
        doc = json.loads(source)
        paths = doc["paths"].items()
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("That isn't an OpenAPI description in JSON. If you have it as YAML, export it as JSON first.") from None

    def follow(node, depth=0):
        """Put what a reference points to in its place, as far as a model needs it."""
        if depth > 8:
            return {}
        if isinstance(node, dict):
            if isinstance(node.get("$ref"), str):
                found = doc
                for part in node["$ref"].lstrip("#/").split("/"):
                    found = found.get(part.replace("~1", "/").replace("~0", "~"), {}) if isinstance(found, dict) else {}
                return follow(found, depth + 1)
            return {k: follow(v, depth + 1) for k, v in node.items() if k not in ("example", "examples", "xml", "externalDocs")}
        return [follow(v, depth + 1) for v in node] if isinstance(node, list) else node

    out, names = [], set()
    for path, item in paths:
        for method in ("get", "post", "put", "patch", "delete"):
            op = item.get(method) if isinstance(item, dict) else None
            if not isinstance(op, dict):
                continue
            fields = {}
            for p in map(follow, [*(item.get("parameters") or []), *(op.get("parameters") or [])]):
                if p.get("in") in ("path", "query") and isinstance(p.get("name"), str):
                    key = re.sub(r"[^A-Za-z0-9_-]", "_", p["name"])[:64]
                    fields[key] = {"in": p["in"], "key": p["name"], "type": (p.get("schema") or {}).get("type", "string"),
                                   "description": str(p.get("description") or "")[:300], "required": p["in"] == "path" or p.get("required") is True}
            body = ((follow(op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema")
            if body:
                fields["body"] = {**body, "in": "body", "type": body.get("type", "object"), "required": (follow(op["requestBody"]).get("required") is True)}
            words = re.sub(r"[^A-Za-z0-9_-]+", "_", str(op.get("operationId") or f"{method}_{path}")).strip("_")[:56] or method
            name = next(n for n in (words, *(f"{words}_{i}" for i in range(2, 999))) if n not in names)
            names.add(name)
            out.append({"name": name, "method": method.upper(), "path": path, "about": str(op.get("summary") or op.get("description") or "")[:300], "fields": fields})
    if not out:
        raise ValueError("The description lists no operations.")
    if len(out) > 128:
        raise ValueError(f"The description lists {len(out)} operations. A model can't choose well among so many. Leave the 128 or fewer that you need.")
    servers = doc.get("servers") or [{}]
    return {"name": str((doc.get("info") or {}).get("title") or "")[:60], "base": servers[0].get("url") if isinstance(servers[0], dict) else None, "operations": out}


def operations(items):
    """Check operations that a person wrote, such as {"method": "GET", "path": "/parts/{id}", "name": "part"}."""
    if not isinstance(items, list) or not 0 < len(items) <= 128:
        raise ValueError("List between 1 and 128 operations.")
    out, names = [], set()
    for item in items:
        method, path = str(item.get("method", "GET")).upper(), text(item.get("path"), "A path", 1000)
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE") or not path.startswith("/") or re.search(r"[\s#]|//|(^|/)\.\.?(/|$)", path):
            raise ValueError(f"{method} {path} isn't an operation. Write one such as GET /parts/{{id}}")
        fields = {}
        for key, about in (item.get("fields") or {}).items():
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) or about.get("in") not in ("path", "query", "body"):
                raise ValueError(f"{key} has to be in the path, the query or the body.")
            fields[key] = about
        for key in re.findall(r"\{([A-Za-z0-9_.-]+)\}", path):
            fields.setdefault(re.sub(r"[^A-Za-z0-9_-]", "_", key), {"in": "path", "key": key, "type": "string", "required": True})
        if method in ("POST", "PUT", "PATCH"):
            fields.setdefault("body", {"in": "body", "type": "object", "required": False})
        name = item.get("name") or re.sub(r"[^A-Za-z0-9_-]+", "_", f"{method.lower()}_{path}").strip("_")[:56]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(name)) or name in names:
            raise ValueError(f"Give each operation a short name of its own. {name} can't be used.")
        names.add(name)
        out.append({"name": name, "method": method, "path": path, "about": str(item.get("about") or "")[:300], "fields": fields})
    return out


class Connections:
    def __init__(self, home, name, policy, changed=lambda: None, sealed=lambda: False):
        self.home, self.policy, self.changed, self.sealed = home, policy, changed, sealed
        self.file = home / "connections.json"
        self.tag = name  # Another folder's company has its own keys.
        self.profile = gateway.Profile(name, policy.projection)
        self.routes = self.profile.folder / "connections.json"
        self.lock, self.checking = threading.RLock(), {}

    # The file

    def load(self, path=None):
        empty = {"connections": [], "apps": {}, "servers": [], "removed": []}
        try:
            held = json.loads((path or self.file).read_text())
        except FileNotFoundError:
            return empty
        except (OSError, ValueError) as error:
            raise ValueError(f"connections.json can't be read, so no connection is used. {error}") from None
        try:
            held = {**empty, **held}
            held["apps"].pop("solve", None)  # Settings from before the Builder.
            seen = set()
            for c in held["connections"]:
                assert SLUG.fullmatch(c["id"]) and c["id"] not in seen and c["id"] not in ("business", "documents") and c["kind"] in KINDS, f"connection {c.get('id')}"
                seen.add(c["id"])
                assert set(c["apps"]) <= set(APPS) and all(t["mode"] in MODES for t in c["tools"].values()), f"what {c['id']} may do"
                if c["kind"] in ("remote", "api"):
                    place(c["target"])
            for app, rule in held["apps"].items():
                assert app in APPS and set(rule) <= set(RULE), f"the rule for {app}"
                assert all(type(rule.get(k, False)) is bool for k in ("private", "consent")) and rule.get("place") in (None, *PLACES), f"the rule for {app}"
            for s in held["servers"]:
                assert SLUG.fullmatch(s["id"]), "a model server"
                place(s["url"])
        except (AssertionError, KeyError, TypeError, AttributeError, ValueError) as error:
            raise ValueError(f"connections.json has a mistake, so no connection is used: {error}") from None
        return held

    def write(self, held):
        late = [r for r in held["removed"] if time.time() - r["when"] > KEEP]
        held["removed"] = [r for r in held["removed"] if r not in late]
        self.remember()
        replace(self.file, held)
        for r in late:
            self.forget(r["what"])
        self.changed()

    def remember(self):
        """Keep the settings as they are now, before they change. Keys were never in them."""
        if self.file.is_file():
            place = self.home / "connections-before"
            place.mkdir(mode=0o700, exist_ok=True)
            now = self.file.read_bytes()
            held = sorted(place.glob("*.json"))
            if not held or held[-1].read_bytes() != now:
                (place / f"{time.time_ns() // 1000000}.json").write_bytes(now)
                for old in held[:-(VERSIONS - 1)]:
                    old.unlink()

    def versions(self):
        out = []
        for path in sorted((self.home / "connections-before").glob("*.json"), reverse=True):
            try:
                held = json.loads(path.read_text())
                out.append({"id": path.stem, "when": int(path.stem), "connections": [
                    {"name": c["name"], "apps": c["apps"]} for c in held["connections"]], "private": [a for a, r in held.get("apps", {}).items() if r.get("private")]})
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return out

    def restore(self, body):
        """Go back to earlier settings, also when the file of today can't be read. The ones of now are kept first."""
        ident = str(body.get("version"))
        path = self.home / "connections-before" / f"{ident}.json"
        if not re.fullmatch(r"\d{1,16}", ident) or not path.is_file():
            raise ValueError("Those settings aren't there any more.")
        with self.lock:
            held = self.load(path)
            try:
                waiting = self.load()["removed"]
            except ValueError:
                waiting = []
            back = {c["id"] for c in held["connections"]}
            held["removed"] = [r for r in waiting if r["what"]["id"] not in back]
            self.write(held)
        return self.view()

    def forget(self, item):
        for reference in (*item.get("secrets", {}).values(), *filter(None, [item.get("signin", {}).get("again")])):
            vault.drop(reference)

    def signed(self, ident, at, got):
        """Somebody signed in to this one at its own page. What renews the pass is kept apart, so that no program that uses the connection gets it."""
        with self.lock:
            held = self.load()
            c, again = self.one(held, ident), f"{self.tag}/{ident}/AGAIN"
            if got["refresh"]:
                vault.put(again, got["refresh"])
            c["signin"] = {**at, "ends": got["ends"], "again": again if got["refresh"] else None}
            self.write(held)

    def tidy(self):
        """When RattleOS starts, finish the removals whose time to undo has passed."""
        try:
            with self.lock:
                held = self.load()
                if any(time.time() - r["when"] > KEEP for r in held["removed"]):
                    self.write(held)
        except (OSError, ValueError):
            pass

    def one(self, held, ident, among="connections"):
        found = next((c for c in held[among] if c["id"] == ident), None)
        if not found:
            raise ValueError("That connection isn't there any more.")
        return found

    # Where data goes

    @staticmethod
    def remote(c):
        """1 if using it can send data to another computer.

        A program, or an address on this computer, counts as that until a person says otherwise, since both can pass data on.
        """
        if c["kind"] in ("remote", "api") and place(c["target"]):
            return 1
        if c["kind"] == "ready":
            return int(c["builtin"] in ("fetch", "opcua", "grafana"))
        return int(c.get("local") is not True)

    def route(self, c, held, allow=None, probe=False):
        """What the gate needs to know: how to start the server, and who may do what with it."""
        env, argv = {"PATH": os.environ.get("PATH", os.defpath)}, None
        if c["kind"] == "ready":
            argv = self.profile.program(c["builtin"]) + {"filesystem": [c.get("folder")], "git": ["--repository", c.get("folder")],
                "opcua": ["-P", str(PROJECT / "apps/opcua.py"), c.get("target")], "grafana": ["--disable-write", "--disable-api", "--disable-admin", "--usage-stats", "disabled"]}.get(c["builtin"], [])
            if c["builtin"] == "grafana":
                env["GRAFANA_URL"] = c["target"]
            if c["builtin"] == "memory":
                env["MEMORY_FILE_PATH"] = str(self.notes(c) / "notes.jsonl")
        elif c["kind"] == "program":
            words = shlex.split(c["target"])
            argv = [shutil.which(words[0]) or words[0], *words[1:]]
            env["HOME"] = str(Path.home())  # The person's own program may keep its settings there.
        elif c["kind"] == "remote":
            argv = [sys.executable, str(PROJECT / "apps/remote.py"), c["target"], c.get("header") or "Authorization"]
        else:
            spec = self.profile.folder / f"api-{c['id']}.json"
            replace(spec, {"base": c["target"], "header": c.get("header"), "operations": c["operations"]})
            argv = [sys.executable, str(PROJECT / "apps/web_api.py"), str(spec)]
        out = {"argv": argv, "env": env, "secrets": c.get("secrets", {}), "remote": self.remote(c), "cell": self.cell(c), **({"until": c["until"]} if c.get("until") else {})}
        if probe:
            return {**out, "allow": [], "apps": [PROBE], "private": [], "consent": [PROBE]}
        apps = [APPS[a] for a in c["apps"]]
        return {
            **out, "apps": apps, "consent": apps,  # Letting an app in is the consent, and the page says so where a person does it.
            "private": [n for a, n in APPS.items() if self.rule(a, held)["private"]],
            "allow": [{"name": n, "arguments": "*"} for n, t in c["tools"].items() if t["mode"] == "allow"] if allow is None else allow,
            "reads": [n for n, t in c["tools"].items() if t["reads"] and not (c.get("builtin") and n in gateway.ADDS)],  # Everything else is never sent twice without a person.
            "pins": {n: t["pin"] for n, t in c["tools"].items() if t["mode"] != "off"},
        }

    def gate(self, routes, ident, app, errors=False, talk=()):
        words = [sys.executable, str(gateway.GATE), str(routes), ident, "--app", str(app), *talk]
        return words + ["--errors"] * errors + ["--host-projection"] * self.policy.projection

    def notes(self, c):
        """The folder where a Notes connection keeps its file, and the lock and draft that it makes beside it."""
        place, before = self.home / "notes" / c["id"], self.home / f"{c['id']}.jsonl"
        place.mkdir(mode=0o700, parents=True, exist_ok=True)
        if before.is_file() and not (place / "notes.jsonl").exists():
            before.rename(place / "notes.jsonl")
        return place

    def cell(self, c):
        """What this connection's program can reach. The computer's own system enforces that, whatever the program does."""
        held = self.room(c)
        return {**held, "net": "here"} if held["net"] and self.sealed() else held

    def room(self, c):
        hide = gateway.hidden(self.home)
        if c["kind"] == "program":  # A person's own. Nobody here knows what it needs, so only what it can never need is closed.
            return {"loose": True, "net": True, "hide": hide}
        if c["kind"] == "ready":
            name, folder = c["builtin"], c.get("folder")
            tools = str(Path(self.profile.program(name)[-1]).parents[TOOLS[name][1].count("/")])
            net = "away" if name == "fetch" else True if name in ("opcua", "grafana") else False
            own = ours() if name == "opcua" else {"read": []}
            return {**own, "net": net, "read": [tools, *own["read"]], "write": [str(self.notes(c))] if name == "memory" else [], "folder": folder, "hide": hide}
        spec = [str(self.profile.folder / f"api-{c['id']}.json")] if c["kind"] == "api" else []
        own = ours("away" if place(c["target"]) else True)
        return {**own, "read": [*own["read"], *spec], "hide": hide}

    def reading(self):
        """For each connection, if it is on another computer, and the tools that a person allowed when they said that they only read."""
        return {c["id"]: {"remote": bool(self.remote(c)), "reads": [n for n, t in c["tools"].items() if t["reads"] and t["mode"] == "allow" and not (c.get("builtin") and n in gateway.ADDS)]} for c in self.load()["connections"]}

    def verdicts(self, held):
        """The kernel's answer for each app and connection: 1 for yes, "app" or "private" for why not."""
        out = {}
        with self.policy.port() as port:
            for c in held["connections"]:
                for app, number in APPS.items():
                    granted = number if app in c["apps"] else next((APPS[a] for a in c["apps"]), 0)
                    released = port.call("release_data", int(self.rule(app, held)["private"]), self.remote(c), int(app in c["apps"]))
                    owns = port.call("sys_mcp_call", 3, number, granted, 1, 1, 1, 64, LIMIT)
                    out[c["id"], app] = "app" if owns != 1 else "private" if released != 1 else 1
        return out

    def config(self, app, talk=()):
        """The servers that an app's assistant is started with. Each has a gate that knows which app it works for."""
        with self.lock:
            held = self.load()
            said = self.verdicts(held)
            mine = [c for c in held["connections"] if said[c["id"], app] == 1 and any(t["mode"] != "off" for t in c["tools"].values())]
            replace(self.routes, {c["id"]: self.route(c, held) for c in mine})
        return {c["id"]: self.gate(self.routes, c["id"], APPS[app], talk=talk) for c in mine}

    # Looking

    def view(self):
        try:
            held, error = self.load(), None
        except ValueError as problem:
            held, error = {"connections": [], "apps": {}, "servers": [], "removed": []}, str(problem)
        said = self.verdicts(held)
        shown = []
        for c in held["connections"]:
            item = {k: v for k, v in c.items() if k not in ("secrets", "operations", "removed", "signin")}
            item["signed"] = bool(c.get("signin"))
            item["key"] = bool(c.get("secrets")) and ("environment" if any(r.startswith("env:") for r in c["secrets"].values()) else "keychain")
            item["remote"], item["checking"] = self.remote(c), c["id"] in self.checking
            item["says"] = {app: said[c["id"], app] for app in APPS}
            shown.append(item)
        have = {c.get("builtin") for c in held["connections"]}
        return {
            "error": error, "file": str(self.file), "keeper": vault.keeper(), "connections": shown,
            "ready": [{**r, "missing": missing(r["id"]) if r.get("needs") else None} for r in READY if r["id"] not in have],
            "apps": {app: self.own(app, held) for app in APPS}, "sealed": self.sealed(),
            "servers": [{**{k: v for k, v in s.items() if k != "secrets"}, "key": bool(s.get("secrets"))} for s in held["servers"]],
            "makers": [{"id": k, "name": m["name"], "about": m["about"], "keys": m["keys"], "there": any(s.get("maker") == k for s in held["servers"])} for k, m in MAKERS.items()],
            "removed": [r["what"]["name"] for r in held["removed"][-1:] if time.time() - r["when"] < KEEP],
        }

    # Changing

    def key(self, item, name, value, days=90):
        """Keep a key for an item, for so many days. `env:NAME` reads a variable of that name instead."""
        value = text(value, "A key", vault.LONGEST)
        if type(days) is not int or days not in DAYS:  # Before the old key is replaced.
            raise ValueError(f"A key can be used for {', '.join(map(str, DAYS[:-1]))} or {DAYS[-1]} days before it has to be entered again.")
        reference = value if vault.VARIABLE.fullmatch(value) else f"{self.tag}/{item['id']}/{name}"
        if reference != value:
            vault.put(reference, value)
        else:
            vault.get(reference)
        item.setdefault("secrets", {})[name] = reference
        ends = {n: t for n, t in item.get("ends", {}).items() if n in item["secrets"]} | {name: int(time.time()) + days * 86400}
        item.update(ends=ends, until=min(ends.values()))  # The connection stops with the first of its keys that runs out.

    def save(self, body):
        """Add a connection, or change the address, key or name of one. Then look at what it offers."""
        with self.lock:
            held = self.load()
            old = self.one(held, body["id"]) if body.get("id") else None
            c = copy.deepcopy(old) if old else {"id": None, "kind": body.get("kind"), "apps": [], "tools": {}, "state": "new", "said": ""}
            ready = next((r for r in READY if r["id"] == body.get("ready")), None)
            if not old and ready:
                c.update(kind=ready["kind"], name=ready["name"], about=ready["about"])
                body = {"target": ready.get("target"), **body}
            if c["kind"] not in KINDS:
                raise ValueError("Pick what to connect.")
            if body.get("name") or "name" not in c:
                c["name"] = text(body.get("name"), "A name", 60)
            taken = {x["id"] for x in held["connections"]} | {r["what"]["id"] for r in held["removed"]} | {"business", "documents"}
            c["id"] = c["id"] or slug(c["name"], taken)
            if c["kind"] == "ready":
                if not old:
                    if not ready or not ready.get("needs"):
                        raise ValueError("Pick what to connect.")
                    c["builtin"] = ready["id"]
                needs = next(r for r in READY if r["id"] == c["builtin"])
                if missing(c["builtin"]):
                    raise ValueError(f"{needs['name']} needs {missing(c['builtin'])}, which isn't installed on this computer.")
                if needs.get("folder") and (body.get("folder") or not old):
                    folder = Path(text(body.get("folder"), needs["folder"], 1000)).expanduser()
                    if not folder.is_dir():
                        raise ValueError(f"There is no folder {folder}.")
                    if self.home.resolve() in [folder.resolve(), *folder.resolve().parents] or folder.resolve() in self.home.resolve().parents:
                        raise ValueError("Pick a folder that doesn't hold Mellobell's own records.")
                    c["folder"] = str(folder.resolve())
                if needs.get("address") and (body.get("target") or not old):
                    target = text(body.get("target"), needs["address"], 500)
                    if c["builtin"] == "opcua":
                        if not re.fullmatch(r"opc\.tcp://[A-Za-z0-9.\[\]:-]+(/[\w./-]*)?", target):
                            raise ValueError("A controller's address looks like opc.tcp://192.168.1.20:4840")
                    else:
                        place(target)
                    if old and target != old["target"] and c.get("secrets") and not body.get("key"):
                        raise ValueError("Enter the key again. The old one was given for another address.")
                    c["target"] = target
                if needs.get("key") and not c.get("secrets") and not body.get("key"):
                    raise ValueError(f"{needs['name']} needs a key: {needs['key'][0].lower()}{needs['key'][1:]}.")
            elif body.get("target") or not old:
                target = text(body.get("target"), "A command" if c["kind"] == "program" else "An address", 2000)
                if c["kind"] == "program":
                    try:
                        words = shlex.split(target)
                    except ValueError:
                        raise ValueError("The command has an unclosed quote.") from None
                    if not words or not shutil.which(words[0]):
                        raise ValueError(f"{words[0] if words else 'That'} isn't installed on this computer.")
                    vouched(words, body.get("checked") is True)
                else:
                    place(target)
                if old and target != old.get("target") and c.get("secrets") and not body.get("key"):
                    raise ValueError("Enter the key again. The old one was given for another address.")
                c["target"] = target
            if c["kind"] != "ready" and "local" in body:
                c["local"] = body["local"] is True
            if c["kind"] == "api" and (body.get("operations") or not old):
                c["operations"] = operations(body.get("operations"))
            if body.get("header"):
                if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", str(body["header"])) or body["header"].lower() in ("host", "content-length", "connection", "transfer-encoding"):
                    raise ValueError("That isn't the name of a header for a key.")
                c["header"] = body["header"]
            if body.get("key"):
                name = "GRAFANA_SERVICE_ACCOUNT_TOKEN" if c.get("builtin") == "grafana" else "RATTLEOS_KEY"
                if c["kind"] == "program":
                    name = str(body.get("variable") or "")
                    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", name) or name in ("PATH", "HOME") or OBEYED.match(name) or SETTING.match(name):
                        raise ValueError("Name the variable that the program reads its key from, such as API_KEY.")
                self.key(c, name, body["key"], body.get("days", 90))
            self.stays(c)
            c["state"], c["said"] = "new", ""
            if old:
                held["connections"][held["connections"].index(old)] = c
            else:
                held["connections"].append(c)
            self.write(held)
        self.check({"id": c["id"]})
        return {**self.view(), "id": c["id"]}

    def check(self, body):
        """Start the server and ask what it offers. The page follows along."""
        ident = body.get("id")
        with self.lock:
            self.stays(self.one(self.load(), ident))
            if ident in self.checking:
                return self.view()
            job = self.checking[ident] = threading.Thread(target=self.look, args=(ident,), daemon=True)
        job.start()
        return self.view()

    def look(self, ident):
        temporary = self.profile.folder / f"look-{ident}.json"
        try:
            held = self.load()
            c = self.one(held, ident)
            if c["kind"] == "ready" and not self.profile.installed(c["builtin"]):
                words, extra = self.profile.install(c["builtin"])
                done = subprocess.run(words, env={**os.environ, **extra}, capture_output=True, text=True, timeout=600)
                if done.returncode:
                    raise RuntimeError(f"It couldn't be installed. {(done.stderr.strip().splitlines() or ['No reason given.'])[-1][-300:]}")
            replace(temporary, {ident: self.route(c, held, probe=True)})
            with Session(self.gate(temporary, ident, PROBE, errors=True)) as session:
                offered = session.tools()
            known, news = gateway.DEFAULTS.get(c.get("builtin"), "").split(), {}
            for tool in offered:
                name = str(tool["name"])
                if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name):
                    continue
                was = c["tools"].get(name)
                fresh = {"mode": "allow" if name in known and not self.remote(c) else "ask", "pin": pin(tool), "reads": ((tool.get("annotations") or {}).get("readOnlyHint") is True or name in known) and not (name in known and name in gateway.ADDS),
                         "about": " ".join(str(tool.get("description") or "").split())[:400]}
                if was:  # What a person chose stays, unless the tool isn't what they looked at any more.
                    fresh["mode"] = was["mode"] if was["pin"] == fresh["pin"] or was["mode"] == "off" else "ask"
                    if was["pin"] != fresh["pin"] or was.get("changed"):
                        fresh["changed"] = True
                news[name] = fresh
            result = {"tools": news, "state": "ready", "said": "" if news else "It answered, but offers no tools."}
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as error:
            result = {"state": "failed", "said": str(error)[-400:] or type(error).__name__}
        finally:
            temporary.unlink(missing_ok=True)
        with self.lock:
            try:
                held = self.load()
                self.one(held, ident).update(result, checked=time.strftime("%Y-%m-%dT%H:%M:%S"))
                self.write(held)
            except (OSError, ValueError):
                pass  # It was removed while this looked at it.
            finally:
                # Mark complete only once readers can observe the durable verdict.
                self.checking.pop(ident, None)

    def allow(self, body):
        """Let apps use a connection, or say what its tools may do."""
        with self.lock:
            held = self.load()
            c = self.one(held, body.get("id"))
            if "app" in body:
                app = body["app"]
                if app not in APPS:
                    raise ValueError("Unknown app")
                if body.get("on") is True:
                    self.stays(c)
                    if self.remote(c) and body.get("consent") is not True:
                        raise ValueError(f"Agree that {app.capitalize()} may send records to {c['name']} first.")
                    if self.remote(c) and self.rule(app, held)["private"]:
                        raise ValueError(f"{app.capitalize()} keeps its data on this computer, and {c['name']} doesn't run here. Change that rule first.")
                    c["apps"] = sorted({*c["apps"], app}, key=APPS.get)
                else:
                    c["apps"] = [a for a in c["apps"] if a != app]
            for name, mode in (body.get("tools") or {}).items():
                if name not in c["tools"] or mode not in MODES:
                    raise ValueError("Unknown tool")
                c["tools"][name]["mode"] = mode
                c["tools"][name].pop("changed", None)
            self.write(held)
        return self.view()

    def own(self, app, held=None):
        """What a person set for this app itself."""
        return {**RULE, **(held or self.load())["apps"].get(app, {})}

    def rule(self, app, held=None):
        """The rule that holds now. While nothing may leave this computer, the data of every app is private, and what is proven about private
        data does the rest."""
        rule = self.own(app, held)
        return {**rule, "private": True} if self.sealed() else rule

    def stays(self, c=None):
        """Refuse a connection that goes elsewhere while nothing may leave this computer."""
        if self.sealed() and (c is None or self.remote(c)):
            raise ValueError(f"AI sends nothing out of this computer, and {c['name'] if c else 'that'} {'may go elsewhere' if c else 'is elsewhere'}. Change that in Permissions first.")

    def govern(self, body):
        """Where an app's model runs, and whether its data may leave this computer."""
        app = body.get("app")
        if app not in APPS:
            raise ValueError("Unknown app")
        with self.lock:
            held = self.load()
            rule = {**self.own(app, held), **{k: body[k] for k in RULE if k in body}}
            if rule["place"] not in (None, *PLACES) or any(type(rule[k]) is not bool for k in ("private", "consent")) or any(rule[k] is not None and not isinstance(rule[k], str) for k in ("model", "fallback")):
                raise ValueError("That isn't a rule.")
            held["apps"][app] = rule
            self.write(held)
        return self.view()

    def remove(self, body):
        with self.lock:
            held = self.load()
            among = "servers" if body.get("server") else "connections"
            item = self.one(held, body.get("server") or body.get("id"), among)
            held[among].remove(item)
            held["removed"].append({"when": time.time(), "from": among, "what": item})
            self.write(held)
        return self.view()

    def undo(self, body):
        with self.lock:
            held = self.load()
            if not held["removed"]:
                raise ValueError("There is nothing to undo.")
            last = held["removed"].pop()
            held[last["from"]].append(last["what"])
            self.write(held)
        return self.view()

    # The person's own model servers

    def serve(self, body):
        """Add a server that people run themselves, such as vLLM on rented GPUs."""
        self.stays()
        with self.lock:
            held = self.load()
            maker = MAKERS.get(str(body.get("maker"))) if body.get("maker") else None
            if body.get("maker"):
                if not maker:
                    raise ValueError("There is no such maker here. Add it as a model server with its address.")
                if any(x.get("maker") == body["maker"] for x in held["servers"]):
                    raise ValueError(f"{maker['name']} is connected already. Remove it under Servers and accounts first to use another key.")
                if not body.get("key"):
                    raise ValueError(f"{maker['name']} needs an API key.")
            url = maker["url"] if maker else re.sub(r"/v1/?$", "", text(body.get("url"), "An address", 1000).rstrip("/"))
            place(url)
            name = maker["name"] if maker else text(body.get("name"), "A name", 60)
            s = {"id": slug(name, {x["id"] for x in held["servers"]} | {r["what"]["id"] for r in held["removed"]}), "name": name, "url": url, **({"maker": body["maker"]} if maker else {})}
            if body.get("key"):
                self.key(s, "SERVER_KEY", body["key"], body.get("days", 90))
            try:
                s["models"] = self.offered(s)
            except (Failed, ValueError) as error:
                self.forget(s)
                raise ValueError(str(error)) from None
            held["servers"].append(s)
            self.write(held)
        return self.view()

    def offered(self, s):
        with fence.way(urlsplit(s["url"]).hostname):  # Somebody is just signing in there.
            return self.list_(s)

    def list_(self, s):
        headers = {"Content-Type": "application/json"}
        if s.get("secrets"):
            headers["Authorization"] = f"Bearer {vault.get(s['secrets']['SERVER_KEY'])}"
        base = s["url"] + ("" if s["url"].endswith("/openai") else "/v1")  # Google has its own way of writing it.
        with Call("GET", base + "/models", headers, timeout=15) as call:
            if s.get("maker") and call.status == 400:  # xAI and Google say it this way. The list takes nothing else that could be wrong.
                raise Failed(f"{s['name']} refused the key.", 400)
            try:
                found = json.loads(call.check().read(4_000_000))["data"]
                if s.get("maker"):  # The newest first. A name with a day in it is left out if the same model stands there without one.
                    found = sorted(found, key=lambda m: -(m.get("created") or 0))
                    every = {str(m["id"]) for m in found}
                    found = [m for m in found if not MUTE.search(str(m["id"])) and not (DAY.search(str(m["id"])) and DAY.sub("", str(m["id"])) in every)]
                names = [str(m["id"]).removeprefix("models/") for m in found][:200]
            except (ValueError, KeyError, TypeError):
                raise Failed("It answered, but not with a list of models.") from None
        if s.get("maker") and names:
            return names
        # An empty request costs nothing, and shows whether the assistant can talk to it.
        with Call("POST", base + "/chat/completions", headers, b"{}", 15) as call:
            if call.status in (404, 405, 501):
                raise Failed("It has models, but nothing answers at /v1/chat/completions, which the assistant uses. vLLM, SGLang, llama.cpp and Ollama have it.", call.status)
            if call.status in (401, 403):
                call.check()
        if not names:
            raise Failed("It answered, but serves no models.")
        return names

    def models(self):
        """Every model on the person's own servers, as the assistant's list has them."""
        try:
            held = self.load()
        except ValueError:
            return []
        return [{"id": f"{s['id']}:{m}", "label": f"{m} on {s['name']}", "cloud": False, "place": "server", "remote": True, "server": s["id"], "model": m, **({"maker": s["maker"]} if s.get("maker") else {})}
                for s in held["servers"] for m in s.get("models", [])]

    def server(self, ident):
        """The address and key for one server, for the program that talks to it."""
        s = self.one(self.load(), ident, "servers")
        if s.get("until") and time.time() >= s["until"]:
            raise ValueError(f"The key of {s['name']} has run out. Enter a new one in Tools.")
        return s["url"], vault.get(s["secrets"]["SERVER_KEY"]) if s.get("secrets") else "none"
