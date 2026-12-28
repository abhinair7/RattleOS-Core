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
