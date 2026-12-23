"""A call that changes something and gets no answer: nothing like it is sent again until someone knows what became of it."""

import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from apps import business
from apps.web_api import answer as web
from infra import once, stdio_gate
from infra.core import Journal, Port
from infra.stdio_gate import Gate
from infra.web import Failed

PAY = {"name": "pay", "arguments": {"to": "Aquila", "amount": 120}}
LOOK = {"name": "balance", "arguments": {}}


class OnceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.journal = Journal(self.folder / "audit.sqlite")
        self.addCleanup(self.journal.db.close)
        fake = patch("infra.stdio_gate.exchange")
        self.exchange = fake.start()
        self.addCleanup(fake.stop)

    def gate(self, server="bank"):
        port = Port(os.environ["RATTLEOS_TEST_BINARY"], 31, 0)  # Each gate has a kernel of its own.
        self.addCleanup(port.close)
        gate = Gate(port, self.journal, server, [{"name": n, "arguments": "*"} for n in ("pay", "balance", "refund")], route={"reads": ["balance"]})
        gate.stage, gate.tools = 2, {"pay", "balance", "refund"}
        return gate

    def send(self, gate, call, says=None, child=None):
        self.exchange.side_effect = says if isinstance(says, BaseException) else None
        self.exchange.return_value = says or {"jsonrpc": "2.0", "id": 1, "result": {"content": []}}
        before = self.exchange.call_count
        return gate.handle(child, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": call}), self.exchange.call_count - before

    def test_no_answer_means_no_second_try(self):
        gate = self.gate()
        answer, sent = self.send(gate, PAY, TimeoutError("late"))
        self.assertEqual((sent, answer["error"]["code"], gate.over), (1, -32004, True))
        self.assertIn("nobody knows", answer["error"]["message"])
        later = self.gate()  # A restart, or another agent.
        for call in (PAY, {"name": "pay", "arguments": {"to": "Aquila", "amount": 120, "note": "again"}}):  # Other words don't help either.
            answer, sent = self.send(later, call)
            self.assertEqual(sent, 0)
            self.assertIn("A person has to look first", answer["error"]["message"])
        self.assertEqual(self.send(later, LOOK)[1], 1)  # Reading is always fine, and so is anything else.
        self.assertEqual(self.send(later, {"name": "refund", "arguments": {}})[1], 1)
        self.assertEqual([(w["tool"], w["call"]) for w in once.waiting(self.journal.db)], [("pay", PAY)])

    def test_a_persons_word_ends_it(self):
        for happened, phase in ((True, 3), (False, 4)):
            self.send(self.gate(), PAY, TimeoutError())
            one, = once.waiting(self.journal.db)
            once.settle(self.journal, one["id"], happened)
            self.assertEqual(self.journal.db.execute("SELECT phase FROM intents WHERE id=?", (one["id"],)).fetchone()[0], phase)
            self.assertEqual(self.journal.db.execute("SELECT count(*) FROM unsure").fetchone()[0], 0)
            with self.assertRaises(ValueError):
                once.settle(self.journal, one["id"], happened)
            self.assertEqual(self.send(self.gate(), PAY)[1], 1)
        held = b"".join(p.read_bytes() for p in self.folder.iterdir())
        self.assertNotIn(b"Aquila", held)  # What was sent is gone once somebody knows.

    def test_a_reading_call_may_be_asked_again(self):
        gate = self.gate()
        self.assertEqual(self.send(gate, LOOK, TimeoutError())[0]["error"]["message"], "No answer came.")
        self.assertEqual(once.waiting(self.journal.db), [])
        self.assertEqual(self.send(self.gate(), LOOK)[1], 1)

    def test_a_clear_no_isnt_doubt(self):
        no = {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "No such account"}], "isError": True}}
        self.assertEqual(self.send(self.gate(), PAY, no)[0], no)
        self.assertEqual(self.send(self.gate(), PAY)[1], 1)

    def test_our_own_adapters_say_when_it_may_have_arrived(self):
        for doubt in ({"result": {"content": [{"type": "text", "text": "bank.example didn't answer."}], "isError": True, "_meta": {once.UNKNOWN: True}}},
                      {"error": {"code": -32000, "message": "bank.example didn't answer.", "data": {once.UNKNOWN: True}}}):
            gate = self.gate()
            answer, _ = self.send(gate, PAY, {"jsonrpc": "2.0", "id": 1, **doubt})
            self.assertIn("bank.example didn't answer.", answer["error"]["message"])
            self.assertFalse(gate.over)
            self.assertEqual(self.send(gate, PAY)[1], 0)
            once.settle(self.journal, once.waiting(self.journal.db)[0]["id"], False)

    def test_a_web_address_that_never_answered(self):
        api = {"base": "https://bank.example", "operations": [{"name": "pay", "method": "POST", "path": "/pay", "fields": {}}]}
        for error, doubt in ((Failed("no line"), False), (Failed("cut off", sent=True), True), (Failed("error 500", 500, True), True)):
            with patch("apps.web_api.Call", side_effect=error):
                self.assertEqual(once.UNKNOWN in web(api, "tools/call", {"name": "pay"}, None).get("_meta", {}), doubt)

    def test_the_records_know_it_themselves(self):
        file = self.folder / "company.sqlite"
        business.start(file, "Acme")
        business.run(file, "add_customer", {"name": "Aquila", "contact": "Ana", "email": "a@b.example"}, who="assistant", call="a" * 32)
        self.assertTrue(business.happened(file, "a" * 32))
        self.assertFalse(business.happened(file, "b" * 32))
        with self.assertRaises(business.Refused):  # It comes after all, but it was called off.
            business.run(file, "add_customer", {"name": "Late", "contact": "Ana", "email": "a@b.example"}, who="assistant", call="b" * 32)
        self.assertEqual([c["name"] for c in business.run(file, "customers", {})], ["Aquila"])

    def test_the_gate_asks_the_records_first(self):
        gate = self.gate("business")
        self.send(gate, PAY, TimeoutError())
        self.exchange.reset_mock(side_effect=True)
        asked = []

        def says(_, packet, *more):
            asked.append(packet["method"])
            return {"jsonrpc": "2.0", "id": packet["id"], "result": {"happened": False} if packet["method"] == once.ASK else {"content": []}}

        self.exchange.side_effect = says
        answer = self.gate("business").handle(object(), {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": PAY})
        self.assertIn("result", answer)
        self.assertEqual(asked, [once.ASK, "tools/call"])

    def test_cut_off_in_the_middle(self):
        """A real gate that ends while the call is under way, politely or not. A call that was never sent leaves nothing behind."""
        if not (stdio_gate.ROOT / ".build/host/policy-host").is_file():
            self.skipTest("Needs the host projection")
        for way in (signal.SIGTERM, signal.SIGKILL):
            with self.subTest(way.name), tempfile.TemporaryDirectory() as tmp:
                sent, routes = Path(tmp) / "sent", Path(tmp) / "routes.json"
                routes.write_text(json.dumps({"bank": {"argv": [sys.executable, str(Path(__file__).with_name("silent_server.py")), str(sent)], "allow": [{"name": "pay", "arguments": "*"}]}}))
                words = [sys.executable, str(stdio_gate.ROOT / "mcp_gate.py"), str(routes), "bank", "--host-projection"]
                lines = [{"id": 1, "method": "initialize", "params": {}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"}, {"id": 3, "method": "tools/call", "params": PAY}]
                say = "".join(json.dumps({**line, "jsonrpc": "2.0"}) + "\n" for line in lines)
                child = subprocess.Popen(words, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
                child.stdin.write(say)
                child.stdin.flush()
                for _ in range(200):
                    if sent.exists():
                        break
                    time.sleep(0.05)
                child.send_signal(way)
                child.wait(10)
                child.stdin.close()
                with sqlite3.connect(Path(tmp) / "audit.sqlite") as db:
                    one, = once.waiting(db)
                db.close()
                self.assertEqual((one["tool"], one["call"]), ("pay", PAY if way == signal.SIGTERM else None))
                done = subprocess.run(words, input=say, capture_output=True, text=True, timeout=30)
                self.assertIn("A person has to look first", done.stdout.splitlines()[-1])
                self.assertEqual(sent.read_text(), "x")  # It went out once.


if __name__ == "__main__":
    unittest.main()
