#!/usr/bin/env python3
"""Local setup UI. Run python3 -m launcher from the project root."""
from .local import LOCAL
from .panel import ORIGIN
from .policy import NAME, Policy, overview
from .activity import activity
from .advice import GUIDE
from . import gateway, placement
from .bases import ENGINE
from .bounds import carry
from .browsers import Browsers, alive, gone, here, noted, there, window
from .stick import Stick
from .connections import vouched
from .desk import NAME as COMPANY, Desk, named
from .spend import REPORTS
from infra import fence, skills
import sqlite3
from infra.core import decode

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import select
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import unquote
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAVE = b"""oninstall = () => skipWaiting();
onactivate = e => e.waitUntil(registration.unregister().then(() => clients.matchAll({ type: 'window' })).then(all => Promise.all(all.map(c => c.navigate(c.url)))));
"""
LEAVING = "Your own company is on its way. Try that again in a moment."
TOKEN, HANDED, BORN = secrets.token_urlsafe(24), {}, secrets.token_hex(6)
# The page's own script and pictures. They hold nothing private, so they need no token.
PUBLIC = {
    **{f"/{name}.js": (HERE / f"{name}.js", "text/javascript") for name in ("desk", "links", "hearing", "ears")},
    **{f"/page/{file.name}": (file, "text/javascript") for file in (HERE / "page").glob("*.js")},
    **{f"/three/{file.name}": (file, "text/javascript") for file in (HERE / "three").glob("*.js")},
    "/art/film.mp4": (HERE.parent / "art/film.mp4", "video/mp4"),
    **{f"/art/logos/{file.name}": (file, "image/svg+xml") for file in (HERE.parent / "art/logos").glob("*.svg")},
    **{f"/{file.relative_to(HERE.parent).as_posix()}": (file, "image/webp" if file.suffix == ".webp" else "image/jpeg") for file in (HERE.parent / "art").rglob("*") if file.suffix in (".jpg", ".webp")},
}
# Latency targets and request rates may have decimals. Nothing that reaches the kernel does.
FRACTIONS = {"/api/desk/spend", "/api/desk/meter", "/api/desk/builder", "/api/desk/cut", "/api/desk/scale", "/api/desk/agents", "/api/desk/flows", "/api/desk/bases", "/api/desk/capacity", "/api/desk/emit", "/api/desk/bench", "/api/desk/ways"}
ROOT = Path.home() / "RattleOS"
POLICY = Policy(False)
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}")
# Catalog sizes are planning estimates, not device measurements.
# Dollars per million tokens: read, written, and read again from a cache.
PRICE = {m["id"]: m["price"] for m in json.loads((HERE.parent / "infra/prices.json").read_text())["claude"]}
CLOUD = [
    {
        "id": "claude-opus-5-6",
        "label": "Claude Opus 5.6",
        "price": PRICE["claude-opus-5-6"],
        "note": "Long, hard tasks",
    },
    {
        "id": "claude-sonnet-5-6",
        "label": "Claude Sonnet 5.6",
        "price": PRICE["claude-sonnet-5-6"],
        "note": "Fast and capable",
    },
    {
        "id": "claude-haiku-5-5",
        "label": "Claude Haiku 5.5",
        "price": PRICE["claude-haiku-5-5"],
        "note": "High volume, low cost",
    },
]
CONTEXT_TOKENS = 32768
CONTEXT_GB = 4  # A rough allowance for that context, beside the model's own weights.
MCPS = [
    {
        "id": "filesystem",
        "label": "Files",
        "note": "Read files in this setup's folder, and change them if you allow it",
        "needs": "npx",
    },
    {
        "id": "git",
        "label": "Git",
        "note": "The repository's history and diffs, and commits if you allow them",
        "needs": "uvx",
        "repo": True,
    },
    {
        "id": "fetch",
        "label": "Web pages",
        "note": "Fetch a page and read it as text",
        "needs": "uvx",
    },
    {
        "id": "memory",
        "label": "Memory",
        "note": "Remember facts between sessions",
        "needs": "npx",
    },
    {
        "id": "thinking",
        "label": "Step-by-step reasoning",
        "note": "Work through long problems in steps",
        "needs": "npx",
    },
]


def ask(*command, timeout=8):
    """A command's output, or None if it is missing, fails or hangs."""
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def github_repos():
    listed = ask(
        "gh",
        "repo",
        "list",
        "--limit",
        "60",
        "--json",
        "nameWithOwner,description,isPrivate",
        timeout=15,
    )
    return json.loads(listed) if listed else None


def local_models():
    held = {m["name"]: m for m in placement.held()}
    can = lambda name: {} if "tools" in (held[name].get("capabilities") or ["tools"]) else {"tools": False}
    others = [
        dict(id=k, label=k, gb=max(0.1, round(m.get("size", 0) / 1e9, 1)), note="Installed model", installed=True, **can(k))
        for k, m in held.items()
        if k not in {m["id"] for m in LOCAL} and not k.startswith("rattleos-")
    ]
    return [dict(model, installed=model["id"] in held, **(can(model["id"]) if model["id"] in held else {})) for model in LOCAL] + others


def scan():
    tools = {
        tool: bool(shutil.which(tool))
        for tool in ("ollama", "claude", "git", "gh", "npx", "uvx")
    }
    return {
        "system": "macOS" if sys.platform == "darwin" else sys.platform,
        "policy": POLICY.mode,
        "examples": POLICY.examples(),
        "rule": POLICY.rule(),
        "reviews": list(overview(ROOT)),
        "home": str(ROOT),
        "tools": tools,
        "accelerators": POLICY.devices(),
        "local": local_models(),
        "cloud": CLOUD,
        "guide": GUIDE,
        "context_gb": CONTEXT_GB,
        "mcps": MCPS,
        "repos": github_repos() if tools["gh"] else None,
        "setups": sorted(path.parent.name for path in ROOT.glob("*/setup.json")),
    }


def skill_file(name, text):
    """The text with the front matter that Claude Code needs to find a skill."""
    if re.match(r"---\r?\n.*?\r?\n---", text, re.S):
        return text
    lines = [line.strip("# \t\r") for line in text.splitlines()]
    about = next((line for line in lines if line), name)[:200]
    return f"---\nname: {name}\ndescription: {json.dumps(about, ensure_ascii=False)}\n---\n\n{text}"


def read_skill(name, text):
    """What a skill would do, in plain words. Without the engine nobody could have read it, so it isn't used."""
    if not ENGINE.is_file():
        raise ValueError("Skills need the engine that reads them. Run make engine, then try again.")
    asked = json.dumps({"files": [{"name": f"{name}/SKILL.md", "text": skill_file(name, text)}]})
    done = subprocess.run([str(ENGINE), "skill"], input=asked, capture_output=True, text=True, timeout=60)
    said = json.loads(done.stdout or "{}")
    if "verdict" not in said:
        raise ValueError(said.get("error") or "That skill can't be read.")
    return said


def servers(folder, chosen, custom, has_repo):
    # Never the setup's own folder: a tool that can write there could change what start.sh runs.
    files = str(folder / ("repo" if has_repo else "files"))
    known = {
        "filesystem": ("npx", ["-y", "@modelcontextprotocol/server-filesystem", files]),
        "git": ("uvx", ["mcp-server-git", "--repository", files]),
        "fetch": ("uvx", ["mcp-server-fetch"]),
        "memory": ("npx", ["-y", "@modelcontextprotocol/server-memory"]),
        "thinking": ("npx", ["-y", "@modelcontextprotocol/server-sequential-thinking"]),
    }
    out = {}
    for name in chosen:
        command, args = known[name]
        out[name] = {"command": command, "args": args}
        if name == "memory":
            out[name]["env"] = {"MEMORY_FILE_PATH": str(folder / "memory.jsonl")}
    for item in custom:
        target = item["target"]
        if target.startswith("https://"):
            out[item["name"]] = {"type": "http", "url": target}
        else:
            command, *args = shlex.split(target)
            out[item["name"]] = {"command": command, "args": args}
    return out


def direct_servers(custom):
    return sum(item["target"].startswith("https://") for item in custom)


def start_script(plan, config, home):
    tools = f"--strict-mcp-config --mcp-config {shlex.quote(str(config))}"
    lines = [
        "#!/bin/bash",
        "# Starts Claude Code with this setup's model, MCP servers and skills.",
        "# It uses only the MCP servers in that file, which run behind the Mellobell gate.",
        "set -euo pipefail",
        'cd "$(dirname "$0")"',
        f"if [ ! -f {shlex.quote(str(config))} ]; then",
        '  echo "The Mellobell folder has moved or was deleted. Put it back, or make this setup again." >&2',
        "  exit 1",
        "fi",
        # A skill that changed after a person agreed to it could tell the model anything.
        f"{shlex.quote(sys.executable)} {shlex.quote(str(HERE.parent / 'infra/skills.py'))} .claude/skills {shlex.quote(str(Path(config).with_name('skills.json')))}",
        "",
    ]
    if plan.get("reports"):
        lines += [
            "# Claude Code tells Mellobell on this computer what its calls took: times, tokens and cost, and no word of what was said.",
            "# If you or your company send that somewhere else already, it stays that way.",
            'if [ -z "${CLAUDE_CODE_ENABLE_TELEMETRY:-}${OTEL_LOGS_EXPORTER:-}${OTEL_EXPORTER_OTLP_ENDPOINT:-}${OTEL_EXPORTER_OTLP_LOGS_ENDPOINT:-}" ]; then',
            "  export CLAUDE_CODE_ENABLE_TELEMETRY=1 OTEL_LOGS_EXPORTER=otlp OTEL_EXPORTER_OTLP_LOGS_PROTOCOL=http/json",
            f"  export OTEL_EXPORTER_OTLP_LOGS_ENDPOINT={REPORTS} OTEL_EXPORTER_OTLP_LOGS_HEADERS={shlex.quote('Authorization=Bearer ' + plan['reports'])}",
            "fi",
            "",
        ]
    if plan["provider"] == "cloud":
        lines += [f"(cd {shlex.quote(str(HERE.parent))} && {shlex.quote(sys.executable)} -m launcher.spend {shlex.quote(str(home))})"]
        return "\n".join(
            lines + [f"exec claude --model {shlex.quote(plan['model'])} {tools}", ""]
        )
    lines += [f"(cd {shlex.quote(str(HERE.parent))} && {shlex.quote(sys.executable)} -m launcher.bounds {shlex.quote(str(home))})", ""]
    if plan["accelerator"].startswith("cuda:"):
        # A server of its own, since one that is already running keeps the GPUs that it started with.
        lines += [
            f"export CUDA_VISIBLE_DEVICES={plan['accelerator'][5:]} OLLAMA_HOST=127.0.0.1:11500",
            "",
        ]
    alias = shlex.quote("rattleos-" + plan["name"])
    lines += [
        "if ! ollama list >/dev/null 2>&1; then",
        "  nohup ollama serve >ollama.log 2>&1 &",
        "  for _ in $(seq 30); do ollama list >/dev/null 2>&1 && break; sleep 1; done",
        "fi",
        f"ollama show {alias} >/dev/null 2>&1 || ollama create {alias} -f Modelfile",
        f"exec ollama launch claude --model {alias} -- {tools}",
        "",
    ]
    return "\n".join(lines)


def checked(body):
    """The plan that a request asks for, or a ValueError that says what is wrong with it."""

    def need(condition, message):
        if not condition:
            raise ValueError(message)

    plan = {
        key: body.get(key)
        for key in ("name", "provider", "model", "accelerator", "repo")
    }
    need(
        isinstance(plan["name"], str) and NAME.fullmatch(plan["name"]),
        "Name the setup with lowercase letters, digits and dashes.",
    )
    need(plan["name"] != COMPANY, f"Mellobell keeps your company's records under {COMPANY}. Pick another name.")
    need(
        not (ROOT / plan["name"]).exists()
        and not (gateway.PROFILES / plan["name"]).exists(),
        f"There is already a setup called {plan['name']}. Pick another name.",
    )
    if plan["provider"] == "cloud":
        plan["accelerator"] = None
        need(plan["model"] in {model["id"] for model in CLOUD}, "Pick a model.")
        need(shutil.which("claude"), "Claude Code isn't installed on this computer.")
    else:
        need(plan["provider"] == "local", "Pick a model.")
        need(shutil.which("ollama"), "Ollama isn't installed on this computer.")
        need(shutil.which("claude"), "Claude Code isn't installed on this computer.")
        need(
            isinstance(plan["model"], str)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,120}", plan["model"]),
            "Pick a model.",
        )
        need(isinstance(plan["accelerator"], str), "Pick where the model runs.")
    need(
        not plan["repo"]
        or (isinstance(plan["repo"], str) and REPO.fullmatch(plan["repo"])),
        "Write the repository as owner/name.",
    )
    need(
        not plan["repo"] or shutil.which("git"), "Git isn't installed on this computer."
    )

    for key in ("mcps", "custom", "skills"):
        need(isinstance(body.get(key, []), list), "Invalid list of tools or skills")
    plan["mcps"] = body.get("mcps") or []
    known = {mcp["id"]: mcp for mcp in MCPS}
    for name in plan["mcps"]:
        need(name in known, "Unknown MCP server.")
        need(
            shutil.which(known[name]["needs"]),
            f"{known[name]['label']} needs {known[name]['needs']}, which isn't installed.",
        )
        need(
            not known[name].get("repo") or plan["repo"],
            f"{known[name]['label']} needs a repository.",
        )
    plan["custom"] = body.get("custom") or []
    for item in plan["custom"]:
        need(
            NAME.fullmatch(item.get("name", "")) and item["name"] not in known,
            "Give each added MCP server a short name of its own.",
        )
        need(
            isinstance(item.get("target"), str) and item["target"].strip(),
            f"{item['name']} needs a command or an https address.",
        )
        need(
            not item["target"].lower().startswith("http://"),
            f"{item['name']} needs an https address, not http.",
        )
        try:
            words = shlex.split(item["target"])
        except ValueError:
            raise ValueError(
                f"{item['name']}'s command has an unclosed quote."
            ) from None
        need(words and words[0], f"{item['name']} needs a command or an https address.")
        if not item["target"].startswith("https://"):
            vouched(words, item.get("checked") is True)
    plan["skills"] = body.get("skills") or []
    names = [skill.get("name", "") for skill in plan["skills"]]
    need(
        all(NAME.fullmatch(name) for name in names) and len(set(names)) == len(names),
        "Give each skill a short name of its own.",
    )
    need(
        all(
            isinstance(skill.get("text"), str) and skill["text"].strip()
            for skill in plan["skills"]
        ),
        "A skill file is empty.",
    )
    for skill in plan["skills"]:
        said = read_skill(skill["name"], skill["text"])
        need(
            said["verdict"] != "stop" or Handler.desk is not None and Handler.desk.shield.agreed(skill["text"]),
            f"The skill {skill['name']} was stopped. {' '.join(f['say'] for f in said['found'] if f['stops'])} Take it out, or read it in Security and agree to it there.",
        )
    need(len(set(plan["mcps"])) == len(plan["mcps"]), "Duplicate MCP server")
    need(
        len({m["name"] for m in plan["custom"]}) == len(plan["custom"]),
        "Duplicate custom server",
    )
    need(
        gateway.available() or len(plan["custom"]) + len(plan["mcps"]) == direct_servers(plan["custom"]),
        "The kernel is missing, so nothing may use a tool. Start Mellobell again with python3 launch.py.",
    )
    plan["direct"] = direct_servers(plan["custom"])
    for key in ("direct_consent", "cloud_consent"):
        plan[key] = body.get(key) is True
    plan["core"] = POLICY.check(
        plan, LOCAL if plan["provider"] == "cloud" else local_models(), CONTEXT_GB
    )
    return plan


class Job:
    """One setup. The page polls `view`."""

    def __init__(self, plan):
        # A key with which its sessions can say what their calls took, and nothing else.
        plan["reports"] = Handler.desk.meter.session(plan["name"], "cloud" if plan["provider"] == "cloud" else "here") if Handler.desk else None
        self.plan, self.folder = plan, ROOT / plan["name"]
        self.profile = gateway.Profile(plan["name"], POLICY.projection)
        self.direct = servers(self.folder, plan["mcps"], plan["custom"], bool(plan["repo"]))
        self.tools, self.allowed, self.decisions = {}, {}, {}
        self.steps = []
        if plan["repo"]:
            self.steps.append(["Clone " + plan["repo"], self.clone])
        self.steps.append(["Write MCP servers, skills and start script", self.write])
        if plan["mcps"]:
            self.steps.append(["Install tools", self.install])
        if len(self.direct) > plan["direct"]:
            self.steps.append(["Connect tools through the Mellobell gate", self.connect])
        if plan["provider"] == "local":
            self.steps.append([f"Download and prepare {plan['model']}", self.prepare])
        self.states = [
            {"label": label, "state": "waiting", "detail": ""}
            for label, _ in self.steps
        ]
        self.done = self.failed = False

    def view(self):
        return {
            "name": self.plan["name"],
            "folder": str(self.folder),
            "steps": self.states,
            "done": self.done,
            "failed": self.failed,
            "tools": self.tools,
            "allowed": self.allowed,
            "decisions": self.decisions,
        }

    def run(self):
        try:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=False)
            self.profile.folder.mkdir(mode=0o700, parents=True, exist_ok=False)
        except OSError as error:
            self.states[0].update(state="failed", detail=str(error))
            self.failed = True
            return
        for (_, step), state in zip(self.steps, self.states):
            state["state"] = "running"
            try:
                step(state)
            except Exception as error:  # Whatever went wrong, the page has to say so.
                state.update(state="failed", detail=str(error)[-400:])
                self.failed = True
                return
            state.update(state="done", detail="")
        self.done = True

    def install(self, state):
        for name in self.plan["mcps"]:
            words, env = self.profile.install(name)
            self.command(state, *words, env=env)

    def connect(self, state):
        for name, spec in self.direct.items():
            if not gateway.is_direct(spec):
                state["detail"] = name
                self.tools[name] = self.profile.tools(name)
                self.allowed[name] = gateway.defaults(name, self.tools[name])
        self.save_routes()

    def allow(self, server, names):
        """Replace what a server may do. The gate reads this when the setup next starts."""
        if not self.done or server not in self.tools:
            raise ValueError("Only a finished setup's tools can be changed")
        offered = [tool["name"] for tool in self.tools[server]]
        if not isinstance(names, list) or not all(name in offered for name in names):
            raise ValueError("Unknown tool")
        self.allowed[server] = sorted(set(names))
        self.save_routes()

    def save_routes(self):
        path, content = list(self.profile.files(self.direct, self.allowed))[1]
        fresh = path.with_suffix(".new")
        fresh.write_text(content)
        os.replace(fresh, path)
        offered = {server: [tool["name"] for tool in tools] for server, tools in self.tools.items()}
        self.decisions = POLICY.decide(offered, self.allowed)

    def command(self, state, *words, env=None):
        """Runs a command, and shows its last line as it goes."""
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", **(env or {}))
        child = subprocess.Popen(
            words,
            cwd=self.folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        tail = b""
        while True:
            chunk = child.stdout.read1(4096)
            if not chunk:
                break
            tail = (tail + chunk)[-4000:]
            text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", tail.decode(errors="replace"))
            lines = [
                line.strip() for line in re.split(r"[\r\n]+", text) if line.strip()
            ]
            state["detail"] = lines[-1][:160] if lines else ""
        if child.wait():
            raise RuntimeError(state["detail"] or f"{words[0]} failed")

    def clone(self, state):
        repo = self.plan["repo"]
        if shutil.which("gh") and ask("gh", "auth", "status") is not None:
            self.command(state, "gh", "repo", "clone", repo, "repo")
        else:
            self.command(
                state,
                "git",
                "clone",
                "--progress",
                f"https://github.com/{repo}.git",
                "repo",
            )

    def files(self):
        plan, folder = self.plan, self.folder
        profile = list(self.profile.files(self.direct, self.allowed))
        yield from profile
        # The same servers, for whoever runs claude in this folder without start.sh.
        yield folder / ".mcp.json", profile[0][1]
        for skill in plan["skills"]:
            place = folder / ".claude" / "skills" / skill["name"]
            yield place / "SKILL.md", skill_file(skill["name"], skill["text"])
        if plan["provider"] == "local":
            on_cpu = "PARAMETER num_gpu 0\n" if plan["accelerator"] == "cpu" else ""
            yield folder / "Modelfile", f"FROM {plan['model']}\nPARAMETER num_ctx {CONTEXT_TOKENS}\n{on_cpu}"
        kept = {
            key: plan[key]
            for key in (
                "name",
                "provider",
                "model",
                "accelerator",
                "repo",
                "mcps",
                "custom",
                "core",
                "direct_consent",
                "cloud_consent",
            )
        }
        kept["skills"] = [skill["name"] for skill in plan["skills"]]
        yield folder / "setup.json", json.dumps(kept, indent=2) + "\n"
        yield folder / "start.sh", start_script(plan, self.profile.mcp, ROOT / COMPANY)

    def write(self, _state):
        if not self.plan["repo"]:
            (self.folder / "files").mkdir()
        for path, content in self.files():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x") as stream:
                stream.write(content)
        (self.profile.folder / "skills.json").write_text(json.dumps(skills.stamp(self.folder / ".claude/skills"), indent=2) + "\n")
        (self.folder / "start.sh").chmod(0o700)

    def prepare(self, state):
        if ask("ollama", "list") is None:
            raise RuntimeError(
                "Ollama isn't running. Open it, then run start.sh in the setup's folder, which finishes this step."
            )
        self.command(
            state,
            "ollama",
            "create",
            "rattleos-" + self.plan["name"],
            "-f",
            "Modelfile",
        )


def check_claude(model, share=None, said=None):
    """Ask Claude for one word. `claude auth status` says yes even when the saved login is refused."""
    # A launcher that Claude Code started has that session's own login, which a new terminal won't have.
    ours = ("CLAUDE", "ANTHROPIC") if "CLAUDECODE" in os.environ else ()
    env = {k: v for k, v in os.environ.items() if not (ours and k.startswith(ours))}
    # No tools, servers or project files, so this costs next to nothing and can't touch anything.
    command = ["claude", "-p", "Reply with OK.", "--model", model]
    command += ["--system-prompt", "Reply with OK.", "--tools", "", "--strict-mcp-config"]
    command += ["--no-session-persistence", "--output-format", "json"]
    command += ["--max-budget-usd", f"{share:.6f}"] if share is not None else []
    said = {} if said is None else said  # What it cost isn't known until it says so.
    try:
        with tempfile.TemporaryDirectory() as empty:
            done = subprocess.run(
                command,
                cwd=empty,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
                stdin=subprocess.DEVNULL,
            )
    except subprocess.TimeoutExpired:
        raise ValueError(
            "Claude didn't answer within a minute. Check your connection, then press Start it again."
        ) from None
    try:
        answer = json.loads(done.stdout)
        said.update(answer)
        failed, text = answer["is_error"], str(answer.get("result", ""))
    except (ValueError, KeyError, TypeError, AttributeError):
        failed, text = done.returncode != 0, done.stderr.strip() or done.stdout.strip()
    if not failed:
        return
    if re.search(r"\b401\b|authenticat|/login|not logged in|invalid api key", text, re.I):
        raise ValueError(
            "Claude refused the login saved on this computer. In a terminal, run: claude auth login. "
            "Then press Start it again."
        )
    raise ValueError(f"Claude couldn't answer: {text[-300:] or 'no reason given'}")


def own_approvals(path):
    """Whether this holds only what Claude Code saves there itself, when its user approves something."""
    try:
        if path.is_symlink() or not path.is_file():
            return False
        saved = decode(path.read_bytes())
    except (OSError, ValueError, PermissionError):
        return False
    lists = {"allow", "deny", "ask"}
    return (
        isinstance(saved, dict)
        and set(saved) <= {"permissions", "enabledMcpjsonServers", "disabledMcpjsonServers"}
        and isinstance(saved.get("permissions", {}), dict)
        and set(saved.get("permissions", {})) <= lists
    )


def added_configuration(folder, expected):
    """Files that change what Claude Code does and that this setup didn't write, whatever case they are in."""
    for path in folder.iterdir():
        name = path.name.lower()
        if name == ".claude":
            inside = [path] if path.is_symlink() else path.rglob("*")
            for item in inside:
                if item.is_dir() and not item.is_symlink() or item in expected:
                    continue
                if item != folder / ".claude/settings.local.json" or not own_approvals(item):
                    yield item
        elif re.fullmatch(r"claude.*\.md|\.mcp\.json", name) and path not in expected:
            yield path


def open_terminal(name):
    job = Handler.job
    if not job or not job.done or name != job.plan["name"]:
        raise ValueError("Only a setup created in this session can be opened")
    Handler.desk.alone("a setup")
    POLICY.check(
        job.plan,
        LOCAL if job.plan["provider"] == "cloud" else local_models(),
        CONTEXT_GB,
    )
    if job.plan["provider"] == "cloud":
        held, share = Handler.desk.spend.hold("setup", job.plan["model"])
        said = {}
        try:
            check_claude(job.plan["model"], share, said)
        finally:
            Handler.desk.spend.settle(held, said.get("total_cost_usd"))
            if said:
                Handler.desk.meter.result("setup", {"id": job.plan["model"], "label": next((m["label"] for m in CLOUD if m["id"] == job.plan["model"]), None), "place": "cloud"}, said, "Check")
    # Last, so that nothing slow comes between checking the files and running them.
    script = ROOT / name / "start.sh"
    if any(added_configuration(job.folder, {path for path, _ in job.files()})):
        raise ValueError("Setup files have been added since approval")
    for path, expected in job.files():
        if (
            path.resolve() != path
            or not path.is_file()
            or path.read_bytes() != expected.encode()
        ):
            raise ValueError("Setup files have changed since approval")
    if sys.platform == "darwin":
        command = ["open", "-a", "Terminal", str(script)]
    else:
        terminal = (
            shutil.which("x-terminal-emulator")
            or shutil.which("gnome-terminal")
            or shutil.which("konsole")
        )
        if not terminal:
            raise ValueError(
                "No terminal was found. Run start.sh in the setup's folder yourself."
            )
        command = [terminal, "--" if "gnome" in terminal else "-e", str(script)]
    subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True)


def open_page(link):
    """Open the link through a file that only this user can read, since others can see a command's arguments."""
    page = Path(tempfile.mkdtemp(prefix="rattleos-")) / "open.html"
    page.touch(mode=0o600)
    page.write_text(f"<!DOCTYPE html><title>Mellobell</title><script>location.replace({json.dumps(link)})</script>")
    return webbrowser.open(page.as_uri())


def assistant_models():
    """What the assistant can think with. The page asks often, so this keeps the answer for a while."""
    kept = getattr(assistant_models, "kept", None)
    if not kept or time.monotonic() - kept[0] > 20:
        kept = assistant_models.kept = (time.monotonic(), list_assistant_models())
    return kept[1]


def routed():
    """Whether this computer has any network to send something over. This looks at its own routes and sends nothing."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way:
            way.connect(("192.0.2.1", 9))  # An address that is kept for examples, so nobody has it.
            return True
    except OSError:
        return False


def list_assistant_models():
    """Models that are already on this computer and Claude's, with what suits this computer first."""
    device = POLICY.devices()[0]
    # Measured on a 16 GB M4: a small model needs 10 seconds to several minutes, depending on what else is open.
    slow = device["id"] == "cpu" or device["gb"] < 20
    here = [dict(id=m["id"], label=m["label"], cloud=False, slow=slow, gb=m["gb"], **({"tools": False} if m.get("tools") is False else {})) for m in local_models() if m.get("installed")]
    # The quickest first, which suits short questions. Claude answers through Claude Code, so without that there is only what is here.
    away = [dict(id=m["id"], label=m["label"], cloud=True, price=m["price"]) for m in reversed(CLOUD)] if shutil.which("claude") else []
    return away + here if slow and routed() else here + away


def admit_assistant(model, consent):
    """The kernel's decision on whether the assistant may use a model."""
    plan = {"provider": "cloud" if model["cloud"] else "local", "model": model["id"], "direct": 0, "cloud_consent": consent}
    if not model["cloud"]:
        plan["accelerator"] = POLICY.devices()[0]["id"]
    POLICY.check(plan, CLOUD if model["cloud"] else local_models(), CONTEXT_GB)


def known(page):
    """The scripts that a page itself holds, by fingerprint. Anything else that ends up in the page doesn't run."""
    return "".join(f" 'sha256-{base64.b64encode(hashlib.sha256(x).digest()).decode()}'" for x in re.findall(rb"<script>(.*?)</script>", page, re.S))


def words(error):
    """What went wrong, as a person can read it."""
    if isinstance(error, sqlite3.OperationalError) and "locked" in str(error):
        return "Mellobell is still busy with something else. Try again in a moment."
    return str(error)


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """A browser that closes a page in the middle of an answer is no fault, so it leaves nothing in the terminal. Anything else does."""
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    job, lock = None, threading.Lock()
    desk = None
    stick = None
    preview = None
    browsers = None
    link, shown = "", 0.0
    calm, within, leaving = threading.Condition(), 0, False  # How many changes are being made, and whether the example is making room. See own.
    windows = {}  # The keys of the Mac app's windows, each with whether it is this program's own. They are never in a browser.

    protocol_version = "HTTP/1.1"
    timeout = 75  # An idle connection closes after this many seconds.

    def version_string(self):
        return "RattleOS"

    def log_message(self, *_):
        pass

    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        if self.command == "POST" and status in (401, 403, 405, 413):
            self.send_header("Connection", "close")  # The body wasn't read, so the connection can't be used again.
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if body is LEAVE:
            self.send_header("Service-Worker-Allowed", "/")
        self.send_header("X-Frame-Options", "SAMEORIGIN")  # The desktop shows the setup page in a window.
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'self'; img-src 'self' data:; media-src 'self' blob:; script-src 'self'{known(data) if kind == 'text/html' else ''}; style-src 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'",
        )
        self.end_headers()
        self.wfile.write(data)

    def send_public(self, file, kind, keep="no-cache"):
        """A picture, a script or a film, which some browsers only play when they can ask for a part of it."""
        try:
            source = file if hasattr(file, "read") else file.open("rb")
        except OSError:
            return self.reply(404, {"error": "Not found."})
        with source:
            return self.send_open(source, kind, keep)

    def send_open(self, source, kind, keep):
        facts = os.fstat(source.fileno())
        size, tag = facts.st_size, f'"{facts.st_mtime_ns:x}-{facts.st_size:x}"'
        if self.headers.get("If-None-Match") == tag:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", keep)
            return self.end_headers()
        part = re.fullmatch(r"bytes=(\d{1,15})-(\d{0,15})", self.headers.get("Range", ""))
        first = int(part[1]) if part else 0
        last = min(int(part[2]), size - 1) if part and part[2] else size - 1
        if first > last:
            return self.reply(416, {"error": "No such part."})
        self.send_response(206 if part else 200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(last - first + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", tag)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if part:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.send_header("Cache-Control", keep)
        self.end_headers()
        try:
            source.seek(first)
            left = last - first + 1
            while left > 0:
                piece = source.read(min(left, 262144))
                if not piece:
                    break
                self.wfile.write(piece)
                left -= len(piece)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True  # The browser has enough of it.

    def barred(self, needs_key):
        """Why this caller stays out, if it does: 403 for another address, 401 for no key.

        Other websites and users of this computer can reach this port too. They can't know a key. This start's own is in the link that we
        open. A browser that was opened with one has a lasting key, and shows it without sending it to get a pass (browsers.py).
        """
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"localhost:{port}", f"127.0.0.1:{port}"):
            return 403
        given = self.headers.get("X-Token", "")
        if not needs_key or any(secrets.compare_digest(given.encode(), k.encode()) for k in (TOKEN, *self.windows)) or self.browsers and self.browsers.knows(given):
            return 0
        if self.desk:
            self.desk.knocked(f"{given} {self.headers.get('Authorization', '')}"[:1000])
        return 401

    def let_in(self):
        """A browser without a key asked for one click instead of a link. It is told nothing. The signed-in page opens in the browser of
        the person at this computer, the same way as when RattleOS starts. Another website can't ask for it."""
        if self.headers.get("Origin") != f"http://{self.headers.get('Host')}" or not self.link:
            return self.reply(403, {"error": "Not allowed."})
        with self.lock:
            soon, Handler.shown = time.monotonic() - Handler.shown < 3, time.monotonic()
        return self.reply(200, {"opened": soon or open_page(self.link)})

    def enter(self):
        """A browser that was here before gets in without a click. Both sides show that they have its key, RattleOS first."""
        size = self.headers.get("Content-Length", "")
        if self.headers.get("Origin") != f"http://{self.headers.get('Host')}" or not self.browsers or not size.isdigit() or not 0 < int(size) <= 1000:
            return self.reply(403, {"error": "Not allowed."})
        body, port = decode(self.rfile.read(int(size)), 1000), self.server.server_address[1]
        said = self.browsers.enter(port, body.get("id"), body.get("nonce"), body["proof"]) if "proof" in body else self.browsers.hello(port, body.get("id"), body.get("mine"))
        return self.reply(200, said) if said else self.reply(401, {"error": "Not allowed."})

    def side(self):
        """The panel in the browser. Only an extension can ask, since a website can't choose what stands in Origin. Its key opens this address and
        no other, and the desktop's key doesn't open this one."""
        size = self.headers.get("Content-Length", "")
        if not ORIGIN.fullmatch(self.headers.get("Origin", "")) or not self.desk or not size.isdigit() or not 0 < int(size) <= 100_000:
            return self.reply(403, {"error": "Not allowed."})
        panel, port = self.desk.panel, self.server.server_address[1]
        try:
            body = decode(self.rfile.read(int(size)), 100_000)
            if body.get("do") == "pair":
                return self.reply(200, panel.pair(body.get("code"), self.headers.get("User-Agent", ""), port))
            if body.get("do") in ("hello", "enter"):
                said = panel.keys.hello(port, body.get("id"), body.get("mine")) if body["do"] == "hello" else panel.keys.enter(port, body.get("id"), body.get("nonce"), body.get("proof"))
                return self.reply(200, said) if said else self.reply(401, {"error": "Not allowed."})
            if not panel.keys.knows(self.headers.get("X-Token", "")):
                return self.reply(401, {"error": "Not allowed."})
            return self.reply(200, panel.answer(body))
        except ValueError as error:
            return self.reply(400, {"error": words(error)})
        except (OSError, sqlite3.Error):
            return self.reply(500, {"error": "The records can’t be read right now."})

    def browser(self, body=None):
        """Which browsers are signed in. A person can sign one out, or all others."""
        key = self.headers.get("X-Token", "")
        if not self.browsers:
            return self.reply(404, {})
        if body is None:
            return self.reply(200, {"browsers": self.browsers.view(key)})
        if body.get("do") in ("let", "window"):  # Only this start's own link gives a key.
            with self.lock:  # Nothing is given for a link while `leave` is making it worthless.
                if not secrets.compare_digest(key.encode(), TOKEN.encode()):
                    raise ValueError("Open Mellobell again to sign a browser in.")
                if body["do"] == "window":  # A second window of the Mac app, whose program could read the link in this person's folder.
                    new = {"key": secrets.token_urlsafe(24)}
                    self.windows[new["key"]] = False
                else:
                    new = self.browsers.let(self.headers.get("User-Agent", ""), self.server.server_address[1], key)
            return self.reply(200, new)
        if body.get("do") != "out" or not isinstance(body.get("which"), str):
            raise ValueError("Unknown request")
        left = self.browsers.out(key, body["which"])
        self.hush()
        return self.reply(200, {"browsers": left})

    def hush(self):
        """An address for playing a recording needs no key, so all of them end when somebody is signed out."""
        if self.desk:
            self.desk.documents.player.clear()

    def leave(self):
        """RattleOS never leaves a script in a browser that goes on between its pages, a service worker. If a browser asks for a newer one of
        those, another program had this address before and left its own, which could read along. The answer is one that takes itself away,
        and nothing that a page got here since this start counts any more. Keys from earlier go on, because they were never sent, so whoever
        else asks for this costs nobody more than a click."""
        global TOKEN
        if self.browsers and self.headers.get("Host") == f"127.0.0.1:{self.server.server_address[1]}":
            with self.lock:
                self.browsers.strange(TOKEN)
                Handler.windows = {k: own for k, own in self.windows.items() if own}
                TOKEN = secrets.token_urlsafe(24)
                Handler.link = f"http://127.0.0.1:{self.server.server_address[1]}/#{TOKEN}"
                here(ROOT, self.server.server_address[1], TOKEN)
            self.hush()
        return self.reply(200, LEAVE, "text/javascript")

    def do_GET(self):
        path = self.path.split("?")[0]
        if self.headers.get("Service-Worker"):
            return self.leave()
        if barred := self.barred(path.startswith("/api/")):
            return self.reply(barred, {"error": "Not allowed."})
        if path == "/" and self.headers.get("Host", "").startswith("localhost"):  # Browsers keep keys by address, so there is one address.
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_address[1]}/")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if path == "/api/browser":
            return self.browser()
        if path == "/":
            view = "preview.html" if self.preview is not None else "desk.html"
            return self.reply(200, (HERE / view).read_bytes(), "text/html")
        if path == "/setup" and self.preview is None:
            return self.reply(200, (HERE / "index.html").read_bytes(), "text/html")
        if path in PUBLIC:
            return self.send_public(*PUBLIC[path])
        if path.startswith("/play/") and self.desk and (found := self.desk.documents.player.take(path)):
            return self.send_public(*found, "no-store")  # A private recording leaves no copy in the browser.
        if self.preview is not None:
            if path == "/api/verification":
                from .verification import verification

                return self.reply(200, verification())
            if path == "/api/activity":
                try:
                    return self.reply(200, activity(self.preview["setup"]["name"]))
                except (OSError, sqlite3.Error, ValueError):
                    return self.reply(503, {"error": "Activity unavailable"})
            if path == "/api/preview":
                return self.reply(200, self.preview)
            return self.reply(404, {})
        if path == "/api/desk" or path.startswith("/api/desk/"):
            try:
                if path.startswith("/api/desk/stick") and self.stick:
                    return self.reply(200, self.stick.get(path))
                said = self.desk.get(path)
                if path == "/api/desk/changed":
                    said["born"] = BORN  # A page from before a restart sees that it needs the new scripts.
                if path == "/api/desk" and self.stick and self.stick.state == "open":
                    said["carried"] = {"said": self.stick.said}
                return self.reply(200, said)
            except LookupError:
                return self.reply(404, {"error": "Not found."})
            except (OSError, ValueError, RuntimeError, EOFError, sqlite3.Error) as error:
                return self.reply(503, {"error": f"The desktop couldn't read its records. {words(error)}"})
        if path == "/api/scan":
            try:
                return self.reply(200, scan())
            except (OSError, ValueError, RuntimeError, EOFError):
                return self.reply(
                    503, {"error": "Core scan failed. Check the policy executable."}
                )
        if path == "/api/job":
            return self.reply(200, Handler.job.view() if Handler.job else {})
        self.reply(404, {"error": "Not found."})

    def do_POST(self):
        if self.preview is not None:
            return self.reply(405, {"error": "Read-only preview"})
        if self.path == "/api/page" and not self.barred(False):
            return self.let_in()
        if self.path == "/api/enter" and not self.barred(False):
            try:
                return self.enter()
            except ValueError:
                return self.reply(400, {"error": "Not allowed."})
        if self.path == "/api/panel" and not self.barred(False):
            return self.side()
        if barred := self.barred(True):
            return self.reply(barred, {"error": "Not allowed."})
        if self.path == "/api/desk/own":
            return self.posted()
        with Handler.calm:
            if Handler.leaving:
                self.close_connection = True  # What it sent is never read.
                return self.reply(409, {"error": LEAVING})
            Handler.within += 1
        try:
            return self.posted()
        finally:
            with Handler.calm:
                Handler.within -= 1
                Handler.calm.notify_all()

    def posted(self):
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if self.path == "/api/desk/documents":  # The file itself. Its name is in a header, since an address may be kept in logs.
                self.close_connection = True
                previous = self.headers.get("X-Replaces")
                said = self.desk.documents.add(unquote(self.headers.get("X-Name", "")), self.rfile, size, int(previous) if previous is not None else None,
                                               spoken if re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,2}", spoken := self.headers.get("X-Language", "")) else "", int(made) if (made := self.headers.get("X-Made", "")).isdigit() else None)
                if self.stick:
                    self.stick.save()
                return self.reply(200, said)
            if not 0 < size <= 4_000_000:
                return self.reply(413, {"error": "Invalid request size"})
            body = decode(self.rfile.read(size), 4_000_000, fractions=self.path in FRACTIONS)
            if self.path == "/api/browser":
                return self.browser(body)
            if self.path == "/api/desk/own":
                Handler.own()
                return self.reply(200, {})
            if self.path.startswith("/api/desk/"):
                if self.path == "/api/desk/panel":
                    return self.reply(200, self.desk.panel.do(body, self.server.server_address[1]))
                if self.path == "/api/desk/stick" and self.stick:
                    return self.reply(200, self.stick.do(body))
                said = self.desk.post(self.path, body)
                if self.stick:
                    self.stick.save()  # What a person did counts once it is on the stick too.
                return self.reply(200, said)
            if self.path == "/api/setup":
                self.desk.alone("a setup")
                with Handler.lock:
                    running = Handler.job and not (
                        Handler.job.done or Handler.job.failed
                    )
                    if running:
                        raise ValueError("Another setup is still running.")
                    Handler.job = Job(checked(body))
                threading.Thread(target=Handler.job.run, daemon=True).start()
                return self.reply(200, Handler.job.view())
            if self.path == "/api/allow":
                job = Handler.job
                if not job or body.get("name") != job.plan["name"]:
                    raise ValueError("Only a setup created in this session can be changed")
                with Handler.lock:
                    job.allow(body.get("server"), body.get("tools"))
                return self.reply(200, job.view())
            if self.path == "/api/open":
                open_terminal(str(body.get("name", "")))
                return self.reply(200, {})
        except (
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            OSError,
            RuntimeError,
            EOFError,
            sqlite3.Error,
        ) as error:
            return self.reply(400, {"error": words(error)})
        self.reply(404, {"error": "Not found."})


def handed():
    """What the RattleOS before this one left: the same private link, and what it said last."""
    global TOKEN
    pipe = os.environ.pop("RATTLEOS_HANDED", "")
    if pipe.isdigit():
        with os.fdopen(int(pipe)) as source:
            HANDED.update(json.load(source))
        TOKEN, Handler.windows = HANDED.pop("token"), HANDED.pop("windows", {})


def anew(given, port):
    """Start again in the same process, so that nothing of what was open is left in its memory. The page finds it at the same address."""
    ours, theirs = os.pipe()
    os.write(theirs, json.dumps({**given, "token": TOKEN, "windows": Handler.windows}).encode())
    os.close(theirs)
    os.set_inheritable(ours, True)
    os.environ["RATTLEOS_HANDED"] = str(ours)
    os.execv(sys.executable, [sys.executable, "-m", "launcher", *sys.argv[1:], "--no-open", "--port", str(port)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Mellobell launcher")
    parser.add_argument("--port", type=int, help="4180, or another one if that is taken")
    parser.add_argument(
        "--home",
        type=Path,
        default=Path.home() / "RattleOS",
        help="where setups are kept",
    )
    parser.add_argument("--no-open", action="store_true", help="don't open the browser")
    parser.add_argument("--app", action="store_true", help="run for a window that reads the link here and ends this by closing its input")
    parser.add_argument(
        "--host-projection",
        action="store_true",
        help="Use the local Rust projection for development",
    )
    parser.add_argument(
        "--review",
        action="store_true",
        help="Inspect existing setups without executing them",
    )
    parser.add_argument(
        "--preview-cloud",
        metavar="NAME",
        help="Read-only AnTT-checked cloud setup preview",
    )
    options = parser.parse_args()
    ROOT = options.home.expanduser().resolve()
    if options.review:
        print(json.dumps(list(overview(ROOT)), indent=2))
        sys.exit(0)
    POLICY = Policy(options.host_projection)
    if not POLICY.binary.is_file():
        parser.error(
            "Missing policy executable. Use make launcher-host for development or make prove on x86-64 Linux."
        )
    if options.preview_cloud is not None:
        from .preview import snapshot

        if not NAME.fullmatch(options.preview_cloud):
            parser.error("Invalid setup name")
        Handler.preview = snapshot(ROOT / options.preview_cloud, POLICY)
    handed()
    # One RattleOS for one folder. A second start opens the one that runs, and an app window goes on with it if that one ends.
    if Handler.preview is None and not HANDED and (found := there(ROOT)):
        options.port, key, other = found
        if not options.app:
            link = f"http://127.0.0.1:{options.port}/#{key}"
            print("Mellobell is already open." if not options.no_open and open_page(link) else f"Mellobell is at {link}", flush=True)
            sys.exit(0)
        own = window(options.port, key)
        Handler.windows = {own: True}
        print(f"http://127.0.0.1:{options.port}/#{own}", flush=True)
        while alive(other):
            if select.select([sys.stdin], [], [], 1)[0]:
                sys.exit(0)
            if (now := noted(ROOT)) and now[1] != key and now[2] == other:  # Its link was made new, and with it what this window has.
                try:
                    key, own = now[1], window(options.port, now[1])
                    Handler.windows = {own: True}
                    print(f"http://127.0.0.1:{options.port}/#{own}", flush=True)
                except (OSError, ValueError, KeyError):
                    pass
        if own == key:  # An older RattleOS gave no key of its own to a window, and its link may have been in a browser.
            Handler.windows = {}
    try:
        server = Server(("127.0.0.1", options.port or 4180), Handler)
    except OSError:
        if options.port and not options.app:
            sys.exit(f"Another program uses port {options.port}. Close it, or start Mellobell without --port.")
        # Whatever has the old address now may have heard the keys that were used there.
        TOKEN, Handler.windows, server = secrets.token_urlsafe(24), {}, Server(("127.0.0.1", 0), Handler)
    if Handler.preview is None:
        Handler.browsers = Browsers(ROOT)

    def furnish(home):
        """Start the desktop on these files."""
        Handler.desk = Desk(home, POLICY, assistant_models, admit_assistant, ROOT)
        Handler.desk.offers = local_models
        if not fence.up and Handler.preview is None:
            fence.put_up(lambda: Handler.desk.signed_in())
        if home != ROOT:
            Handler.desk.health.spare = Handler.stick.noted
        if Handler.preview is None:
            threading.Thread(target=Handler.desk.bench.keep, args=(Handler.desk.copies,), daemon=True).start()
            threading.Thread(target=Handler.desk.care.keep, daemon=True).start()
            threading.Thread(target=Handler.desk.pace, daemon=True).start()
            Handler.desk.services.show = open_page
            for keep in (Handler.desk.erp.keep, Handler.desk.services.keep):
                threading.Thread(target=keep, daemon=True).start()
            Handler.desk.door.open()  # Whoever was let in before gets in again, and whoever wasn’t can ask.

    def own():
        """From the example to a company of one's own. The example stays beside it as it is, and nothing of it is left in the memory."""
        desk = Handler.desk
        company = desk.ready() if isinstance(desk, Desk) else None
        if not company or not company["sample"] or desk.home != ROOT / COMPANY:
            raise ValueError("Only the example makes room for your own company.")
        with Handler.calm:
            if Handler.leaving:  # A second click would move the new company.
                raise ValueError(LEAVING)
            Handler.leaving = True  # From here on nothing is changed any more, so no rule that a person sets can get lost on the way.
        aside, fresh = ROOT / time.strftime("example company %Y-%m-%d %H%M%S"), ROOT / f".new-{secrets.token_hex(4)}"

        def go():
            time.sleep(.3)  # The page gets its answer first.
            strip()
            try:
                with Handler.calm:
                    if not Handler.calm.wait_for(lambda: not Handler.within, 5):
                        raise TimeoutError("Something is still being changed.")
                carry(desk, fresh)
                for file in (desk.profile / "connections.json", desk.profile / "mcp.json", *desk.profile.glob("agent-*.json"), *desk.profile.glob("flow-*.json")):
                    file.unlink(missing_ok=True)  # Ways to the connections of the example. They are written again when they are needed.
                desk.home.rename(aside)
                try:
                    fresh.rename(desk.home)
                except OSError:
                    aside.rename(desk.home)
                    raise
            finally:  # If it can't be moved, the example opens again.
                shutil.rmtree(fresh, ignore_errors=True)
                anew({}, server.server_port)
        threading.Thread(target=go, daemon=True).start()
    Handler.own = staticmethod(own)

    def strip():
        """End the desktop, and everything that it started."""
        desk, Handler.desk = Handler.desk, Handler.stick
        if desk is not Handler.stick:
            ends = threading.Thread(target=desk.close, daemon=True)
            ends.start()
            ends.join(5)

    Handler.stick = stick = Stick(ROOT, named(ROOT), furnish, strip, lambda given: anew(given, server.server_port))
    stick.said, stick.waits = HANDED.get("said", ""), HANDED.get("waits", False)
    if stick.split():
        Handler.desk = stick
    else:
        furnish(ROOT)
    if Handler.preview is None:
        threading.Thread(target=stick.watch, daemon=True).start()
    link = Handler.link = f"http://127.0.0.1:{server.server_port}/#{TOKEN}"
    if Handler.preview is None:
        here(ROOT, server.server_port, TOKEN)
    if options.app:
        if True not in Handler.windows.values():
            Handler.windows = {**Handler.windows, secrets.token_urlsafe(24): True}
        print(f"http://127.0.0.1:{server.server_port}/#{next(k for k, own in Handler.windows.items() if own)}", flush=True)
        threading.Thread(target=lambda: (sys.stdin.buffer.read(1), server.shutdown()), daemon=True).start()
    else:
        print(f"Mellobell is at {link}", "Keep that link private. Press Ctrl+C to stop.", sep="\n", flush=True)
        if not options.no_open:
            open_page(link)
    # So that being asked to quit also ends an assistant that is still working.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        gone(ROOT, TOKEN)
        stick.finish()
