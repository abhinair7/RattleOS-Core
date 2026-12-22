"""Gate regressions using a recording worker, never a live tool."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from infra.core import Journal, Port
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

    def test_no_dispatch_on_antt_failure(self):
        gate = self.gate("filesystem", [self.call])
        with patch(
            "infra.stdio_gate.check_antt", side_effect=TimeoutError
        ), self.assertRaises(TimeoutError):
            gate.handle(None, self.req)
        self.exchange.assert_not_called()
