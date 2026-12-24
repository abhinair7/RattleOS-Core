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
        self.assertIn("one record: id, customer", held)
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

    def test_a_small_model_gets_one_list_that_never_changes(self):
        self.desk.models = lambda: [{"id": "qwen2.5:small", "label": "Small", "cloud": False}]
        call = '<tool_call>\n{"name": "%s", "arguments": %s}\n</tool_call>'
        product = business.run(self.desk.file, "products", {})[0]
        said = self.say(f"The shelf has 40 of {product['name']}", [call % ("products", '{"search?": ""}'), call % ("set_stock", json.dumps({"product": product["name"], "stock": "40"})), "It waits for you."], model="qwen2.5:small")
        first, second, third = (body for _, _, body in Model.asked)
        self.assertNotIn("tools", first)  # They stand in its rules, each in one line, and it writes its calls into its answer.
        rules = first["messages"][0]["content"]
        for line in ("\nset_stock(product, stock) Set how many", "\norders(search?, status?: open|shipped|cancelled) Orders with their lines", "\ncreate_order(customer, due?, lines: [{product, quantity}]"):
            self.assertIn(line, rules)
        self.assertEqual({rules}, {b["messages"][0]["content"] for b in (second, third)})  # So a server reads it once.
        self.assertEqual([m["role"] for m in third["messages"]], ["system", "user", "assistant", "user", "assistant", "user"])
        self.assertIn('{"name": "set_stock", "arguments": {', third["messages"][4]["content"])
        self.assertTrue(third["messages"][5]["content"].startswith("<tool_response>"))
        # The gate sees the whole name and values of the right kind, and keeps the change for a person.
        card = self.desk.view()["cards"][-1]
        self.assertEqual((said["text"], card["state"], card["name"], [s["label"] for s in said["steps"]]), ("It waits for you.", "waiting", "set_stock", ["Look up stock", "Change a stock count"]))
        self.desk.decide({"id": card["id"], "approve": True})
        self.assertEqual([p["stock"] for p in business.run(self.desk.file, "products", {}) if p["id"] == product["id"]], [40])

    def test_a_call_that_cannot_be_read_does_nothing(self):
        self.desk.models = lambda: [{"id": "qwen2.5:small", "label": "Small", "cloud": False}]
        said = self.say("Ship order 47", ["<tool_call>\nship it\n</tool_call>", "I shipped it."], model="qwen2.5:small")
        self.assertIn("can't be read", Model.asked[1][2]["messages"][-1]["content"])
        self.assertEqual((said["steps"], self.desk.view()["cards"]), ([], []))

    def test_what_a_model_made_up_reaches_no_record(self):
        made_up = {"name": "Red River Pumps", "contact": "Jane Doe", "email": "jane@redriver.example", "phone": "555-0123"}
        said = self.say("Red River Pumps just became a client", [[("business__add_customer", made_up)], "It waits for you."])
        card = self.desk.view()["cards"][-1]
        self.assertEqual((said["text"], [n["field"] for n in card["left"]], card["doubt"]), ("It waits for you.", ["contact", "email", "phone"], []))
        self.assertNotIn("Jane", str(card["details"]) + str(card["touched"]))
        self.assertIn("left out what nobody had said (contact, email, phone)", Model.asked[1][2]["messages"][-1]["content"])
        self.desk.decide({"id": card["id"], "approve": True})
        [row] = business.run(self.desk.file, "customers", {"search": "Red River"})
        self.assertEqual((row["contact"], row["email"], row["phone"]), ("", "", ""))

    def test_an_error_that_repeats_a_made_up_name_does_not_make_it_said(self):
        self.say("A new customer wants an offer", [[("business__follow_figure", {"figure": "Jane Doe Pumps"})], [("business__add_customer", {"name": "Jane Doe Pumps"})], "It waits."])
        self.assertIn("Jane Doe Pumps", Model.asked[1][2]["messages"][-1]["content"])
        self.assertEqual([n["field"] for n in self.desk.view()["cards"][-1]["doubt"]], ["name"])

    def test_a_change_that_is_not_whole_goes_back_to_the_model(self):
        product = business.run(self.desk.file, "products", {})[0]["name"]
        order = {"product": product, "quantity": 40, "machine": "Mill 2"}
        said = self.say(f"Have Mill 2 make 40 of {product}", [[("business__create_work_order", order)], [("business__create_work_order", {**order, "due": "2027-01-31"})], [("business__create_work_order", {**order, "due": "2027-01-31"})], "It waits."])
        told = [m["content"] for _, _, body in Model.asked for m in body["messages"][-1:]]
        self.assertIn("also needs due", told[1])
        self.assertIn("Nobody said due", told[2])  # It is told once. If it stays with it, the person is.
        self.assertIn("Nobody said this either (due)", told[3])
        self.assertEqual([s["label"] for s in said["steps"]], ["Create a work order"])
        [card] = self.desk.view()["cards"]
        self.assertEqual((card["name"], [(n["field"], n["value"]) for n in card["doubt"]]), ("create_work_order", [("due", "2027-01-31")]))

    def test_what_cannot_be_done_goes_back_to_the_model(self):
        said = self.say("Buy 500 of Titanium screw, M4 from Calder Titanium", [
            [("business__add_material", {"name": "Titanium screw, M4"})], [("business__create_purchase", {"supplier": "Calder Titanium", "lines": [{"material": "titanium_screw M4", "quantity": 500}]})], "It waits for you."])
        second, third = (body["messages"][-1]["content"] for _, _, body in Model.asked[1:])
        self.assertIn("There is already a material called Titanium screw, M4", second)
        self.assertIn("It is ready on a card and needs a yes", third)
        self.assertEqual([(s["label"], s["state"]) for s in said["steps"]], [("Add a material", "failed"), ("Create a purchase order", "waiting")])
        self.assertEqual([c["name"] for c in self.desk.view()["cards"]], ["create_purchase"])
        self.assertEqual([t["who"] for t in self.desk.chat], ["person", "assistant"])

    def test_a_model_elsewhere_cannot_tell_which_names_are_there(self):
        kept, heard = business.run(self.desk.file, "customers", {})[0]["name"], []
        business.run(self.desk.file, "keep_here", {"customer": kept, "stays": True})
        with patch.object(self.desk, "veiled", return_value=True):
            for name in (kept, "Nobody Yet"):  # Only the second one can be added.
                self.say("Add the customer that I told you about", [[("business__add_customer", {"name": name})], [("business__add_customer", {"name": name})], "It waits."])
                heard.append([body["messages"][-1]["content"] for _, _, body in Model.asked[1:]])
        self.assertEqual(heard[0], heard[1])
        self.assertIn("It is ready on a card and needs a yes", heard[0][0])
        self.assertEqual([c["arguments"]["name"] for c in self.desk.cards.values()], ["Nobody Yet"])

    def test_a_small_model_is_told_what_the_person_names(self):
        product = business.run(self.desk.file, "products", {})[0]["name"]
        self.say(f"Warn me when {product.lower()}s drop to 20", ["Which level?"])
        told = Model.asked[0][2]["messages"][-1]["content"]
        self.assertTrue(told.endswith(f"\n(In the records, “{product.lower()}s” is a product.)"), told)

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
