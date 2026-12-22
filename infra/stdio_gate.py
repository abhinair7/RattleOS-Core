"""Single-client stdio MCP gate. One fixed backend and operator policy per process."""

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import secrets
import re
import signal
import subprocess
import sys
import tempfile
import time

from .core import Port, Journal, canonical, require

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / ".build/cargo/release/antt"
LIMIT = 1048576  # The longest request. The kernel denies a longer one.
REPLY = 16777216
SERVERS = ("filesystem", "git", "fetch", "memory", "thinking")
VERSION = "2025-11-25"
VERSIONS = (VERSION, "2025-06-18", "2025-03-26", "2024-11-05")


def check_antt(arguments, result):
    """Check the exact numeric call against the unmodified AnTT gate specification."""
    require(result in (0, 1) and len(arguments) == 8)
    require(all(type(x) is int and 0 <= x < 2**64 for x in arguments))
    lib = ROOT / "references/rattle/antt/lib"
    spec = (ROOT / "kernel/specs/Gate.antt").read_text()
    expr = " ".join(map(str, arguments))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "src").mkdir()
        (path / "antt-project.json").write_text(
            json.dumps(
                {
                    "name": "decision",
                    "mounts": {"std": str(lib), "native": str(lib / "native")},
                    "native-extensions": ["nat"],
                }
            )
        )
        (path / "src/Lib.antt").write_text(
            "from std.Path use refl, ◌≡◌\n"
            + spec
            + f"\npub decision : sys_mcp_call {expr} ≡ {result}\ndecision = refl\n"
        )
        subprocess.run(
            [CHECKER, "check", "--no-cache", "src"],
            cwd=path,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=True,
            timeout=10,
        )


def parse(raw):
    """Tool traffic may hold decimals and long lists, which the kernel's own JSON doesn't allow."""

    def unique(items):
        require(len(items) == len(dict(items)), "duplicate key")
        return dict(items)

    def reject(_):
        raise ValueError("unsupported JSON scalar")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject)


def read(stream, size):
    line = stream.readline(size + 1)
    if not line:
        raise EOFError
    require(line.endswith(b"\n"))
    packet = parse(line)
    require(type(packet) is dict and packet.get("jsonrpc") == "2.0")
    return packet


def write(stream, packet):
    stream.write(canonical(packet) + b"\n")
    stream.flush()


def exchange(child, packet, seconds=25):
    signal.alarm(seconds)
    try:
        write(child.stdin, packet)
        answer = read(child.stdout, REPLY)
        while "method" in answer:  # A notification, or a question for a client that offers nothing.
            if "id" in answer:
                error = {"code": -32601, "message": "Unsupported method"}
                write(child.stdin, {"jsonrpc": "2.0", "id": answer["id"], "error": error})
            answer = read(child.stdout, REPLY)
        require(
            type(answer.get("id")) is type(packet["id"])
            and answer["id"] == packet["id"]
        )
        require(
            set(answer) in ({"jsonrpc", "id", "result"}, {"jsonrpc", "id", "error"})
        )
        return answer
    finally:
        signal.alarm(0)


def client_label():
    """Display metadata only. Never use client attribution for authorization."""
    if os.environ.get("RATTLEOS_PROBE") == "1":
        return "Demo"
    try:
        parent = subprocess.check_output(
            ["/bin/ps", "-p", str(os.getppid()), "-o", "comm="],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1,
        ).strip()
        if Path(parent).name in {"claude", "claude.exe"}:
            return "Claude Code"
    except (OSError, subprocess.SubprocessError):
        pass
    return "Gateway"


def now():
    return int(time.time())


class Gate:
    def __init__(self, port, journal, server, approvals):
        self.port, self.journal, self.server = port, journal, server
        self.journal.db.execute(
            """CREATE TABLE IF NOT EXISTS gateway_calls(
            uid TEXT PRIMARY KEY, started INTEGER, server TEXT, tool TEXT,
            source TEXT, admitted INTEGER)"""
        )
        # Every gate has a kernel of its own, so servers that a user adds can share a slot number.
        self.slot = SERVERS.index(server) if server in SERVERS else len(SERVERS)
        self.owner = self.slot + 1
        self.approvals = [canonical(p) for p in approvals]
        self.tools = set()
        self.stage = 0
        self.grant()

    def grant(self):
        self.expires = now() + 3600
        require(
            self.port.call(66, self.slot, self.owner, 8, now(), self.expires) == 1,
            "The kernel refused a grant",
        )

    def approved(self, call):
        """The policy names a tool with its exact arguments, or with "*" for any."""
        anything = {"name": call["name"], "arguments": "*"}
        return canonical(call) in self.approvals or canonical(anything) in self.approvals

    def handle(self, child, req):
        method = req["method"]
        if method == "notifications/initialized" and self.stage == 1:
            require("id" not in req)
            write(child.stdin, {"jsonrpc": "2.0", "method": method})
            self.stage = 2
            return None
        if "id" not in req:  # Such as a cancellation. Calls run one at a time, so it comes too late.
            return None
        rid = req["id"]
        require(type(rid) in (int, str))
        if method == "initialize" and self.stage == 0:
            reply = exchange(
                child,
                {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "method": method,
                    "params": {
                        "protocolVersion": VERSION,
                        "capabilities": {},
                        "clientInfo": {"name": "RattleOS", "version": "1"},
                    },
                },
            )
            result = reply["result"]
            require("tools" in result["capabilities"])
            require(result["protocolVersion"] in VERSIONS)
            self.stage = 1
            result["capabilities"] = {"tools": {}}
            return reply
        require(self.stage == 2)
        if method == "tools/list":
            cursor = req.get("params", {}).get("cursor")
            params = {} if cursor is None else {"cursor": cursor}
            reply = exchange(
                child, {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}
            )
            if cursor is None:
                self.tools = set()
            self.tools |= {item["name"] for item in reply["result"]["tools"]}
            return reply
        if method == "ping":
            return {"jsonrpc": "2.0", "id": rid, "result": {}}
        if method != "tools/call":
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "error": {"code": -32601, "message": "Unsupported method"},
            }
        params = req["params"]
        require(
            type(params.get("name")) is str
            and type(params.get("arguments", {})) is dict
        )
        call = {"name": params["name"], "arguments": params.get("arguments", {})}
        packet = {"jsonrpc": "2.0", "id": rid, "method": method, "params": call}
        raw = canonical(packet)
        # A grant lasts an hour. The kernel never reissues a slot, so the next hour takes another.
        # One that was still good in its last second only ran out. A revoked one isn't renewed.
        if (
            now() >= self.expires
            and self.slot < 63
            and self.port.call(68, self.slot, self.owner, 8, self.expires - 1) == 1
        ):
            self.slot += 1
            self.owner = self.slot + 1
            self.grant()
        active = self.port.call(68, self.slot, self.owner, 8, now())
        approved = int(self.approved(call))
        args = (
            3,
            self.owner,
            self.owner,
            int(call["name"] in self.tools),
            active,
            approved,
            len(raw),
            LIMIT,
        )
        verdict = self.port.call("sys_mcp_call", *args)
        check_antt(args, verdict)
        digest = hashlib.sha256(raw).hexdigest()
        uid = self.journal.reserve(f"{self.server}:{digest}", 0, 0)
        tool = (
            call["name"]
            if call["name"] in self.tools
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", call["name"])
            else "unknown"
        )
        source = "Policy replay" if child is None else client_label()
        with self.journal.txn() as db:
            db.execute(
                "INSERT INTO gateway_calls VALUES(?,?,?,?,?,?)",
                (uid, time.time_ns() // 1000000, self.server, tool, source, verdict),
            )
        if verdict != 1:
            self.journal.transition(uid, 1, 4, 0)
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "error": {"code": -32003, "message": "RattleOS sys_mcp_call denied. This setup does not allow this call."},
            }
        ticket = self.journal.increment("ticket")
        binding = int(digest[:15], 16) or 1

        def transition(event):
            return self.port.call(
                78,
                self.slot,
                self.owner,
                event,
                ticket,
                binding,
                now(),
                self.expires,
                1,
            )

        require(transition(1) == 1)
        self.journal.transition(uid, 1, 2)
        try:
            require(transition(2) == 2)
            answer = exchange(child, packet, 120)
            ok = "result" in answer and not answer["result"].get("isError", False)
            state = 3 if ok else 4
            require(transition(state) == state)
        except BaseException:
            self.journal.transition(uid, 2, 6)
            raise
        self.journal.transition(uid, 2, state, 0 if ok else None)
        return answer


def timeout(*_):
    raise TimeoutError("MCP timeout")


def main(gate_factory=Gate):
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("server")
    parser.add_argument("--host-projection", action="store_true")
    args = parser.parse_args()
    routes = parse(args.config.read_bytes())  # An approved call may hold decimals.
    if args.server not in routes:
        parser.error(f"No route for {args.server}")
    cfg = routes[args.server]
    binary = ROOT / (
        ".build/host/policy-host"
        if args.host_projection
        else "bazel-bin/runtime/rattleos_runtime"
    )
    if not binary.is_file():
        parser.error(f"Missing gate runtime {binary}. No backend started.")
    signal.signal(signal.SIGALRM, timeout)
    journal = Journal(args.config.parent / "audit.sqlite")
    with contextlib.closing(Port(binary, secrets.randbits(52) + 1, 0)) as port:
        gate = gate_factory(port, journal, args.server, cfg["allow"])
        env = {
            "PATH": os.defpath + ":/opt/homebrew/bin:/usr/local/bin",
            "HOME": str(args.config.parent),
            "PYTHONDONTWRITEBYTECODE": "1",
            **cfg.get("env", {}),
        }
        child = subprocess.Popen(
            cfg["argv"],
            cwd=args.config.parent,
            env=env,
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            while True:
                try:
                    req = read(sys.stdin.buffer, REPLY)
                except EOFError:
                    break
                reply = gate.handle(child, req)
                if reply is not None:
                    write(sys.stdout.buffer, reply)
        finally:
            child.stdin.close()
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child.stdout.close()
            journal.db.close()


if __name__ == "__main__":
    main()
