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

from . import cell, once, plain, vault
from .decoys import Decoys
from .core import Port, Journal, canonical, require

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / ".build/cargo/release/antt"
EXPECTED = ROOT / ".build/checker-expected"
LIMIT = 1048576  # The longest request. The kernel denies a longer one.
REPLY = 16777216
def holds(server):
    """What a conversation has read once this server answered. What a document or a connection says is the company's own, and
    whoever wrote it may be anyone."""
    return {"business": {"records"}}.get(server, {"records", "outside"})


SERVERS = ("filesystem", "git", "fetch", "memory", "thinking")
PACE = 120  # Calls a minute for everything that one desktop or setup starts, unless its route says otherwise.
HALT = "stopped"  # While a file of this name is beside the routes, every gate refuses every call.
VERSION = "2025-11-25"
VERSIONS = (VERSION, "2025-06-18", "2025-03-26", "2024-11-05")


def second_opinion():
    """Whether this installation checks each answer of the kernel against its specification too.

    Release downloads require the checker even before the first call. Source-only
    installations remember whether they have ever used it.
    """
    packaged = os.path.lexists(ROOT / "release-files.json")
    if packaged:
        require(CHECKER.is_file() and not CHECKER.is_symlink() and os.access(CHECKER, os.X_OK),
                "The release proof checker is missing or unusable. Restore a verified download.")
    if CHECKER.is_file():
        if not EXPECTED.is_file():
            EXPECTED.parent.mkdir(parents=True, exist_ok=True)
            EXPECTED.touch()
        return True
    require(not EXPECTED.exists(), "The proof checker was here and is missing now, so nothing gets through. Run make models to build it again")
    return False


def check_antt(arguments, result, rule="sys_mcp_call"):
    """Check the exact numeric call against the unmodified AnTT gate specification."""
    require(result in (0, 1) and len(arguments) == {"sys_mcp_call": 8, "release_data": 3, "admit_trace": 8, "prefer_workflow": 8}[rule])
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
            + f"\npub decision : {rule} {expr} ≡ {result}\ndecision = refl\n"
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


PINNED = ("name", "description", "inputSchema", "annotations")  # Nothing else that a server says about a tool is passed on.


def pin(tool):
    """Changes whenever what a tool says about itself does. Its description is something that a model obeys, and its hints say
    whether it only reads."""
    said = {k: tool.get(k) for k in ("name", "description", "inputSchema")}
    return hashlib.sha256(canonical({**said, "annotations": tool["annotations"]} if tool.get("annotations") else said)).hexdigest()


def chain(before, *row):
    """The fingerprint of a decision, over the one before it. Changing or removing an old one breaks every later one."""
    return hashlib.sha256(json.dumps([before, *row]).encode()).hexdigest()


REFUSED = {
    "stopped": "RattleOS refused. A person stopped all AI on this computer.",
    "pace": "RattleOS refused. More than {pace} calls in a minute. Wait a minute.",
    "app": "RattleOS refused. This app isn't allowed to use this connection.",
    "expired": "RattleOS sys_mcp_call denied. The key of this connection has run out. A person has to enter a new one.",
    "steered": "RattleOS sys_mcp_call denied. This conversation holds text from outside, so a person has to approve each change.",
    "mixed": "RattleOS sys_mcp_call denied. This conversation holds company records and text from outside, so a person has to approve what is sent.",
    "private": "RattleOS release_data denied. This app's data has to stay on this computer.",
    "tool": "RattleOS refused. This connection has no such tool, or it changed since a person looked at it.",
    "permission": "RattleOS sys_mcp_call denied. This setup does not allow this call.",
    "unsure": "RattleOS refused. An earlier call of this kind got no answer, so nobody knows if it happened. A person has to look first, under AI at work. Don't try again.",
}
UNSURE = "No answer came, so nobody knows if this happened. RattleOS sends nothing like it again until a person has looked. Don't try again."


class Gate:
    def __init__(self, port, journal, server, approvals, app=None, route=None, halt=None, run=None, seen=()):
        self.checked = second_opinion()
        """A desktop app has a number, and the route lists the numbers that a person let use this connection.

        Without an app, the route belongs to a single setup, which owns its own grant. `run` names one conversation, and `seen`
        is what it already held when it began: "records" of the company, or text from "outside".
        """
        self.port, self.journal, self.server = port, journal, server
        self.journal.db.execute(
            """CREATE TABLE IF NOT EXISTS gateway_calls(
            uid TEXT PRIMARY KEY, started INTEGER, server TEXT, tool TEXT,
            source TEXT, admitted INTEGER, app INTEGER, run TEXT, facts TEXT, link TEXT)"""
        )
        has = [row[1] for row in self.journal.db.execute("PRAGMA table_info(gateway_calls)")]
        for column in ("app INTEGER", "run TEXT", "facts TEXT", "link TEXT"):
            if column.split()[0] not in has:
                self.journal.db.execute(f"ALTER TABLE gateway_calls ADD COLUMN {column}")
        self.security = Decoys(halt.parent) if halt else None
        self.security_db = None
        self.security_run = run or secrets.token_hex(16)
        self.halt, self.run, self.seen, self.pace = halt, run, set(seen), (route or {}).get("pace", PACE)
        require(type(self.pace) is int and 0 < self.pace <= 100000)
        self.until = (route or {}).get("until")  # When the key of this connection runs out. The kernel's grant never lasts longer.
        require(self.until is None or type(self.until) is int and 0 < self.until < 2**63)
        # Every gate has a kernel of its own, so servers that a user adds can share a slot number.
        self.slot = SERVERS.index(server) if server in SERVERS else len(SERVERS)
        self.app, self.pins, self.flow = app, (route or {}).get("pins"), None
        if app is None:
            self.owner = self.caller = self.slot + 1
        else:
            # The grant belongs to an app that was let in. If the caller isn't one, the kernel sees two different numbers.
            apps = route["apps"]
            require(type(app) is int and 0 < app < 2**32 and all(type(a) is int and 0 < a < 2**32 for a in apps))
            self.caller = app
            self.owner = app if app in apps else (apps or [0])[0]
            self.flow = (int(app in route["private"]), route["remote"], int(app in route["consent"]))
        self.approvals = [canonical(p) for p in approvals]
        self.changes = set((route or {}).get("changes", ()))
        self.reads = set((route or {}).get("reads", ()))  # What may be asked again. Everything else counts as a change.
        self.over = False
        self.journal.db.executescript(once.SCHEMA)
        self.tools = set()
        self.sentences, self.plain, self.items = (route or {}).get("rules"), None, {}
        self.keep, self.place, self.alone = (route or {}).get("keep", ()), (route or {}).get("cwd"), (route or {}).get("alone", ())
        self.bases = (route or {}).get("bases", ())
        self.stage = 0
        self.grant()

    def grant(self):
        self.expires = now() + 3600 if self.until is None else min(now() + 3600, self.until)
        if not self.owner or self.expires <= now():  # Nobody was let in, or the key has run out, so there is nothing to grant.
            return
        require(
            self.port.call(66, self.slot, self.owner, 8, now(), self.expires) == 1,
            "The kernel refused a grant",
        )

    def approved(self, call):
        """The policy names a tool with its exact arguments, or with "*" for any."""
        anything = {"name": call["name"], "arguments": "*"}
        return canonical(call) in self.approvals or canonical(anything) in self.approvals

    def within(self, small, large, asked):
        """Whether one amount is at most another, as the Rattle kernel sees it. It is the kernel's own comparison of a size with its limit."""
        args = (3, self.caller, self.caller, 1, 1, 1, small + 1, large + 1)  # One more on both sides, since a size is never nothing.
        verdict = self.port.call("sys_mcp_call", *args)
        if self.checked:
            check_antt(args, verdict)
        asked.append(args)
        return verdict == 1

    def busy(self, db, at):
        """Whether this minute is full. What the gate asked for itself counts too, also if the call was refused then."""
        return db.execute("SELECT COUNT(*) FROM gateway_calls WHERE started>? AND (admitted=1 OR facts LIKE '%\"asked\": [%')", (at - 60000,)).fetchone()[0] >= self.pace

    def asks(self, child, tool, given, read):
        """What a reading tool says now, for a limit that depends on it. Only the gate hears it, and the journal says that it asked."""
        if child is None:
            return ""
        read.append(tool)
        answer = exchange(child, {"jsonrpc": "2.0", "id": f"gate-{secrets.token_hex(4)}", "method": "tools/call", "params": {"name": tool, "arguments": given}}, 30)
        result = answer.get("result") or {}
        return "" if result.get("isError") else " ".join(p.get("text", "") for p in result.get("content", []) if isinstance(p, dict))

    def held(self):
        """What this conversation holds so far: the company's records, text from outside, or both.

        Text from outside can carry instructions, and no model reliably tells those from a person's. So once both are there,
        nothing is sent to a remote connection without a person, and once text from outside is, no record is changed without one.
        """
        if self.run is None:
            return set()
        rows = self.journal.db.execute("SELECT DISTINCT server FROM gateway_calls WHERE run=? AND admitted=1", (self.run,))
        # Telling a connection what it said itself gives nothing away.
        return self.seen.union(*({"outside"} if server == self.server and server != "documents" else holds(server) for server, in rows))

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
                110,  # A server's first start can include a download.
            )
            if "error" in reply:
                return reply
            result = reply["result"]
            require("tools" in result["capabilities"])
            require(result["protocolVersion"] in VERSIONS)
            self.stage = 1
            result["capabilities"] = {"tools": {}}
            if self.pins is not None:  # What a server says to the model here, nobody has looked at.
                reply["result"] = {k: result[k] for k in ("protocolVersion", "capabilities")} | {"serverInfo": {"name": self.server, "version": "1"}}
            return reply
        require(self.stage == 2)
        if self.security:
            if self.security_db is None:
                self.security_db = self.security.open()
            if self.security.stopped(self.security_run, self.server, req.get("params") or {},
                                     connection=self.security_db):
                return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32003, "message": "Run stopped."}}
        if method == "tools/list":
            cursor = req.get("params", {}).get("cursor")
            params = {} if cursor is None else {"cursor": cursor}
            reply = exchange(
                child, {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}
            )
            if "error" in reply:
                return reply
            if cursor is None:
                self.tools = set()
            if self.pins is not None:  # One that changed since a person looked at it isn't even shown to the model.
                reply["result"]["tools"] = [{k: t[k] for k in PINNED if k in t} for t in reply["result"]["tools"] if self.pins.get(t["name"]) == pin(t)]
            self.tools |= {item["name"] for item in reply["result"]["tools"]}
            if self.sentences is not None:
                self.items = {**({} if cursor is None else self.items), **{t["name"]: t for t in reply["result"]["tools"]}}
                self.plain = None  # If the sentences no longer fit the tools, nothing is let through.
                self.plain = None if reply["result"].get("nextCursor") else plain.Rules(self.sentences, list(self.items.values()), self.journal.db, self.server, self.keep, self.place, self.alone, self.bases)
                if self.plain:
                    reply["result"]["tools"] = [t for t in reply["result"]["tools"] if self.plain.shows(t["name"])]
            self.reads |= {item["name"] for item in reply["result"]["tools"] if (item.get("annotations") or {}).get("readOnlyHint") is True}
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
            and (self.until is None or now() < self.until)
            and self.slot < 63
            and self.owner
            and self.port.call(68, self.slot, self.owner, 8, self.expires - 1) == 1
        ):
            self.slot += 1
            if self.app is None:
                self.owner = self.caller = self.slot + 1
            self.grant()
        active = self.port.call(68, self.slot, self.caller, 8, now())
        halted = self.halt is not None and self.halt.exists()
        steered = call["name"] in self.changes and "outside" in self.held()
        fits, broken, notes, limits, read = self.approved(call), None, None, [], []
        if self.sentences is not None and not halted and call["name"] in self.tools:
            # A server is only asked for a call that everything else would let through.
            ready = active == 1 and self.caller == self.owner and not steered and len(raw) <= LIMIT and not self.busy(self.journal.db, time.time_ns() // 1000000)
            fits, broken, notes = self.plain.allows(call, lambda small, large: self.within(small, large, limits), lambda tool, given: self.asks(child, tool, given, read) if ready else "") if self.plain else (False, None, None)
        approved = int(fits and not halted and not steered)
        released, mixed, flow = 1, 1, None
        if self.flow is not None:
            private, remote, consent = self.flow
            mixed = int(remote and not private and len(self.held()) == 2)
            flow = (private | mixed, remote, consent)
            released = self.port.call("release_data", *flow)
            if self.checked:
                check_antt(flow, released, "release_data")
        args = (  # Kept in the journal, so that the same question can be put to the kernel again.
            3,
            self.caller,
            self.owner,
            int(call["name"] in self.tools),
            active,
            approved & released,
            len(raw),
            LIMIT,
        )
        verdict = self.port.call("sys_mcp_call", *args)
        if self.checked:
            check_antt(args, verdict)
        digest = hashlib.sha256(raw).hexdigest()
        uid = self.journal.reserve(f"{self.server}:{digest}", 0, 0)
        tool = (
            call["name"]
            if call["name"] in self.tools
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", call["name"])
            else "unknown"
        )
        changing = call["name"] not in self.reads
        if verdict == 1 and changing:
            self.look(child, tool)
        source = "Policy replay" if child is None else client_label()
        at, fast, unsure, said = time.time_ns() // 1000000, False, False, verdict
        with self.journal.txn() as db:  # Counted and written in one step, so gates that work side by side share one limit.
            if verdict == 1 and not all([self.plain.book(db, note) for note in notes or ()]):
                verdict = 0
            if verdict == 1 and child is not None:
                fast = self.busy(db, at)
                verdict = 0 if fast else 1
            if verdict == 1 and changing and once.waiting(db, self.server, tool):
                unsure, verdict = True, 0
            why = None if verdict == 1 else next(name for name, true in (
                ("stopped", halted),
                ("pace", fast),
                ("unsure", unsure),
                ("app", self.caller != self.owner),
                ("expired", self.until is not None and now() >= self.until),
                ("steered", steered),
                ("mixed", released != 1 and mixed and call["name"] in self.tools),
                ("private", released != 1),
                ("tool", call["name"] not in self.tools),
                ("permission", True),
            ) if true)
            facts = json.dumps({"call": args, "flow": flow, "said": said, "checked": self.checked, **({"limits": limits} if limits else {}), **({"asked": read} if read else {}), "released": released if flow else None, "why": why, **({"changes": True, "gate": os.getpid()} if changing else {})})
            row = (uid, at, self.server, tool, source, verdict, self.app, self.run, facts)
            last = db.execute("SELECT link FROM gateway_calls ORDER BY rowid DESC LIMIT 1").fetchone()
            db.execute("INSERT INTO gateway_calls(uid,started,server,tool,source,admitted,app,run,facts,link) VALUES(?,?,?,?,?,?,?,?,?,?)", (*row, chain(last and last[0], *row)))
            # Counted beside the rows, so that rows missing at the end show too.
            db.execute("INSERT INTO counters VALUES('decisions',1) ON CONFLICT(domain) DO UPDATE SET value=value+1")
        if verdict != 1:
            self.journal.transition(uid, 1, 4, 0)
            why = f"RattleOS refused. {broken}" if why == "permission" and broken else REFUSED[why].format(pace=self.pace)
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32003, "message": why}}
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
            # The company's records write this number down together with the change, so that they can say later if it happened.
            answer = exchange(child, {**packet, "params": {**call, "_meta": {once.CALL: uid}}} if self.server == "business" else packet, 120)
            ok = "result" in answer and not answer["result"].get("isError", False)
            if not ok and changing and once.UNKNOWN in ((answer.get("result") or {}).get("_meta") or answer.get("error", {}).get("data") or {}):
                self.journal.transition(uid, 2, 6)
                once.keep(self.journal, uid, call)
                said = answer["error"]["message"] if "error" in answer else " ".join(p.get("text", "") for p in answer["result"].get("content", []))
                return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32004, "message": f"{said} {UNSURE}"}}
            state = 3 if ok else 4
            require(transition(state) == state)
        except BaseException as error:
            self.journal.transition(uid, 2, 6)
            if changing:
                once.keep(self.journal, uid, call)
            if not isinstance(error, (OSError, EOFError, ValueError)):
                raise
            self.over = True  # Its answer could still come, and would then be taken for the answer to something else.
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32004, "message": UNSURE if changing else "No answer came."}}
        self.journal.transition(uid, 2, state, 0 if ok else None)
        return answer

    def look(self, child, tool):
        """The company's records know which calls they carried out. Whatever they say no to can't happen any more, however late it comes."""
        if self.server != "business" or child is None:
            return
        for one in once.waiting(self.journal.db, self.server, tool):
            said = exchange(child, {"jsonrpc": "2.0", "id": f"look-{one['id']}", "method": once.ASK, "params": {"id": one["id"]}})
            if type((said.get("result") or {}).get("happened")) is bool:
                once.settle(self.journal, one["id"], said["result"]["happened"])


def timeout(*_):
    raise TimeoutError("MCP timeout")


def main(gate_factory=Gate):
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("server")
    parser.add_argument("--host-projection", action="store_true")
    parser.add_argument("--errors", action="store_true", help="show what the server itself prints")
    parser.add_argument("--app", type=int, help="the desktop app that this gate works for")
    parser.add_argument("--security-run", help="check revocation on a separately approved single call")
    parser.add_argument("--run", help="the conversation that this gate works for")
    parser.add_argument("--seen", choices=("records", "outside"), nargs="*", default=(), help="what that conversation already holds")
    args = parser.parse_args()
    routes = parse(args.config.read_bytes())  # An approved call may hold decimals.
    if args.server not in routes:
        parser.error(f"No route for {args.server}")
    cfg = routes[args.server]
    if cfg.get("until") is not None and now() >= cfg["until"]:  # Its key isn't even read.
        parser.error("The key of this connection has run out. Enter a new one in Tools")
    if ("apps" in cfg) != (args.app is not None):
        parser.error("This route needs an app" if "apps" in cfg else "This route has no apps")
    try:
        keys = {name: vault.get(reference) for name, reference in cfg.get("secrets", {}).items()}
    except ValueError as error:
        parser.error(str(error))
    binary = ROOT / (
        ".build/host/policy-host"
        if args.host_projection
        else "bazel-bin/runtime/rattleos_runtime"
    )
    if not binary.is_file():
        parser.error(f"Missing gate runtime {binary}. No backend started.")
    signal.signal(signal.SIGALRM, timeout)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # A call that is under way is written down as not known.
    journal = Journal(args.config.parent / "audit.sqlite")
    with contextlib.ExitStack() as stack:
        port = stack.enter_context(contextlib.closing(Port(binary, secrets.randbits(52) + 1, 0)))
        gate = gate_factory(port, journal, args.server, cfg["allow"], *([args.app] if "apps" in cfg else [None]), route=cfg, halt=args.config.parent / HALT, run=args.run, seen=args.seen)
        if args.security_run and not args.run:
            gate.security_run = args.security_run

        def close_security():
            if getattr(gate, "security_db", None) is not None:
                gate.security_db.close()

        stack.callback(close_security)
        env = {
            "PATH": os.defpath + ":/opt/homebrew/bin:/usr/local/bin",
            "HOME": str(args.config.parent),
            "PYTHONDONTWRITEBYTECODE": "1",
            **cfg.get("env", {}),
            **keys,
        }
        argv, place = cfg["argv"], cfg.get("cwd") or args.config.parent
        if "cell" in cfg:
            # A folder that is there only for this run. The program never sees the one that holds the rules and the journal.
            own = stack.enter_context(tempfile.TemporaryDirectory(prefix="rattleos-cell-"))
            argv, place = cell.wrap(cfg["cell"], argv, own), own
            gate.security.leave(own)
            env.update(TMPDIR=own, **({} if cfg["cell"].get("loose") else {"HOME": own}))
        child = subprocess.Popen(
            argv,
            cwd=place,
            env=env,
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None if args.errors else subprocess.DEVNULL,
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
                if gate.over:
                    break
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
