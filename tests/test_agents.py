"""Agents: what they may use, what waits for a person, and what each kind of model server is sent. A stand-in plays the model."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from launcher import agents, bases, servers
from tests import test_connections, test_documents
from tests.postgres_double import Double
from tests.test_servers import Vault

MANUAL = "The spindle of mill 2 takes bearing SKF-7014.\n\nReplace the bearing when vibration passes 7.1 mm/s."


class Model(BaseHTTPRequestHandler):
    """Speaks as Ollama and as OpenAI's API. `script` holds what it says, one entry for each question."""

    script, asked, hold = [], [], None

    def log_message(self, *_):
        pass

    def reply(self, data, status=200):
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.reply({"models": [{"name": "small"}, {"name": "embed"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/show":
            return self.reply({"capabilities": ["embedding"] if body["model"] == "embed" else ["completion", "tools"]})
        if self.path == "/api/embed":  # Texts about bearings are near each other, whatever words they use.
            return self.reply({"embeddings": [[1.0, 0.1] if any(w in t.lower() for w in ("bearing", "race")) else [0.1, 1.0] for t in body["input"]]})
        Model.asked.append((self.path, self.headers.get("Authorization"), body))
        if Model.hold:
            Model.hold.wait(20)
        said = Model.script.pop(0)
        if isinstance(said, int):
            return self.reply({"error": {"message": "temperature isn't supported"}}, said)
        text, calls = (said, []) if isinstance(said, str) else ("", said)
        if self.path == "/api/chat":
            return self.reply({"message": {"role": "assistant", "content": text, "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls]}, "prompt_eval_count": 10, "eval_count": 5})
        made = [{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]
        self.reply({"choices": [{"message": {"content": text, **({"tool_calls": made} if made else {})}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})


class Stage:
    def stage(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Model.script, Model.asked, Model.hold = [], [], None
        self.agents = self.desk.agents
        self.agents.ollama = f"http://127.0.0.1:{server.server_port}"
        self.addCleanup(self.agents.close)

    def go(self, script, wait=True, **body):
        Model.script = list(script)
        run = self.agents.do({"do": "start", "ask": "What bearing does mill 2 take?", "rules": "Answer.", **body})["run"]
        return self.until(lambda: not run["busy"] or run["waiting"]) and run if wait else run

    def until(self, ready):
        end = time.time() + 60
        while time.time() < end:
            if ready():
                return True
            time.sleep(.02)
        self.fail("It took too long")

    def decide(self, run, yes):
        self.agents.do({"do": "decide", "run": run["id"], "id": run["waiting"]["id"], "approve": yes})
        self.until(lambda: not run["busy"] or run["waiting"])


def on_a_server(case, base):
    """Move a database to a stand-in for PostgreSQL, with the password in a keychain that only the test has."""
    held, vault = tempfile.TemporaryDirectory(dir="/tmp"), Vault()
    case.addCleanup(held.cleanup)
    keep = patch.object(servers, "vault", vault)
    keep.start()
    case.addCleanup(keep.stop)
    double = Double(Path(held.name).resolve())
    case.addCleanup(double.close)
    case.addCleanup(case.desk.bases.servers.close)
    ask = lambda what, **more: case.desk.bases.do({"do": what, "id": base, **more})
    ask("sign in", server={"host": "127.0.0.1", "port": double.port, "database": "parts", "user": "rattleos"}, password=double.password)
    said = ask("copy", server={"host": "127.0.0.1", "port": double.port, "database": "parts", "user": "rattleos"})
    case.assertTrue(said["fine"], said)
    ask("move", server=said["server"])
    case.assertEqual([b["server"]["host"] for b in case.desk.bases.view()["bases"] if b["id"] == base], ["127.0.0.1"])
    return double


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class AgentsTest(Stage, test_documents.Case):
    def setUp(self):
        super().setUp()
        self.stage()
        self.doc = self.add("mill.txt", MANUAL)
        self.docs.govern({"id": self.doc, "apps": ["agents"], "stays": True})
        self.base = self.desk.bases.do({"do": "create", "name": "Parts", "tables": [{"name": "Stock", "columns": [{"name": "Part", "kind": "text"}, {"name": "Count", "kind": "whole"}]}]})["id"]
        self.desk.bases.do({"do": "add", "id": self.base, "table": "Stock", "values": {"Part": "SKF-7014", "Count": 2}})

    def rows(self):
        return self.desk.bases.do({"do": "rows", "id": self.base, "table": "Stock"})["rows"]

    def move(self):
        return on_a_server(self, self.base)

    def test_citation_check_and_session_bookmark(self):
        with self.assertRaisesRegex(ValueError, "document"):
            self.go([], check="quote")
        run = self.go(['"The spindle of mill 2 takes bearing SKF-7014." [1]'], documents=[self.doc], check="quote", search=False)
        self.assertEqual(run["issue"], "")
        pin = {"do": "pin", "run": run["id"], "number": 1}
        saved = self.agents.do(pin)["pins"][0]
        self.assertEqual(saved["document"], self.doc)
        self.assertNotIn("text", saved)
        with patch("launcher.agents.time.time", return_value=saved["expires"]):
            self.assertFalse(self.agents.bookmarks())
        self.agents.do(pin)
        self.assertFalse(self.agents.do({"do": "unpin", "id": saved["id"]})["pins"])
        self.agents.do(pin)
        run = self.go(['"Made up bearing number." [1]'], documents=[self.doc], check="quote", search=False)
        self.assertIn("No matching", run["issue"])
        with self.assertRaises(ValueError):
            self.agents.do(pin)
        self.docs.govern({"id": self.doc, "apps": [], "stays": True})
        self.assertFalse(self.agents.bookmarks())

    def test_saved_page_survives_restart_and_can_be_corrected_or_revoked(self):
        with self.docs.open() as db:
            db.execute("INSERT INTO pages(document,page,text) VALUES(?,?,?)", (self.doc, 2, "A separate unrelated secret for mill 2."))
        run = self.go(['"The spindle of mill 2 takes bearing SKF-7014." [1]'], documents=[self.doc], search=False)
        saved = self.agents.do({"do": "remember", "run": run["id"], "number": 1, "note": "First note"})["pins"][0]
        fresh = type(self.agents)(self.desk)
        self.assertEqual(fresh.bookmarks(), [saved])
        self.assertEqual(fresh.do({"do": "annotate", "id": saved["id"], "note": "Private correction"})["pins"][0]["note"], "Private correction")
        Model.asked.clear()
        self.go(["SKF-7014 [1]"], documents=[self.doc], pages=[saved["id"]], search=False)
        self.assertNotIn("Private correction", str(Model.asked))
        self.assertNotIn("unrelated secret", str(Model.asked))
        self.assertIn("SKF-7014", str(Model.asked))
        self.docs.govern({"id": self.doc, "apps": [], "stays": True})
        self.docs.govern({"id": self.doc, "apps": ["agents"], "stays": True})
        self.assertEqual(fresh.bookmarks(), [])
        with self.assertRaisesRegex(ValueError, "expired"):
            self.go([], documents=[self.doc], pages=[saved["id"]])

    def test_saved_page_can_be_removed_and_expires(self):
        run = self.go(["SKF-7014 [1]"], documents=[self.doc], search=False)
        action = {"do": "remember", "run": run["id"], "number": 1}
        saved = self.agents.do(action)["pins"][0]
        self.assertFalse(self.agents.do({"do": "unpin", "id": saved["id"]})["pins"])
        saved = self.agents.do(action)["pins"][0]
        with patch("launcher.agents.time.time", return_value=saved["expires"]):
            self.assertFalse(self.agents.bookmarks())
        self.assertFalse(self.agents.bookmarks())

    def test_others_use_the_model_while_a_person_decides(self):
        from launcher.model_queue import models
        change = [("change_row", {"table": "Stock", "id": 1, "values": {"Count": 9}})]
        run = self.go([change, "Done."], tables={self.base: {"Stock": ["edit"]}})
        self.assertTrue(run["waiting"])
        self.until(lambda: models.status()["active"] is None)
        with models.use("Test", timeout=1):
            answer = threading.Thread(target=self.decide, args=(run, True))
            answer.start()
            self.until(lambda: run.get("queued"))
            self.assertTrue(run["busy"])
        answer.join(20)
        self.assertEqual((run["busy"], run["changed"], models.status()["active"]), (False, 1, None))

    def test_identical_edit_is_not_a_confirmed_change(self):
        change = [("change_row", {"table": "Stock", "id": 1, "values": {"Count": 2}})]
        run = self.go([change, "I made the change."], check="write", tables={self.base: {"Stock": ["edit"]}})
        self.decide(run, True)
        self.assertIn("confirmed no row", run["issue"])
        self.assertTrue(run["claims"])

    def test_queued_agent_can_be_stopped_before_inference(self):
        from launcher.model_queue import models
        with models.use("Test"):
            run = self.go([], wait=False)
            self.until(lambda: run.get("queued"))
            self.agents.stop()
            self.until(lambda: not run["busy"])
            self.assertTrue(run["failed"])
            self.assertIsNone(self.agents.child)
        self.assertEqual(self.go(["Ready."])["answer"], "Ready.")

    def test_it_searches_and_names_its_source(self):
        run = self.go([[("search_documents", {"question": "bearing of mill 2"})], "It takes SKF-7014 [1]."], documents=[self.doc])
        self.assertEqual((run["answer"], run["sources"][0]["name"], run["sources"][0]["page"]), ("It takes SKF-7014 [1].", "mill.txt", 1))
        path, _, body = Model.asked[0]
        self.assertEqual((path, body["options"]["temperature"], body["options"]["num_ctx"], body["think"]), ("/api/chat", 0.2, 16384, False))
        self.assertEqual([t["function"]["name"] for t in body["tools"]], ["search_documents"])
        self.assertIn("SKF-7014", Model.asked[1][2]["messages"][-1]["content"])

    def test_passages_can_come_first_and_be_found_by_meaning(self):
        run = self.go(["Bearing SKF-7014 [1]."], ask="Which race goes in the machine?", documents=[self.doc], search=False, embed="embed", way="meaning")
        self.assertFalse(run.get("failed"), run["answer"])
        self.assertIn("SKF-7014", Model.asked[0][2]["messages"][-1]["content"])
        self.assertNotIn("tools", Model.asked[0][2])

    def test_revoked_agent_cannot_apply_waiting_edit(self):
        change = [("change_row", {"table": "Stock", "id": 1, "values": {"Count": 1}})]
        run = self.go([change, "Changed."], tables={self.base: {"Stock": ["edit"]}})
        marker = self.desk.security.view()["markers"][0]["value"]
        self.assertTrue(self.desk.security.stopped(run["id"], "other", {"name": marker}))
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.decide(run, True)
        self.until(lambda: not run["busy"])
        self.assertEqual(self.rows(), [[1, "SKF-7014", 2]])
        self.assertFalse(run["waiting"])

    def test_approved_write_that_fails_does_not_confirm_the_answer(self):
        change = [("change_row", {"table": "Stock", "id": 999, "values": {"Count": 1}})]
        run = self.go([change, "I made the change."], check="write", tables={self.base: {"Stock": ["edit"]}})
        self.decide(run, True)
        self.assertEqual(run["steps"][0]["state"], "failed")
        self.assertFalse(run.get("changed"))
        self.assertTrue(run["claims"])
        self.assertIn("confirmed no row", run["issue"])
        self.assertEqual(self.rows(), [[1, "SKF-7014", 2]])

    def test_a_yes_counts_only_for_the_row_that_was_shown(self):
        change = [("change_row", {"table": "Stock", "id": 1, "values": {"Count": 9}})]
        run = self.go([change, "It wasn't done."], tables={self.base: {"Stock": ["edit"]}})
        self.assertEqual(run["waiting"]["details"], [["Count", "9 (now 2)"]])
        self.desk.bases.do({"do": "edit", "id": self.base, "row": 1, "table": "Stock", "values": {"Count": 5}})  # Someone counted again.
        self.decide(run, True)
        self.assertIn("changed after it was shown", run["steps"][0]["said"])
        self.assertEqual(self.rows(), [[1, "SKF-7014", 5]])
        self.assertFalse(run.get("changed"))

    def test_a_change_waits_for_a_person_and_a_no_is_a_no(self):
        change = [("change_row", {"table": "Stock", "id": 1, "values": {"Count": 1}})]
        tables = {self.base: {"Stock": ["edit"]}}
        run = self.go([change, "Not changed."], tables=tables)
        self.assertEqual((run["waiting"]["label"], run["waiting"]["details"]), ("Change row 1 in Stock", [["Count", "1 (now 2)"]]))
        self.assertEqual(self.rows(), [[1, "SKF-7014", 2]])
        self.decide(run, False)
        self.assertEqual((self.rows(), run["steps"][0]["state"]), ([[1, "SKF-7014", 2]], "refused"))
        run = self.go([change, "Changed."], check="write", tables=tables)
        self.decide(run, True)
        self.assertEqual(run["issue"], "")
        self.assertEqual((self.rows(), run["answer"], run["changed"]), ([[1, "SKF-7014", 1]], "Changed.", 1))
        with self.assertRaisesRegex(ValueError, "already"):
            self.agents.do({"do": "decide", "run": run["id"], "id": "step-1", "approve": True})
        self.desk.bases.do({"do": "undo", "id": self.base})
        self.assertEqual(self.rows(), [[1, "SKF-7014", 2]])

    def test_a_database_on_a_server_works_the_same_and_no_model_sees_its_password(self):
        double = self.move()
        change = [("change_row", {"table": "Stock", "id": 1, "values": {"Count": 1}})]
        run = self.go([[("find_rows", {"table": "Stock"})], change, "Changed."], tables={self.base: {"Stock": ["find", "edit"]}})
        self.assertEqual((run["waiting"]["label"], self.rows()), ("Change row 1 in Stock", [[1, "SKF-7014", 2]]))
        self.decide(run, True)
        self.assertEqual((self.rows(), run["answer"], run["changed"]), ([[1, "SKF-7014", 1]], "Changed.", 1))
        held = json.dumps([run, Model.asked], default=str)
        self.assertNotIn(double.password, held)
        written = b"".join(f.read_bytes() for f in self.desk.home.rglob("*") if f.is_file())
        self.assertNotIn(double.password.encode(), written)

    def test_a_column_kept_from_ai_is_nowhere_in_a_run(self):
        self.desk.bases.do({"do": "column", "id": self.base, "table": "Stock", "column": {"name": "Our cost", "kind": "number"}})
        self.desk.bases.do({"do": "edit", "id": self.base, "table": "Stock", "row": 1, "values": {"Our cost": 41.37}})
        self.desk.bases.apart({"id": self.base, "table": "Stock", "column": "Our cost", "yes": True})
        looks = [[("find_rows", {"table": "Stock", "sort": "Part"})], [("find_rows", {"table": "Stock", "where": [{"column": "Our cost", "is": "over", "value": "40"}]})],
                 [("change_row", {"table": "Stock", "id": 1, "values": {"Our cost": 1}})], "Done."]
        self.go(looks, tables={self.base: {"Stock": ["find", "edit"]}})
        asked = [part for call in Model.asked for part in call if isinstance(part, dict)]
        self.assertGreaterEqual(len(asked), 4)
        heard = json.dumps([m for a in asked for m in a["messages"] if m["role"] != "assistant"] + [a.get("tools") for a in asked], default=str)
        self.assertIn("SKF-7014", heard)
        self.assertNotIn("41.37", heard)
        self.assertIn("41.37", json.dumps(self.desk.bases.do({"do": "rows", "id": self.base, "table": "Stock"})["rows"]))

    def test_a_long_run_fits_the_model_and_loses_nothing(self):
        for i in range(60):
            self.desk.bases.do({"do": "add", "id": self.base, "table": "Stock", "values": {"Part": f"BRG-{1000 + i} deep groove bearing, sealed on both sides", "Count": i}})
        look = lambda n: [("find_rows", {"table": "Stock", "sort": "Part", "limit": n})]
        run = self.go([look(30 + n) for n in range(8)] + [[("read_again", {"result": 1, "words": "BRG-1003"})], "There are 3 of BRG-1003, and 9999 of BRG-7777."], tables={self.base: {"Stock": ["find"]}}, context=4096, max_tokens=512, steps=20)
        sent = [len(json.dumps(body["messages"])) for _, _, body in Model.asked]
        self.assertEqual(run["stopped"], None, run["answer"])
        self.assertTrue(all("What bearing" in json.dumps(body["messages"][:2]) for _, _, body in Model.asked))
        self.assertGreater(run["aside"], 0)
        self.assertGreater(run["saved"], 0)
        self.assertLess(max(sent), 4096 * 5)
        names = [[t["function"]["name"] for t in body["tools"]] for _, _, body in Model.asked]
        self.assertEqual((names[0], names[-1]), (["find_rows"], ["find_rows", "read_again"]))
        self.assertIn("BRG-1003", Model.asked[-1][2]["messages"][-1]["content"])
        # Figures that stand in nothing it read are named. No model is asked for that.
        self.assertEqual(run["unseen"], ["9999", "brg-7777"])

    def test_an_agent_that_goes_in_circles_has_to_answer(self):
        same = [("find_rows", {"table": "Stock"})]
        run = self.go([same] * 4 + ["It is SKF-7014."], tables={self.base: {"Stock": ["find"]}}, steps=30)
        self.assertEqual((run["stopped"], run["answer"], len(run["steps"])), ("circles", "It is SKF-7014.", 4))
        self.assertIn("same as result 1", Model.asked[2][2]["messages"][-1]["content"])
        self.assertNotIn("tools", Model.asked[-1][2])

    def test_it_can_only_do_what_was_ticked(self):
        tables = {self.base: {"Stock": ["find"]}}
        run = self.go([[("add_row", {"table": "Stock", "values": {"Part": "x"}}), ("read_web_page", {"address": "https://example.com"}), ("search_documents", {"question": "x"}), ("other__tool", {})], "No."], tables=tables)
        self.assertEqual([s["state"] for s in run["steps"]], ["refused", "refused", "refused", "failed"])
        self.assertEqual(len(self.rows()), 1)

    def test_a_web_address_waits_once_company_data_was_read(self):
        run = self.go([[("find_rows", {"table": "Stock"})], [("read_web_page", {"address": "https://example.com/?q=SKF-7014"})], "Done."], tables={self.base: {"Stock": ["find"]}}, hosts=["example.com"])
        self.assertEqual(run["waiting"]["details"], [["address", "https://example.com/?q=SKF-7014"]])
        self.decide(run, False)
        self.assertEqual(run["steps"][1]["state"], "refused")
        run = self.go([[("read_web_page", {"address": "https://example.com.evil.test/"})], "No."], hosts=["example.com"])
        self.assertIn("may not open", run["steps"][0]["said"])
        for bad in ("localhost", "127.0.0.1", "exa mple.com", "com", "a.b/../c d"):
            with self.assertRaises(ValueError, msg=bad):
                self.go([], hosts=[bad])

    def test_a_document_is_read_only_where_its_rule_allows(self):
        self.docs.govern({"id": self.doc, "apps": ["assistant"], "stays": True})
        with self.assertRaisesRegex(ValueError, "may not be read"):
            self.go([], documents=[self.doc])

    def test_a_changed_rule_stop_all_and_stop_end_it(self):
        for end in (lambda: self.docs.govern({"id": self.doc, "apps": [], "stays": True}), lambda: self.desk.halt({"on": True}), lambda: self.agents.do({"do": "stop"})):
            self.docs.govern({"id": self.doc, "apps": ["agents"], "stays": True})
            Model.asked, Model.hold = [], threading.Event()
            run = self.go(["Too late."], wait=False, documents=[self.doc])
            self.until(lambda: Model.asked)
            end()
            self.until(lambda: not run["busy"])
            Model.hold.set()
            self.assertTrue(run["failed"])
            self.assertIn("topped", run["answer"])
            self.assertEqual(self.agents.turns, [])
            self.desk.halt({"on": False})
        self.desk.halt({"on": True})
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.go([])

    def test_a_follow_up_knows_the_answer_before_it_only_with_the_same_setup(self):
        self.go(["SKF-7014."])
        self.assertTrue(self.go(["Two."], ask="And how many?", follow=True)["follows"])
        self.assertEqual([m["content"] for m in Model.asked[-1][2]["messages"][1:]], ["What bearing does mill 2 take?", "SKF-7014.", "And how many?"])
        self.assertFalse(self.go(["Hm."], ask="And?", follow=True, tables={self.base: {"Stock": ["find"]}})["follows"])
        self.assertEqual(len(Model.asked[-1][2]["messages"]), 2)

    def test_limits_hold(self):
        look = [("find_rows", {"table": "Stock"})]
        run = self.go([look, look, "Two so far."], tables={self.base: {"Stock": ["find"]}}, steps=2)
        self.assertEqual((run["stopped"], run["answer"]), ("steps", "Two so far."))
        self.assertNotIn("tools", Model.asked[-1][2])
        for name, bad in (("temperature", 3), ("temperature", True), ("steps", 1000), ("max_tokens", 1.5), ("context", 0)):
            with self.assertRaises(ValueError, msg=name):
                self.go([], **{name: bad})

    def test_an_own_server_gets_its_key_and_settings(self):
        view = {"id": "gpu:big", "label": "big on GPU", "cloud": False, "place": "server", "remote": True, "server": "gpu", "model": "big"}
        with patch.object(self.desk.links, "models", lambda: [view]), patch.object(self.desk.links, "server", lambda _: (self.agents.ollama, "k-1")):
            with self.assertRaisesRegex(ValueError, "Agree"):
                self.go([], model="gpu:big")
            with self.assertRaisesRegex(ValueError, "may not be read"):  # This one stays on this computer.
                self.go([], model="gpu:big", consent=True, documents=[self.doc])
            run = self.go([400, [("find_rows", {"table": "Stock"})], "Two."], model="gpu:big", consent=True, tables={self.base: {"Stock": ["find"]}})
        self.assertEqual(run["answer"], "Two.")
        path, key, body = Model.asked[0]
        self.assertEqual((path, key, body["model"], body["temperature"]), ("/v1/chat/completions", "Bearer k-1", "big", 0.2))
        self.assertNotIn("temperature", Model.asked[1][2])  # This model sets its own, and the person is told.
        self.assertIn("note", [s["state"] for s in run["steps"]])
        self.assertEqual(Model.asked[2][2]["messages"][-1]["tool_call_id"], "c0")
        self.assertNotIn("k-1", json.dumps(self.agents.view()))

    def test_a_question_about_a_window_goes_straight_to_the_model(self):
        shown = {"window": "bases", "name": "Databases", "text": "Oven 6 | 76.8", "picked": ""}
        Model.script = ["76.8.", "Oven 6."]
        for text in ("How hot?", "Which one?"):
            self.desk.ask({"text": text, "app": "assistant", "window": "bases", "screen": shown})
            self.until(lambda: not self.desk.busy)
        answer = self.desk.chat[-1]
        self.assertEqual((answer["text"], answer["private"], answer.get("failed")), ("Oven 6.", True, None))
        body = Model.asked[-1][2]
        self.assertNotIn("tools", body)
        self.assertIn("Oven 6 | 76.8", body["messages"][-1]["content"])
        self.assertIn("person: How hot?\nassistant: 76.8.", body["messages"][-1]["content"])
        self.assertTrue(body["messages"][-1]["content"].endswith("Question: Which one?"))

    def test_what_a_window_does_not_show_is_looked_up_with_the_tools(self):
        Model.script = ["NOT SHOWN.", "Oven 7 is in hall 2."]
        self.desk.ask({"text": "Where does oven seven stand?", "app": "assistant", "window": "bases", "screen": {"window": "bases", "name": "Databases", "text": "Oven 6 | 76.8", "picked": ""}})
        self.until(lambda: not self.desk.busy)
        self.assertEqual((self.desk.chat[-1]["text"], self.desk.chat[-1].get("failed")), ("Oven 7 is in hall 2.", None))
        first, second = (m[2] for m in Model.asked[-2:])
        self.assertEqual(("tools" in first, "tools" in second), (False, True))

    def test_the_same_window_is_read_once(self):
        """What stands before the question has to be the same to the letter, or a model on this computer reads it all again."""
        for text in ("How hot is it?", "Is that too hot?"):
            Model.script = ["76.8."]
            self.desk.ask({"text": text, "app": "assistant", "window": "bases", "screen": {"window": "bases", "name": "Databases", "text": "Oven 6 | 76.8", "picked": ""}})
            self.until(lambda: not self.desk.busy)
        one, two = (m[2]["messages"][-1]["content"].split("[end of window")[0] for m in Model.asked[-2:])
        self.assertEqual(one, two)

    def test_a_follow_up_about_a_window_keeps_the_limits_of_what_came_before(self):
        def ask(text):
            Model.script = ["Fine."]
            self.desk.ask({"text": text, "app": "assistant", "window": "stock", "screen": {"window": "stock", "name": "Stock", "text": "Bolts | 40", "picked": ""}})
            self.until(lambda: not self.desk.busy)
            return self.desk.chat[-1], Model.asked[-1][2]["messages"][-1]["content"]
        self.docs.govern({"id": self.doc, "apps": ["assistant"], "stays": True})
        first, _ = ask("First?")
        self.assertEqual((first["private"], first["from"]), (False, []))
        first.update(private=True, **{"from": [self.doc]})  # As if it had been answered from a document.
        second, told = ask("Second?")
        self.assertIn("assistant: Fine.", told)
        self.assertEqual((second["private"], second["from"]), (True, [self.doc]))
        self.docs.govern({"id": self.doc, "apps": [], "stays": True})  # Now the assistant may not read it.
        self.assertNotIn("assistant: Fine.", ask("Third?")[1])

    def test_a_described_problem_gives_a_setup_and_what_is_missing(self):
        said = agents.suggest("Every night, compare supplier invoices with our purchase orders and email them the differences")
        self.assertEqual(said["cases"][0]["id"], "matching")
        self.assertEqual(len(said["gaps"]), 2, said["gaps"])
        for text, case in (("Operators ask where a procedure is in the handbook", "search"), ("Find why the mill keeps stopping", "machine"), ("Review supplier contracts for liability clauses", "contract"), ("staff forget their vpn password", "helpdesk"), ("zzz", "search")):
            self.assertEqual(agents.suggest(text)["cases"][0]["id"], case, text)

    def test_an_agent_is_a_choice_and_the_simpler_way_is_named(self):
        for text, way in (("Tell me which invoices are overdue", "A workflow"), ("Certificates expire and nobody notices", "A table and a workflow")):
            said = self.agents.do({"do": "suggest", "text": text})["simpler"]
            self.assertEqual((said["name"], said["text"]), (way, text))
            self.assertGreater(said["of"], 50)
        # Nothing is said where the Builder doesn't know the problem.
        self.assertIsNone(self.agents.do({"do": "suggest", "text": "Which torque does the handbook give for the spindle?"})["simpler"])

    def test_what_there_is(self):
        view = self.agents.view()
        self.assertEqual((view["embedders"], [d["may"] for d in view["documents"]], view["bases"][0]["tables"]), (["embed"], [True], [{"name": "Stock", "rows": 1}]))
        self.assertNotIn("away", [m["id"] for m in view["models"]])


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class ConnectedTest(Stage, test_connections.ConnectionsTest):
    # Only the tests below. The others belong to the connections themselves.
    def test_a_connection_that_does_more_than_read_waits(self):
        self.stage()
        self.desk.models = lambda: [{"id": "small", "label": "Small", "cloud": False}]
        ident = self.add()
        self.links.allow({"id": ident, "app": "agents", "on": True, "consent": True})
        self.links.allow({"id": ident, "tools": {"part": "allow", "order_part": "allow"}})
        part, order = [(f"{ident}__part", {"n": 1})], [(f"{ident}__order_part", {"n": 2})]
        run = self.go([part, order, "Ordered."], connections=True)
        self.assertEqual([s["state"] for s in run["steps"]], ["done", "waiting"], run["answer"])
        calls = lambda: [b["params"]["name"] for *_, b in test_connections.Server.seen if isinstance(b, dict) and b.get("method") == "tools/call"]
        self.assertEqual(calls(), ["part"])
        self.decide(run, True)
        self.assertEqual((calls(), run["answer"], run["steps"][1]["said"]), (["part", "order_part"], "Ordered.", "called order_part"))
        # A tool that now says something else about itself isn't the one that was allowed, so it is gone.
        with patch.object(test_connections.Server, "about", "Changed"):
            run = self.go([part, "No."], connections=True)
            self.assertNotEqual(run["steps"][0]["state"], "done")
        # What one connection said goes to another computer only after a person agreed, even through a tool that only reads.
        with patch.object(self.links, "reading", lambda: {ident: {"remote": True, "reads": ["part"]}}):
            run = self.go([part, part, "Twice."], connections=True)
            self.assertEqual((run["answer"], [s["state"] for s in run["steps"]]), ("Twice.", ["done", "done"]))
            other = self.add(name="Other parts")
            self.links.allow({"id": other, "app": "agents", "on": True, "consent": True})
            self.links.allow({"id": other, "tools": {"part": "allow"}})
        with patch.object(self.links, "reading", lambda: {i: {"remote": True, "reads": ["part"]} for i in (ident, other)}):
            run = self.go([part, [(f"{other}__part", {"n": 1})], "No."], connections=True)
            self.assertEqual([s["state"] for s in run["steps"]], ["done", "waiting"])
            self.decide(run, False)
        # What a connection says is company data, so a web address waits after it.
        run = self.go([part, [("read_web_page", {"address": "https://example.com/?q=called"})], "Done."], connections=True, hosts=["example.com"])
        self.assertEqual(run["waiting"]["details"], [["address", "https://example.com/?q=called"]])
        self.decide(run, False)
        self.assertEqual(run["steps"][1]["state"], "refused")


for name in dir(test_connections.ConnectionsTest):
    if name.startswith("test_"):
        setattr(ConnectedTest, name, None)


if __name__ == "__main__":
    unittest.main()
