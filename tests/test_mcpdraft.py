"""Read-only generated MCP and safe spoken/typed task routing."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from apps import mcpdraft
from launcher import voice
from launcher.policy import HOST

ROOT = Path(__file__).resolve().parents[1]


class Draft(unittest.TestCase):
    def test_data_is_inert_and_tool_is_read_only(self):
        payload = {"message": "\"; import os; os.system('not a command') #", "count": 3}
        report = mcpdraft.build({"name": "get_example", "description": "Approved data", "data": json.dumps(payload)})
        self.assertEqual(len(report["checks"]), 5)
        for name, data in (("delete_everything", "{}"), ("get_example", "NaN"), ("get_example", "23"), ("get_example", "{")):
            with self.assertRaises(ValueError):
                mcpdraft.build({"name": name, "description": "Example", "data": data})

    @unittest.skipUnless(HOST.is_file(), "needs make host")
    def test_generated_server_runs_behind_real_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            source = here / "server.py"
            source.write_text(mcpdraft.build({"name": "get_example", "description": "Approved data", "data": '{"count":3}'})["source"])
            rules = here / "rules.txt"
            rules.write_text("It may use get_example.\n")
            command = [sys.executable, str(ROOT / "gate.py"), "--home", tmp, str(rules), "--", sys.executable, str(source)]
            subprocess.run([*command[:2], "--show", *command[2:]], check=True, capture_output=True, timeout=30)
            reqs = [{"id": 1, "method": "initialize"}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
                    {"id": 3, "method": "tools/call", "params": {"name": "get_example", "arguments": {}}},
                    {"id": 4, "method": "tools/call", "params": {"name": "delete_everything", "arguments": {}}}]
            out = subprocess.run(command, input="".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in reqs),
                                 capture_output=True, text=True, timeout=30, check=True)
            results = {r["id"]: r for r in map(json.loads, out.stdout.splitlines()) if "id" in r}
            self.assertEqual(json.loads(results[3]["result"]["content"][0]["text"]), {"count": 3})
            self.assertIn("error", results[4])

    def test_openbb_prices_are_typed_sorted_and_limited_to_approved_columns(self):
        day = dict(date="2026-12-10", open=12, low=11, high=14, close=13, volume=None)
        source = dict(symbol="DEMO", provider="sample", currency="USD",
                      results=[dict(day, date="2026-12-11", volume=0, note="private note"), day])
        def build(data):
            return mcpdraft.build(dict(name="get_prices", description="Historical snapshot", format="openbb-daily", data=json.dumps(data)))
        report = build(source)
        prices = report["prices"]
        self.assertFalse(prices["live"])
        self.assertEqual(prices["first"], day["date"])
        self.assertEqual(prices["last"], "2026-12-11")
        self.assertEqual(prices["rows"][0], day)
        self.assertEqual(prices["rows"][1]["volume"], 0)
        self.assertNotIn("private note", report["source"])
        for change in [dict(date="2026-02-30"), dict(close=True), dict(close="12"), dict(open=15), dict(low=-1),
                       dict(high=10), dict(volume=-1), dict(symbol="MIXED"), dict(currency="EUR"), dict(provider="other"),
                       dict(close=float("inf")), dict(note={"password": "fixture"})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                build(dict(source, results=[dict(day, **change)]))
        for change in [dict(results=[]), dict(results=[day, day]), dict(warnings=["incomplete"]), dict(interval="1h"),
                       dict(currency=""), dict(symbol=None), dict(provider=""), dict(results=[day] * 1001)]:
            with self.assertRaises(ValueError):
                build(dict(source, **change))
        with self.assertRaises(ValueError):
            mcpdraft.build(dict(name="get_prices", description="Daily", data='{"amount":1,"amount":2}'))

    def test_creation_goals_are_drafts_not_commands(self):
        for phrase in ("Make a ticketing system", "Could you build a help desk"):
            r = voice.understand(phrase, {})
            self.assertEqual(r["kind"], "solve")
            self.assertTrue(r["explicit_build"])
        for phrase in ("Build an MCP", "build an M C P", "create a Model Context Protocol server"):
            self.assertEqual(voice.understand(phrase, {})["app"], "mcpdraft")
        r = voice.understand("Automate my emails", {})
        self.assertEqual(r["kind"], "choose")
        self.assertEqual(r["options"][0]["then"]["app"], "mailreport")
        self.assertTrue(all(o["then"]["kind"] == "solve" for o in r["options"][1:]))
        self.assertEqual(voice.understand("Don't build an MCP", {})["kind"], "stop")
