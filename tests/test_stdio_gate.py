"""Gate regressions using a recording worker, never a live tool."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from infra.core import Journal, Port
from infra import stdio_gate
from infra.stdio_gate import Gate, check_antt, SERVERS


class GateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Journal(Path(tmp.name) / "audit.sqlite")
        self.addCleanup(self.db.db.close)
        self.port = Port(os.environ["RATTLEOS_TEST_BINARY"], 31, 0)
        self.addCleanup(self.port.close)
        self.call = dict(name="list_allowed_directories", arguments={})
        self.req = dict(jsonrpc="2.0", id=1, method="tools/call", params=self.call)
        self.exchange = self.enter_mock()

    def enter_mock(self):
        fake = patch(
            "infra.stdio_gate.exchange",
            return_value=dict(jsonrpc="2.0", id=1, result={"content": []}),
        )
        self.addCleanup(fake.stop)
        return fake.start()

    def gate(self, name, approvals):
        g = Gate(self.port, self.db, name, approvals)
        g.stage = 2
        g.tools = {self.call["name"]}
        return g

    def test_all_five_default_deny(self):
        for name in SERVERS:
            answer = self.gate(name, []).handle(None, self.req)
            self.assertEqual(answer["error"]["code"], -32003)
        self.exchange.assert_not_called()

    def test_approval_bound_to_arguments_and_grant(self):
        gate = self.gate("filesystem", [self.call])
        bad = dict(self.req, params=dict(self.call, arguments={"extra": True}))
        self.assertIn("error", gate.handle(None, bad))
        self.assertIn("result", gate.handle(None, self.req))
        self.port.call(67, gate.slot)
        self.assertIn("error", gate.handle(None, self.req))
        self.exchange.assert_called_once()
        self.assertEqual(
            self.db.db.execute("SELECT phase FROM audit ORDER BY seq").fetchall(),
            [(1,), (4,), (1,), (2,), (3,), (1,), (4,)],
        )

    def test_false_grant_rejected_by_antt(self):
        with self.assertRaises(subprocess.CalledProcessError):
            check_antt((3, 1, 1, 0, 1, 1, 40, 16384), 1)

    def test_damaged_release_blocks_dispatch_even_on_first_call(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "release-files.json").write_text("[]")
            checker = root / "antt"
            with patch.multiple(stdio_gate, ROOT=root, EXPECTED=root / "expected", CHECKER=checker):
                for state in ("missing", "not executable", "symlink"):
                    if state == "not executable":
                        checker.touch(mode=0o600)
                    if state == "symlink":
                        checker.unlink()
                        checker.symlink_to(sys.executable)
                    with self.subTest(state=state), self.assertRaisesRegex(PermissionError, "release proof checker"):
                        self.gate("filesystem", [self.call])
                self.assertFalse((root / "expected").exists())
                self.exchange.assert_not_called()

    def test_no_dispatch_on_antt_failure(self):
        gate = self.gate("filesystem", [self.call])
        with patch(
            "infra.stdio_gate.check_antt", side_effect=TimeoutError
        ), self.assertRaises(TimeoutError):
            gate.handle(None, self.req)
        self.exchange.assert_not_called()

    def test_any_arguments_only_where_the_policy_says_so(self):
        gate = self.gate("jira", [dict(name=self.call["name"], arguments="*")])
        for arguments in ({}, {"path": "a"}, {"size": 0.5}):
            self.assertIn("result", gate.handle(None, dict(self.req, params=dict(self.call, arguments=arguments))))
        gate.tools.add("other")
        self.assertIn("error", gate.handle(None, dict(self.req, params=dict(name="other", arguments={}))))

    def test_kernel_denies_a_long_request(self):
        gate = self.gate("filesystem", [dict(name=self.call["name"], arguments="*")])
        long = dict(self.call, arguments=dict(text="x" * stdio_gate.LIMIT))
        self.assertIn("error", gate.handle(None, dict(self.req, params=long)))
        self.exchange.assert_not_called()

    def test_grant_is_renewed_but_not_after_a_revocation(self):
        gate = self.gate("filesystem", [self.call])
        start = stdio_gate.now()
        with patch.object(stdio_gate, "now", return_value=start + 3700):
            self.assertIn("result", gate.handle(None, self.req))
            self.port.call(67, gate.slot)
            self.assertIn("error", gate.handle(None, self.req))
        with patch.object(stdio_gate, "now", return_value=start + 9000):
            self.assertIn("error", gate.handle(None, self.req))

    def test_late_cancellation_is_ignored(self):
        self.assertIsNone(self.gate("git", []).handle(None, dict(jsonrpc="2.0", method="notifications/cancelled")))

    def test_real_process_end_to_end(self):
        if not (stdio_gate.ROOT / ".build/host/policy-host").is_file():
            self.skipTest("Needs the host projection")
        with tempfile.TemporaryDirectory() as tmp:
            routes = Path(tmp) / "routes.json"
            argv = [sys.executable, str(Path(__file__).with_name("echo_server.py"))]
            allow = [dict(name="add", arguments="*")]
            routes.write_text(json.dumps(dict(yes=dict(argv=argv, allow=allow), no=dict(argv=argv, allow=[]))))
            lines = [
                dict(id=1, method="initialize", params={}),
                dict(method="notifications/initialized"),
                dict(id=2, method="tools/list"),
                dict(id=3, method="tools/call", params=dict(name="add", arguments=dict(a=1.5, b=2))),
            ]
            answers = {}
            for server in ("yes", "no"):
                done = subprocess.run(
                    [sys.executable, str(stdio_gate.ROOT / "mcp_gate.py"), str(routes), server, "--host-projection"],
                    input="".join(json.dumps(dict(line, jsonrpc="2.0")) + "\n" for line in lines),
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                answers[server] = json.loads(done.stdout.splitlines()[-1])
        self.assertEqual(answers["yes"]["result"]["content"][0]["text"], "3.5")
        self.assertIn("denied", answers["no"]["error"]["message"])
