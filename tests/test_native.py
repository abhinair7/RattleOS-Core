"""The assistant on a model of the company's own, with nothing else installed: no Claude Code, no internet. A stand-in plays the model."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from apps import business
from launcher import __main__ as launcher, bases, native, placement
from tests import test_agents, test_documents

MANUAL = test_agents.MANUAL
Model = test_agents.Model


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class Assistant(test_agents.Stage, test_documents.Case):
    def setUp(self):
        super().setUp()
        self.stage()
        nothing = patch.dict(os.environ, {"PATH": "/usr/bin:/bin"})  # Neither Claude Code nor Ollama's command is there.
        nothing.start()
        self.addCleanup(nothing.stop)

    def say(self, text, script, **body):
        Model.script, Model.asked = list(script), []
        self.desk.ask({"text": text, "model": "here", "anyway": True, **body})
        self.until(lambda: not self.desk.busy)
        self.assertFalse(self.desk.chat[-1].get("failed"), self.desk.chat[-1]["text"])
        return self.desk.chat[-1]

    def offered(self, turn=0):
        return [t["function"]["name"] for t in Model.asked[turn][2]["tools"]]

    def test_it_looks_things_up_through_the_gate(self):
        said = self.say("Which orders are late?", [[("business__orders", {})], "None is late."])
        self.assertEqual((said["text"], [s["label"] for s in said["steps"]]), ("None is late.", ["Look up orders"]))
        held = [m for m in Model.asked[1][2]["messages"] if m["role"] == "tool"][0]["content"]
        self.assertIn('"customer"', held)
        self.assertEqual(Model.asked[0][0], "/api/chat")

    def test_a_change_waits_for_a_person(self):
        product = business.run(self.desk.file, "products", {})[0]
        said = self.say(f"Set the stock of {product['name']} to 40", [[("business__set_stock", {"product": product["name"], "stock": 40})], "It waits for you."])
        card = self.desk.view()["cards"][-1]
        self.assertEqual((said["text"], card["state"], card["name"]), ("It waits for you.", "waiting", "set_stock"))
        self.assertEqual(business.run(self.desk.file, "products", {})[0]["stock"], product["stock"])
        self.desk.decide({"id": card["id"], "approve": True})
        self.assertEqual([p["stock"] for p in business.run(self.desk.file, "products", {}) if p["id"] == product["id"]], [40])

    def test_only_what_fits_is_offered_and_more_can_be_asked_for(self):
        self.say("Set the stock of the wheel to 40", [[("find_tools", {"words": "mark an invoice as paid"})], "Done."])
        first, second = set(self.offered()), set(self.offered(1))
        self.assertTrue({"business__orders", "business__products", "business__set_stock", "find_tools"} <= first)
        self.assertNotIn("business__mark_paid", first)
        self.assertIn("business__mark_paid", second)
        self.assertTrue(first <= second)
        self.assertLess(len(first), 40)

    def test_a_document_is_cited(self):
        ident = self.add("mill.txt", MANUAL)
        self.docs.govern({"id": ident, "apps": ["assistant"], "stays": True})
        said = self.say("What bearing does mill 2 take?", [[("documents__search_documents", {"query": "bearing mill 2"})], "It takes SKF-7014 [1]."])
        self.assertEqual([s["label"] for s in said["steps"]], ["Search the documents"])
        self.assertIn("SKF-7014", str(Model.asked[1][2]["messages"]))

    def test_what_a_window_shows_is_enough(self):
        said = self.say("Which mill is hotter?", ["Mill 2."], screen={"window": "production", "name": "Production", "text": "Mill 1 71 C. Mill 2 88 C.", "picked": ""})
        self.assertEqual((said["text"], said["saw"]), ("Mill 2.", True))
        self.assertFalse(Model.asked[0][2].get("tools"))

    def test_a_model_that_fails_says_so(self):
        Model.script, Model.asked = [500, 500, 500], []
        self.desk.ask({"text": "Which orders are late?", "model": "here", "anyway": True})
        self.until(lambda: not self.desk.busy)
        self.assertTrue(self.desk.chat[-1]["failed"])
        self.assertTrue(self.desk.chat[-1]["text"])


class Models(unittest.TestCase):
    ROWS = [{"name": "qwen2.5:7b", "size": 10**9, "capabilities": ["completion", "tools"]}, {"name": "tiny:1b", "size": 10**9, "capabilities": ["completion"]},
            {"name": "embed:1b", "size": 10**9, "capabilities": ["embedding"]}, {"name": "far:cloud", "size": 10**9, "remote_host": "https://ollama.com", "capabilities": ["completion"]}]

    def listed(self, programs, routed=True):
        policy = type("Policy", (), {"devices": staticmethod(lambda: [{"id": "metal", "gb": 16}])})
        with patch.object(launcher, "POLICY", policy), patch.object(launcher, "routed", lambda: routed), patch.object(placement, "_models", lambda kind: self.ROWS), patch.object(launcher.shutil, "which", lambda name, **_: f"/bin/{name}" if name in programs else None):
            return launcher.list_assistant_models()

    def test_models_here_need_no_other_program(self):
        found = self.listed([])
        self.assertEqual([m["id"] for m in found], ["qwen2.5:7b", "tiny:1b"])
        self.assertEqual([m.get("tools", True) for m in found], [True, False])
        self.assertTrue(self.listed(["claude"])[0]["cloud"])
        self.assertEqual(self.listed(["claude"], routed=False)[0]["id"], "qwen2.5:7b")  # Without a network, a model here comes first.

    def test_ollama_that_is_off_is_no_error(self):
        def off(kind):
            raise ValueError("Ollama isn't running")
        with patch.object(placement, "_models", off):
            self.assertEqual(placement.held(), [])

    def test_only_an_ollama_on_this_computer_is_taken(self):
        ask = "import sys; sys.path.insert(0, sys.argv[1]); from launcher import placement; print(placement.OLLAMA)"
        for given, wanted in (("", "http://127.0.0.1:11434"), ("127.0.0.1:4300", "http://127.0.0.1:4300"), ("evil.example.com:80", "http://127.0.0.1:11434"), ("0.0.0.0", "http://127.0.0.1:11434")):
            done = subprocess.run([sys.executable, "-c", ask, str(Path(__file__).resolve().parents[1])], env={**os.environ, "OLLAMA_HOST": given}, capture_output=True, text=True, check=True)
            self.assertEqual(done.stdout.strip(), wanted, given)


class Told(unittest.TestCase):
    def test_what_the_agent_does_for_itself_is_left_out(self):
        lines = [{"room": 1}, {"step": {"id": "1", "tool": "find_tools"}}, {"step": {"id": "2", "tool": "business__orders", "input": {"a": 1}}}, {"done": {"id": "2", "state": "refused", "said": "no"}}, {"answer": "x", "read": 3, "wrote": 4}]
        said = [json.loads(l) for l in native.told(map(json.dumps, lines))]
        used = [m["message"]["content"][0] for m in said if m["type"] == "assistant"]
        self.assertEqual([(u["name"], u["input"]) for u in used], [("mcp__business__orders", {"a": 1})])
        self.assertTrue([m for m in said if m["type"] == "user"][0]["message"]["content"][0]["is_error"])
        self.assertEqual((said[-1]["result"], said[-1]["usage"]["output_tokens"]), ("x", 4))


if __name__ == "__main__":
    unittest.main()
