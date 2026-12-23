"""Only the trusted supervisor may construct a SnapshotGate."""

import hashlib, os, secrets, selectors, subprocess, time, threading
from pathlib import Path
from .core import require, canonical, decode
from .shield import verify
from .token import fingerprint


class SnapshotGate:
    def __init__(self, port, journal, launcher, expected, subject, grant, approver):
        self.port, self.journal = port, journal
        self.launcher = Path(launcher).resolve(strict=True)
        self.expected, self.subject, self.grant, self.approver = (
            expected,
            subject,
            grant,
            approver,
        )
        self.lock = threading.RLock()
        self.pending = {}

    def prepare(self, snapshot):
        path = Path(snapshot).resolve(strict=True)
        require(path.is_file() and path.stat().st_size <= 8192)
        request = {
            "id": secrets.randbits(52) + 1,
            "subject": self.subject,
            "grant": self.grant,
            "boot": self.port.boot,
            "worker": self.expected,
            "snapshot": fingerprint(path),
            "resource": str(path),
            "expires": int(time.time()) + 60,
            "tool": "read_snapshot",
            "version": "2025-11-25",
            "arguments": {},
        }
        with self.lock:
            self.pending = {
                i: r for i, r in self.pending.items() if r["expires"] > time.time()
            }
            require(len(self.pending) < 64)
            self.pending[request["id"]] = request
        return canonical(request)

    def revoke(self):
        with self.lock:
            self.pending.clear()
            require(self.port.call(67, self.grant))

    def execute(self, displayed, approval):
        with self.lock:
            req = decode(displayed, 16384)
            require(
                canonical(req) == displayed and self.pending.pop(req["id"], None) == req
            )
            require(
                verify(
                    self.port,
                    self.approver,
                    b"RattleOS.MCP.v1\x00" + displayed,
                    approval,
                )
            )
            path = Path(req["resource"])
            require(
                fingerprint(self.launcher) == self.expected
                and fingerprint(path) == req["snapshot"]
            )
            now = int(time.time())
            d = req["id"]
            require(self.port.call(68, self.grant, self.subject, 8, now))
            require(self.port.call("approve_call", 1, d, d, 1, now, req["expires"]))
            require(
                self.port.call(
                    "authorize_worker_launch", d, d, 1, 1, 1, req["expires"], now
                )
            )
            process = subprocess.Popen(
                [str(self.launcher), str(path), req["snapshot"]],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
                start_new_session=True,
                env={
                    k: os.environ[k]
                    for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
                    if k in os.environ
                },
            )
        deadline = time.monotonic() + 15

        def send(packet):
            line = canonical({"jsonrpc": "2.0", **packet}) + b"\n"
            require(len(line) <= 16384 and process.stdin.write(line) == len(line))

        def receive(expected):
            buf = bytearray()
            with selectors.DefaultSelector() as wait:
                wait.register(process.stdout, selectors.EVENT_READ)
                while not buf.endswith(b"\n"):
                    require(wait.select(max(0, deadline - time.monotonic())))
                    chunk = os.read(process.stdout.fileno(), 4096)
                    require(chunk and len(buf) + len(chunk) <= 65536)
                    buf.extend(chunk)
            reply = decode(bytes(buf))
            require(
                set(reply) == {"jsonrpc", "id", "result"}
                and reply["jsonrpc"] == "2.0"
                and reply["id"] == expected
            )
            return reply["result"]

        uid = None
        sent = False
        ticket = 0

        def transition(event, confirmed=1):
            return self.port.call(
                78,
                self.grant,
                self.subject,
                event,
                ticket,
                d,
                int(time.time()),
                req["expires"],
                confirmed,
            )

        try:
            ticket = self.journal.increment("mcp-ticket")
            send(
                {
                    "id": 0,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": req["version"],
                        "capabilities": {},
                        "clientInfo": {"name": "RattleOS", "version": "1"},
                    },
                }
            )
            ready = receive(0)
            require(
                ready["protocolVersion"] == req["version"]
                and "tools" in ready["capabilities"]
            )
            send({"method": "notifications/initialized"})
            require(
                self.port.call(
                    "bind_mcp_server",
                    20251125,
                    1,
                    1,
                    d,
                    d,
                    req["expires"],
                    int(time.time()),
                )
            )
            packet = {
                "id": d,
                "method": "tools/call",
                "params": {"name": req["tool"], "arguments": req["arguments"]},
            }
            with self.lock:
                now = int(time.time())
                active = self.port.call(68, self.grant, self.subject, 8, now)
                require(
                    self.port.call(
                        "sys_mcp_call",
                        3,
                        self.subject,
                        req["subject"],
                        active,
                        active,
                        1,
                        len(canonical(packet)),
                        16384,
                    )
                )
                uid = self.journal.reserve("mcp", 0, 0x7FFFFFFFFFFFFFFF)
                require(transition(1) == 1)
                self.journal.transition(uid, 1, 2)
                sent = True
                require(transition(2) == 2)
                send(packet)
            result = receive(d)
            require(result.get("isError") is False and len(result["content"]) == 1)
            content = result["content"][0]
            require(
                content["type"] == "text"
                and hashlib.sha256(content["text"].encode()).hexdigest()
                == req["snapshot"]
            )
            with self.lock:
                confirmed = transition(3)
                require(confirmed in (3, 7))
                self.journal.transition(uid, 2, 3, 0)
                uid = None
                require(confirmed == 3 and time.time() < req["expires"])
                return {"label": "UNTRUSTED_DATA", "text": content["text"]}
        except BaseException:
            if uid:
                if sent:
                    self.journal.transition(uid, 2, 6)
                else:
                    self.journal.transition(uid, 1, 4, 0)
                transition(5)
            raise
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, 9)
                except (ProcessLookupError, PermissionError):  # It has just ended by itself. macOS says it the second way.
                    pass
            process.wait()
            process.stdout.close()
            process.stdin.close()
