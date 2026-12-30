"""The production tools that people already use at work: install one, sign in with your own account, and run it in your own folder.

Every command here is fixed. The page picks a tool and an action by name, and the only thing it adds is a folder, which is
checked and quoted. A tool runs in the person's own terminal, as that person. RattleOS sees no password, and the Rattle gate
doesn't check what these tools do. It checks what AI does through RattleOS.
"""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading

JOBS = {"code": "Code and agents", "ml": "Machine learning", "serve": "Inference", "data": "Data", "cloud": "Cloud and deploy", "safe": "Security", "chips": "Boards and chips"}
SHELL = "exec ${SHELL:-/bin/sh} -l"
EXTRA = [str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin", "/home/linuxbrew/.linuxbrew/bin", "/opt/SEGGER/JLink",
         *(str(p) for p in sorted([*Path("/Applications/SEGGER").glob("SEGGER Embedded Studio*/bin"), *Path("/usr/share").glob("segger_embedded_studio*/bin")], reverse=True))]
PATH = os.pathsep.join(dict.fromkeys([*os.environ.get("PATH", "").split(os.pathsep), *EXTRA]))
BREW, CASK, UV, NPM = ("brew", "install"), ("brew", "install", "--cask"), ("uv", "tool", "install", "--python", "3.12"), ("npm", "install", "--global")


def tool(id, name, about, jobs, command, install, page, run, sign_in=None, check=None, words=("Signed in", "Signed out"), only=None):
    return {"id": id, "name": name, "about": about, "jobs": jobs.split(), "command": command, "install": install, "page": page,
            "run": run, "sign_in": sign_in, "check": check, "words": words, "only": only}


AGENTS = {"claude", "codex", "cursor"}  # These ask a model at their maker's, with everything that they read.
# `run` maps a button's words to a command. {records} is the company's records file. `check` tells if someone is signed in:
# it has to succeed and print something.
TOOLS = [
    tool("claude", "Claude Code", "Coding agent in your repository", "code", "claude", (*CASK, "claude-code"), "https://claude.com/product/claude-code",
         {"Open": ("claude",)}, ("claude", "auth", "login"), ("claude", "auth", "status")),
    tool("codex", "Codex", "OpenAI’s coding agent", "code", "codex", (*CASK, "codex"), "https://github.com/openai/codex",
         {"Open": ("codex",)}, ("codex", "login"), ("codex", "login", "status")),
    tool("cursor", "Cursor", "Code editor with AI", "code", "cursor", None, "https://cursor.com/downloads", {"Open": ("cursor", ".")}),
    tool("code", "VS Code", "Code editor", "code", "code", (*CASK, "visual-studio-code"), "https://code.visualstudio.com", {"Open": ("code", ".")}),
    tool("gh", "GitHub", "Pull requests, checks and releases", "code cloud", "gh", (*BREW, "gh"), "https://cli.github.com",
         {"My work": ("gh", "status"), "Watch checks": ("gh", "run", "watch")}, ("gh", "auth", "login", "--web"), ("gh", "auth", "status")),
    tool("langgraph", "LangGraph", "Run and debug an agent graph", "code", "langgraph", (*UV, "langgraph-cli[inmem]"), "https://docs.langchain.com",
         {"Start server": ("langgraph", "dev")}),
    tool("inspector", "MCP Inspector", "Try an MCP server by hand", "code", "mcp-inspector", (*NPM, "@modelcontextprotocol/inspector"), "https://github.com/modelcontextprotocol/inspector",
         {"Open": ("mcp-inspector",)}),
    tool("sf", "Salesforce", "Deploy to and query your org", "code data", "sf", (*NPM, "@salesforce/cli"), "https://developer.salesforce.com/tools/salesforcecli",
         {"My orgs": ("sf", "org", "list"), "Open org": ("sf", "org", "open")}, ("sf", "org", "login", "web")),
    tool("hf", "Hugging Face", "Models, datasets and Spaces", "ml serve", "hf", (*BREW, "hf"), "https://huggingface.co",
         {"What's downloaded": ("hf", "cache", "ls")}, ("hf", "auth", "login"), ("hf", "auth", "whoami")),
    tool("jupyter", "JupyterLab", "Notebooks", "ml data", "jupyter-lab", (*UV, "jupyterlab"), "https://jupyter.org", {"Open": ("jupyter-lab",)}),
    tool("marimo", "marimo", "Notebooks kept as plain Python files", "ml data", "marimo", (*UV, "marimo"), "https://marimo.io", {"Open": ("marimo", "edit")}),
    tool("mlflow", "MLflow", "Experiments, model versions and traces", "ml", "mlflow", (*UV, "mlflow"), "https://mlflow.org", {"Open": ("mlflow", "ui", "--host", "127.0.0.1")}),
    tool("wandb", "Weights & Biases", "Experiment tracking and sweeps", "ml", "wandb", (*UV, "wandb"), "https://wandb.ai", {"Send offline runs": ("wandb", "sync", "--sync-all")}, ("wandb", "login")),
    tool("promptfoo", "promptfoo", "Prompt tests and red teaming in CI", "ml safe", "promptfoo", (*BREW, "promptfoo"), "https://www.promptfoo.dev",
         {"Run tests": ("promptfoo", "eval"), "See results": ("promptfoo", "view"), "New test set": ("promptfoo", "init")}),
    tool("ollama", "Ollama", "Models on this computer", "serve", "ollama", (*BREW, "ollama"), "https://ollama.com",
         {"What's running": ("ollama", "ps"), "Start server": ("ollama", "serve")}, None, ("ollama", "list"), ("Running", "Not running")),
    tool("llama", "llama.cpp", "Serve GGUF models on a CPU, Metal or CUDA", "serve", "llama-server", (*BREW, "llama.cpp"), "https://github.com/ggml-org/llama.cpp", {"Options": ("llama-server", "--help")}),
    tool("vllm", "vLLM", "Serve models at high load on GPUs", "serve", "vllm", (*UV, "vllm"), "https://docs.vllm.ai", {"Options": ("vllm", "serve", "--help")}, only="linux"),
    tool("modal", "Modal", "Python functions on rented GPUs", "serve cloud", "modal", (*UV, "modal"), "https://modal.com", {"My apps": ("modal", "app", "list")}, ("modal", "setup")),
    tool("sky", "SkyPilot", "One job file for any cloud’s GPUs", "serve cloud", "sky", (*UV, "skypilot"), "https://docs.skypilot.co", {"Which clouds work": ("sky", "check"), "My clusters": ("sky", "status")}),
    tool("k6", "k6", "Load tests with pass and fail limits", "serve", "k6", (*BREW, "k6"), "https://k6.io", {"New script": ("k6", "new"), "Run script.js": ("k6", "run", "script.js")}),
    tool("duckdb", "DuckDB", "Fast SQL on files and on the company’s records", "data", "duckdb", (*BREW, "duckdb"), "https://duckdb.org",
         {"Open records": ("duckdb", "-cmd", "ATTACH '{records}' AS company (TYPE sqlite, READ_ONLY); USE company;"), "Open": ("duckdb",)}),
    tool("dbt", "dbt", "Tested data models", "data", "dbt", (*UV, "dbt-core", "--with", "dbt-duckdb"), "https://docs.getdbt.com",
         {"Build and test": ("dbt", "build"), "Check setup": ("dbt", "debug"), "New project": ("dbt", "init")}),
    tool("snow", "Snowflake", "Query and deploy to Snowflake", "data", "snow", (*BREW, "snowflake-cli"), "https://docs.snowflake.com",
         {"Query": ("snow", "sql")}, ("snow", "connection", "add"), ("snow", "connection", "test")),
    tool("databricks", "Databricks", "Jobs, notebooks and bundles", "data ml", "databricks", None, "https://docs.databricks.com/dev-tools/cli/install",
         {"My jobs": ("databricks", "jobs", "list"), "Deploy bundle": ("databricks", "bundle", "deploy")}, ("databricks", "auth", "login"), ("databricks", "current-user", "me")),
    tool("aws", "AWS", "Bedrock, S3, Lambda and the rest", "cloud", "aws", (*BREW, "awscli"), "https://aws.amazon.com/cli/",
         {"Who am I": ("aws", "sts", "get-caller-identity")}, ("aws", "login"), ("aws", "sts", "get-caller-identity")),
    tool("az", "Azure", "AI Foundry, AI Search and the rest", "cloud", "az", None, "https://learn.microsoft.com/cli/azure/install-azure-cli",
         {"My subscriptions": ("az", "account", "list", "--output", "table")}, ("az", "login"), ("az", "account", "show")),
    tool("gcloud", "Google Cloud", "Vertex AI, Cloud Run and GKE", "cloud", "gcloud", (*CASK, "gcloud-cli"), "https://cloud.google.com/sdk",
         {"My projects": ("gcloud", "projects", "list")}, ("gcloud", "auth", "login"), ("gcloud", "auth", "list", "--filter=status:ACTIVE", "--format=value(account)")),
    tool("docker", "Docker", "Build and run containers", "cloud", "docker", (*CASK, "docker-desktop"), "https://docs.docker.com/get-started/get-docker/",
         {"What's running": ("docker", "ps"), "Start compose file": ("docker", "compose", "up")}, None, ("docker", "info", "--format", "{{.ServerVersion}}"), ("Running", "Not running")),
    tool("kubectl", "Kubernetes", "Apply the files that Plan GPUs writes", "cloud serve", "kubectl", (*BREW, "kubernetes-cli"), "https://kubernetes.io/docs/tasks/tools/",
         {"Pods": ("kubectl", "get", "pods", "--all-namespaces"), "Compare folder with cluster": ("kubectl", "diff", "-f", ".")}, None, ("kubectl", "config", "current-context"), ("Cluster set", "No cluster")),
    tool("k9s", "K9s", "Watch and fix a cluster in the terminal", "cloud", "k9s", (*BREW, "k9s"), "https://k9scli.io", {"Open": ("k9s", "--readonly"), "Open with changes": ("k9s",)}),
    tool("helm", "Helm", "Packaged Kubernetes apps", "cloud", "helm", (*BREW, "helm"), "https://helm.sh", {"What's installed": ("helm", "list", "--all-namespaces")}),
    tool("tofu", "OpenTofu", "Terraform files, open source", "cloud", "tofu", (*BREW, "opentofu"), "https://opentofu.org",
         {"Prepare": ("tofu", "init"), "Show changes": ("tofu", "plan"), "Make changes": ("tofu", "apply")}),
    tool("vercel", "Vercel", "Put a web app online", "cloud code", "vercel", (*NPM, "vercel"), "https://vercel.com",
         {"Preview": ("vercel",), "My projects": ("vercel", "project", "ls")}, ("vercel", "login"), ("vercel", "whoami")),
    tool("gitleaks", "Gitleaks", "Find keys and passwords in code", "safe", "gitleaks", (*BREW, "gitleaks"), "https://github.com/gitleaks/gitleaks",
         {"Check folder": ("gitleaks", "dir", "."), "Check history": ("gitleaks", "git", ".")}),
    tool("trivy", "Trivy", "Known holes in packages, images and cloud files", "safe cloud", "trivy", (*BREW, "trivy"), "https://trivy.dev", {"Check folder": ("trivy", "fs", "--scanners", "vuln,secret,misconfig", ".")}),
    tool("semgrep", "Semgrep", "Find unsafe patterns in code", "safe", "semgrep", (*BREW, "semgrep"), "https://semgrep.dev", {"Check folder": ("semgrep", "scan")}, ("semgrep", "login")),
    tool("garak", "garak", "Attack a model to see what gets through", "safe ml", "garak", (*UV, "garak"), "https://github.com/NVIDIA/garak", {"List attacks": ("garak", "--list_probes")}),
    tool("jlink", "SEGGER J-Link", "Flash and debug a chip through a J-Link probe", "chips", "JLinkExe", (*CASK, "segger-jlink"), "https://www.segger.com/downloads/jlink/", {"Open": ("JLinkExe",)}),
    tool("studio", "SEGGER Embedded Studio", "Write and debug programs for chips. Companies need a licence", "chips code", "emBuild", (*CASK, "segger-embedded-studio"), "https://www.segger.com/products/development-tools/embedded-studio/", {"Build options": ("emBuild", "-help")}),
    tool("probe-rs", "probe-rs", "Flash and debug through most other probes, open source", "chips", "probe-rs", (*BREW, "probe-rs-tools"), "https://probe.rs", {"List probes": ("probe-rs", "list"), "Find a chip’s name": ("probe-rs", "chip", "list")}),
]
BY_ID = {t["id"]: t for t in TOOLS}


def find(command):
    return shutil.which(command, path=PATH)


def said(words, seconds=12):
    """What a command prints, or None if it fails. It gets no terminal, so it can't stop to ask."""
    try:
        done = subprocess.run([find(words[0]) or words[0], *words[1:]], capture_output=True, text=True, errors="replace", timeout=seconds,
                              stdin=subprocess.DEVNULL, env={**os.environ, "PATH": PATH}, start_new_session=True)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout + done.stderr if done.returncode == 0 else None


def terminal(words, folder=None, stay=False):
    """Run one command in the person's own terminal window."""
    place = Path(tempfile.mkdtemp(prefix="rattleos-")) / "run.command"
    lines = ["#!/bin/sh", 'rm -rf -- "$(dirname "$0")"', f"export PATH={shlex.quote(PATH)}", f"cd {shlex.quote(str(folder or Path.home()))} || exit 1",
             f"printf '%s\\n\\n' {shlex.quote('$ ' + shlex.join(words))}", shlex.join(words)]
    place.write_text("\n".join([*lines, "printf '\\n'", SHELL if stay else "printf 'Done. Go back to Mellobell.\\n'"]) + "\n")
    place.chmod(0o700)
    if sys.platform == "darwin":
        subprocess.run(["open", "-a", "Terminal", str(place)], check=True, timeout=15)
        return
    window = next(filter(None, map(shutil.which, ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"))), None)
    if not window:
        raise ValueError(f"No terminal was found. Run this in one yourself: {shlex.join(words)}")
    subprocess.Popen([window, "--" if "gnome" in window else "-e", str(place)], stdin=subprocess.DEVNULL, start_new_session=True)


class Toolbox:
    def __init__(self, records, terminal=terminal, alone=lambda what: None):
        self.records, self.terminal, self.alone = Path(records), terminal, alone
        self.lock, self.seen = threading.Lock(), {}

    def look(self, t):
        """Its version, and whether someone is signed in. None where the tool can't say."""
        version = re.search(r"\d+\.\d+[\w.+-]*", said((t["command"], "--version"), 8) or said((t["command"], "version"), 8) or "")
        answer = said(t["check"]) if t["check"] else None
        return {"version": version and version[0], "ready": bool(answer and answer.strip()) if t["check"] else None}

    def view(self):
        """Which tools are here, at once, with what the last look found out about them."""
        return {"jobs": JOBS, "tools": [{
            **{k: t[k] for k in ("id", "name", "about", "jobs", "page", "words")}, "run": list(t["run"]), "account": bool(t["sign_in"]), "installed": bool(find(t["command"])),
            "install": shlex.join(t["install"]) if t["install"] and find(t["install"][0]) else None, "checked": t["id"] in self.seen, **self.seen.get(t["id"], {"version": None, "ready": None}),
        } for t in TOOLS if t["only"] in (None, sys.platform)]}

    def ask(self):
        """Ask every installed tool for its version and sign-in. Some take seconds, since they ask their maker."""
        found = [t for t in TOOLS if t["only"] in (None, sys.platform) and find(t["command"])]
        with self.lock, ThreadPoolExecutor(8) as pool:
            self.seen = dict(zip([t["id"] for t in found], pool.map(self.look, found)))
        return self.view()

    def folder(self, text):
        place = Path(str(text or "~")).expanduser()
        if not place.is_absolute() or not place.is_dir() or re.search(r"[\x00-\x1f]", str(place)):
            raise ValueError(f"There is no folder {text}.")
        return place

    def do(self, body):
        """Install, sign in or run. Each opens a terminal, so the person sees the command and can stop it."""
        t, action = BY_ID.get(body.get("id")), body.get("do")
        if action == "look":
            return self.ask()
        if not t or t["only"] not in (None, sys.platform):
            raise ValueError("There is no such tool here.")
        if t["id"] in AGENTS and action != "install":
            self.alone(t["name"])
        if action == "install":
            if not t["install"] or not find(t["install"][0]):
                raise ValueError(f"Get it from {t['page']}.")
            self.terminal(t["install"])
        elif not find(t["command"]):
            raise ValueError(f"Install {t['name']} first.")
        elif action == "sign in" and t["sign_in"]:
            self.terminal(t["sign_in"])
        elif action == "run" and body.get("what") in t["run"]:
            words = t["run"][body["what"]]
            if any("{records}" in w for w in words) and not self.records.is_file():
                raise ValueError("There are no records yet.")
            path = str(self.records).replace("'", "''")
            self.terminal([w.replace("{records}", path) for w in words], self.folder(body.get("folder")), stay=True)
        else:
            raise ValueError("That tool can't do that.")
        return {}
