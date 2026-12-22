"""Put a new setup's tools behind the stdio gate, and keep its list of allowed tools.

A setup's profile lives in this project's .local folder, away from the folder that the AI works in.
"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from infra.stdio_gate import CHECKER, VERSION
from .policy import PROJECT

PROFILES = PROJECT / ".local"
GATE = PROJECT / "mcp_gate.py"
# What each built-in server is installed from, and what it may do until the user says otherwise.
# These only read, or only write notes of their own. Anything else starts switched off.
INSTALL = {
    "filesystem": ("npm", "@modelcontextprotocol/server-filesystem"),
    "git": ("uv", "mcp-server-git"),
    "fetch": ("uv", "mcp-server-fetch"),
    "memory": ("npm", "@modelcontextprotocol/server-memory"),
    "thinking": ("npm", "@modelcontextprotocol/server-sequential-thinking"),
}
DEFAULTS = {
    "filesystem": "read_file read_text_file read_media_file read_multiple_files list_directory "
    "list_directory_with_sizes directory_tree search_files get_file_info list_allowed_directories",
    "git": "git_status git_diff_unstaged git_diff_staged git_diff git_log git_show git_branch",
    "fetch": "fetch",
    "memory": "create_entities create_relations add_observations read_graph search_nodes open_nodes",
    "thinking": "sequentialthinking",
}


def is_direct(spec):
    """A server at a web address has no process here for the gate to stand in front of."""
    return "url" in spec


def defaults(server, tools):
    return sorted(set(DEFAULTS.get(server, "").split()) & {tool["name"] for tool in tools})


class Profile:
    def __init__(self, name, projection):
        self.folder = PROFILES / name
        self.projection = projection
        self.mcp, self.routes = self.folder / "mcp.json", self.folder / "routes.json"

    def program(self, server):
        kind, package = INSTALL[server]
        if kind == "npm":
            return [shutil.which("node") or "node", str(self.folder / "node/node_modules" / package / "dist/index.js")]
        return [str(self.folder / "bin" / package)]

    def install(self, server):
        """The command that installs a built-in server here, once, so that starting it needs no download."""
        kind, package = INSTALL[server]
        if kind == "npm":
            return ["npm", "install", "--no-audit", "--no-fund", "--prefix", str(self.folder / "node"), package], {}
        return ["uv", "tool", "install", package], {
            "UV_TOOL_DIR": str(self.folder / "uv"),
            "UV_TOOL_BIN_DIR": str(self.folder / "bin"),
        }

    def files(self, direct, allowed):
        """What Claude Code reads and what the gate reads, from the commands that would run the servers directly."""
        client, routes = {}, {}
        for server, spec in direct.items():
            if is_direct(spec):
                client[server] = spec
                continue
            env = dict(spec.get("env", {}), PATH=os.environ.get("PATH", os.defpath))
            if server in INSTALL:
                # Drop npx, its flag and the package, or uvx and the package.
                argv = self.program(server) + spec["args"][2 if spec["command"] == "npx" else 1 :]
            else:
                argv = [shutil.which(spec["command"]) or spec["command"], *spec["args"]]
                env["HOME"] = str(Path.home())  # Your own server may keep its settings there.
            allow = [{"name": tool, "arguments": "*"} for tool in allowed.get(server, [])]
            routes[server] = {"argv": argv, "env": env, "allow": allow}
            args = [str(GATE), str(self.routes), server]
            client[server] = {
                "command": sys.executable,
                "args": args + (["--host-projection"] if self.projection else []),
            }
        yield self.mcp, json.dumps({"mcpServers": client}, indent=2) + "\n"
        yield self.routes, json.dumps(routes, indent=2) + "\n"

    def tools(self, server):
        """What a server offers, asked through the gate in the way that Claude Code will ask."""
        spec = json.loads(self.mcp.read_text())["mcpServers"][server]
        hello = {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "RattleOS setup", "version": "1"}}
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": hello},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        ]
        try:
            done = subprocess.run(
                [spec["command"], *spec["args"]],
                input="".join(json.dumps(line) + "\n" for line in lines),
                capture_output=True,
                text=True,
                cwd=self.folder,
                timeout=150,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"{server} didn't answer. Check its command.") from None
        answers = [json.loads(line) for line in done.stdout.splitlines()]
        listed = next((a["result"]["tools"] for a in answers if a.get("id") == 2 and "result" in a), None)
        if listed is None:
            why = (done.stderr.strip().splitlines() or ["no reason given"])[-1]
            raise RuntimeError(f"{server} didn't start as an MCP server: {why[-200:]}")
        out = []
        for tool in listed:
            about = re.split(r"(?<=[.!?])\s|\n", str(tool.get("description") or "").strip())[0]
            out.append({"name": str(tool["name"]), "about": about[:160]})
        return out


def available():
    return CHECKER.is_file()
