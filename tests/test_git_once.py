"""Exercise single-use dispatch without contacting Claude or a Git repository."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from infra.core import Journal, Port
from infra.git_once import GitOnce, issue, status_call


class OneStatus(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.journal = Journal(self.folder / "audit.sqlite")
        self.addCleanup(self.journal.db.close)
        self.port = Port(os.environ["RATTLEOS_TEST_BINARY"], 11, 0)
        self.addCleanup(self.port.close)
        self.gate = self.connection(self.port)
        self.call = status_call(self.folder)
        self.packet = dict(jsonrpc="2.0", id=1, method="tools/call", params=self.call)

    def connection(self, port):
        gate = GitOnce(port, self.journal, "git", [], folder=self.folder)
        gate.stage = 2
        gate.tools = {"git_status", "git_diff"}
        return gate

    def test_single_dispatch_across_reconnect(self):
        issue(self.folder, os.getppid(), self.folder)
        with patch(
            "infra.stdio_gate.exchange", return_value={"result": {"content": []}}
        ) as worker:
            self.assertIn("result", self.gate.handle(object(), self.packet))
            self.assertEqual(
                self.gate.handle(object(), dict(self.packet, id=2))["error"]["code"],
                -32003,
            )
            other = Port(os.environ["RATTLEOS_TEST_BINARY"], 12, 0)
            self.addCleanup(other.close)
            self.assertFalse(self.connection(other).approved(self.call))
            worker.assert_called_once()
        self.assertEqual(
            self.journal.db.execute("SELECT phase FROM audit ORDER BY seq").fetchall(),
            [(1,), (2,), (3,), (1,), (4,)],
        )

    def test_binding_and_deadline(self):
        self.assertFalse(self.gate.approved(self.call))
        with patch("infra.git_once.time.time", return_value=100):
            issue(self.folder, os.getppid(), self.folder)
        with patch("infra.git_once.time.time", return_value=101):
            self.assertFalse(self.gate.approved(status_call(self.folder / "other")))
            self.assertFalse(self.gate.approved(dict(self.call, name="git_diff")))
            with patch("infra.git_once.os.getppid", return_value=0):
                self.assertFalse(self.gate.approved(self.call))
        with patch("infra.git_once.time.time", return_value=130):
            self.assertFalse(self.gate.approved(self.call))
        self.assertFalse((self.folder / "spent").exists())

    def test_no_refund_after_uncertain_delivery(self):
        issue(self.folder, os.getppid(), self.folder)
        with patch("infra.stdio_gate.exchange", side_effect=TimeoutError) as worker:
            with self.assertRaises(TimeoutError):
                self.gate.handle(object(), self.packet)
            self.assertIn("error", self.gate.handle(object(), dict(self.packet, id=2)))
            worker.assert_called_once()
        with self.assertRaises(FileExistsError):
            issue(self.folder, os.getppid(), self.folder)
