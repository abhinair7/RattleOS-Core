#!/usr/bin/env python3
"""Local setup UI. Run python3 -m launcher from the project root."""
from .policy import NAME, Policy, overview
from .activity import activity
import sqlite3
from infra.core import decode

import argparse
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKEN = secrets.token_urlsafe(24)
ROOT = Path.home() / "RattleOS"
POLICY = Policy(False)
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}")
# Catalog sizes are planning estimates, not device measurements.
LOCAL = [
    {
        "id": "qwen3.5:4b",
        "label": "Qwen 3.5 4B",
        "gb": 4.0,
        "note": "Light tasks and quick answers",
    },
    {
        "id": "qwen3.5:latest",
        "label": "Qwen 3.5 9B",
        "gb": 7.6,
        "note": "Everyday work",
    },
    {
        "id": "gpt-oss:20b",
        "label": "gpt-oss 20B",
        "gb": 14.0,
        "note": "Reasoning and tools",
    },
    {
        "id": "qwen3.6:27b",
        "label": "Qwen 3.6 27B",
        "gb": 19.0,
        "note": "Coding on a large GPU",
    },
    {
        "id": "qwen3.6:35b",
        "label": "Qwen 3.6 35B",
        "gb": 23.0,
        "note": "The most capable one here",
    },
]
# Dollars per million tokens in and out, from Claude's pricing page on 2026-12-21.
CLOUD = [
    {
        "id": "claude-opus-5-6",
        "label": "Claude Opus 5.6",
        "price": [4, 20],
        "note": "Long, hard tasks",
    },
    {
        "id": "claude-sonnet-5-6",
        "label": "Claude Sonnet 5.6",
        "price": [2, 10],
        "note": "Fast and capable",
    },
    {
        "id": "claude-haiku-5-5",
        "label": "Claude Haiku 5.5",
        "price": [0.1, 0.5],
        "note": "High volume, low cost",
    },
]
CONTEXT_TOKENS = 32768
CONTEXT_GB = 4  # A rough allowance for that context, beside the model's own weights.
MCPS = [
    {
        "id": "filesystem",
        "label": "Files",
        "note": "Read and write files in this setup's folder",
        "needs": "npx",
    },
    {
        "id": "git",
        "label": "Git",
        "note": "History, diffs and commits of the repository",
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
    listed = ask("ollama", "list")
    installed = (
        [line.split()[0] for line in listed.splitlines()[1:] if line.strip()]
        if listed
        else []
    )
    sizes = {}
    for line in (listed or "").splitlines()[1:]:
        match = re.match(r"^(\S+)\s+\S+\s+([0-9.]+)\s+(MB|GB|TB)\s+", line)
        if match:
            sizes[match[1]] = (
                float(match[2]) * {"MB": 0.001, "GB": 1, "TB": 1000}[match[3]]
            )
    others = [
        dict(id=k, label=k, gb=v, note="Installed model", installed=True)
        for k, v in sizes.items()
        if k not in {m["id"] for m in LOCAL} and not k.startswith("rattleos-")
    ]
    return [dict(model, installed=model["id"] in installed) for model in LOCAL] + others


def scan():
    tools = {
        tool: bool(shutil.which(tool))
        for tool in ("ollama", "claude", "git", "gh", "npx", "uvx")
    }
    return {
        "system": "macOS" if sys.platform == "darwin" else sys.platform,
        "policy": POLICY.mode,
        "examples": POLICY.examples(),
        "reviews": list(overview(ROOT)),
        "home": str(ROOT),
        "tools": tools,
        "accelerators": POLICY.devices(),
        "local": local_models(),
        "cloud": CLOUD,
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


def start_script(plan):
    lines = [
        "#!/bin/bash",
        "# Starts Claude Code with this setup's model, MCP servers and skills.",
        "set -euo pipefail",
        'cd "$(dirname "$0")"',
        "",
    ]
    if plan["provider"] == "cloud":
        return "\n".join(
            lines + [f"exec claude --model {shlex.quote(plan['model'])}", ""]
        )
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
        f"exec ollama launch claude --model {alias}",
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
    need(
        not (ROOT / plan["name"]).exists(),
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
    need(len(set(plan["mcps"])) == len(plan["mcps"]), "Duplicate MCP server")
    need(
        len({m["name"] for m in plan["custom"]}) == len(plan["custom"]),
        "Duplicate custom server",
    )
    for key in ("direct_consent", "cloud_consent"):
        plan[key] = body.get(key) is True
    plan["core"] = POLICY.check(
        plan, LOCAL if plan["provider"] == "cloud" else local_models(), CONTEXT_GB
    )
    return plan


class Job:
    """One setup. The page polls `view`."""

    def __init__(self, plan):
        self.plan, self.folder = plan, ROOT / plan["name"]
        self.steps = []
        if plan["repo"]:
            self.steps.append(["Clone " + plan["repo"], self.clone])
        self.steps.append(["Write MCP servers, skills and start script", self.write])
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
        }

    def run(self):
        try:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=False)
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

    def command(self, state, *words):
        """Runs a command, and shows its last line as it goes."""
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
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
        config = {
            "mcpServers": servers(
                folder, plan["mcps"], plan["custom"], bool(plan["repo"])
            )
        }
        yield folder / ".mcp.json", json.dumps(config, indent=2) + "\n"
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
        yield folder / "start.sh", start_script(plan)

    def write(self, _state):
        if not self.plan["repo"]:
            (self.folder / "files").mkdir()
        for path, content in self.files():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x") as stream:
                stream.write(content)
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


def check_claude(model):
    """Ask Claude for one word. `claude auth status` says yes even when the saved login is refused."""
    # A launcher that Claude Code started has that session's own login, which a new terminal won't have.
    ours = ("CLAUDE", "ANTHROPIC") if "CLAUDECODE" in os.environ else ()
    env = {k: v for k, v in os.environ.items() if not (ours and k.startswith(ours))}
    # No tools, servers or project files, so this costs next to nothing and can't touch anything.
    command = ["claude", "-p", "Reply with OK.", "--model", model]
    command += ["--system-prompt", "Reply with OK.", "--tools", "", "--strict-mcp-config"]
    command += ["--no-session-persistence", "--output-format", "json"]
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
        failed, text = answer["is_error"], str(answer.get("result", ""))
    except (ValueError, KeyError, TypeError):
        failed, text = done.returncode != 0, done.stderr.strip() or done.stdout.strip()
    if not failed:
        return
    if re.search(r"\b401\b|authenticat|/login|not logged in|invalid api key", text, re.I):
        raise ValueError(
            "Claude refused the login saved on this computer. In a terminal, run: claude auth login. "
            "Then press Start it again."
        )
    raise ValueError(f"Claude couldn't answer: {text[-300:] or 'no reason given'}")


def open_terminal(name):
    job = Handler.job
    if not job or not job.done or name != job.plan["name"]:
        raise ValueError("Only a setup created in this session can be opened")
    POLICY.check(
        job.plan,
        LOCAL if job.plan["provider"] == "cloud" else local_models(),
        CONTEXT_GB,
    )
    if job.plan["provider"] == "cloud":
        check_claude(job.plan["model"])
    # Last, so that nothing slow comes between checking the files and running them.
    script = ROOT / name / "start.sh"
    expected_files = {path for path, _ in job.files()}
    # Claude Code writes settings.local.json itself, when its user approves something.
    expected_files.add(job.folder / ".claude/settings.local.json")
    settings = [p for p in (job.folder / ".claude").rglob("*") if not p.is_dir() or p.is_symlink()]
    settings += job.folder.glob("CLAUDE*.md")
    if not expected_files.issuperset(settings):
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
    page.write_text(f"<!DOCTYPE html><title>RattleOS</title><script>location.replace({json.dumps(link)})</script>")
    webbrowser.open(page.as_uri())


class Handler(BaseHTTPRequestHandler):
    job, lock = None, threading.Lock()
    preview = None

    def log_message(self, *_):
        pass

    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def is_ours(self, needs_token):
        """Other websites and users of this computer can reach this port too.

        They can't know the token. The setup page doesn't hold it, and gets it from the link that we open.
        """
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"localhost:{port}", f"127.0.0.1:{port}"):
            return False
        return not needs_token or secrets.compare_digest(
            self.headers.get("X-Token", "").encode(), TOKEN.encode()
        )

    def do_GET(self):
        path = self.path.split("?")[0]
        if not self.is_ours(path.startswith("/api/")):
            return self.reply(403, {"error": "Not allowed."})
        if path == "/":
            view = "preview.html" if self.preview is not None else "index.html"
            page = (HERE / view).read_text()
            if self.preview is not None:  # That token only reads the preview.
                page = page.replace("__TOKEN__", TOKEN)
            return self.reply(200, page.encode(), "text/html")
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
        if not self.is_ours(True):
            return self.reply(403, {"error": "Not allowed."})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= 4_000_000:
                return self.reply(413, {"error": "Invalid request size"})
            body = decode(self.rfile.read(size), 4_000_000)
            if self.path == "/api/setup":
                with Handler.lock:
                    running = Handler.job and not (
                        Handler.job.done or Handler.job.failed
                    )
                    if running:
                        raise ValueError("Another setup is still running.")
                    Handler.job = Job(checked(body))
                threading.Thread(target=Handler.job.run, daemon=True).start()
                return self.reply(200, Handler.job.view())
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
        ) as error:
            return self.reply(400, {"error": str(error)})
        self.reply(404, {"error": "Not found."})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RattleOS launcher")
    parser.add_argument("--port", type=int, default=4180)
    parser.add_argument(
        "--home",
        type=Path,
        default=Path.home() / "RattleOS",
        help="where setups are kept",
    )
    parser.add_argument("--no-open", action="store_true", help="don't open the browser")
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
    server = ThreadingHTTPServer(("127.0.0.1", options.port), Handler)
    address = f"http://127.0.0.1:{server.server_port}"
    link = address if options.preview_cloud is not None else f"{address}/#{TOKEN}"
    print(f"RattleOS is at {link}", "Keep that link private. Press Ctrl+C to stop.", sep="\n", flush=True)
    if not options.no_open:
        open_page(link)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
