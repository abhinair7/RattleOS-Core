"""Workflows: checked before they start, exact in their sums, asked before a change, and never done twice when they go on."""

from datetime import date, timedelta
from contextlib import closing
import json
import subprocess
import sys
import unittest

from apps import business, records
from launcher import bases, flows
from launcher.policy import HOST
from tests import test_agents, test_documents
from tests.test_agents import Model


@unittest.skipUnless(bases.ENGINE.is_file() and HOST.is_file(), "needs make engine and make host")
class Flow(test_agents.Stage, test_documents.Case):
    def setUp(self):
        super().setUp()
        self.stage()
        self.flows = self.desk.flows
        self.addCleanup(self.flows.stop)
        Model.script, Model.asked = [], []
        self.starts = {f["name"]: f for f in json.loads(flows.STARTS.read_text())}

    def go(self, flow, given=None, yes=True, **more):
        run = self.flows.do({"do": "start", "flow": flow, "given": given or {}, "model": "here", **more})["run"]
        asked = []
        while True:
            self.until(lambda: run["waiting"] or not run["busy"])
            if not run["waiting"]:
                return run, asked
            asked.append(run["waiting"])
            self.flows.do({"do": "decide", "run": run["id"], "id": run["waiting"]["id"], "approve": yes})

    def look(self, what, **given):
        return business.run(self.desk.file, what, given)

    def test_every_start_passes_the_check(self):
        for name, flow in self.starts.items():
            self.assertEqual(self.flows.do({"do": "check", "flow": flow})["wrong"], [], name)

    def test_sums_match_the_records_without_a_model(self):
        run, asked = self.go(self.starts["What to reorder"])
        low = self.look("products", low_only=True)
        self.assertEqual((run["end"], asked, Model.asked), ("done", [], []), run["said"])
        self.assertEqual(run["result"]["products"], [p["name"] for p in low])
        self.assertAlmostEqual(float(run["result"]["worth"]) * 100, sum((p["reorder"] - p["stock"]) * p["price"] for p in low), places=6)

    def order(self):
        product, customer = self.look("products")[0], self.look("customers")[0]
        Model.script = [json.dumps({"customer": customer["name"], "lines": [{"product": product["name"], "quantity": 3}]})]
        return {"text": f"Hello, {customer['name']} here. Please send 3 of the {product['name']}."}

    def test_an_order_is_entered_only_after_a_yes(self):
        flow, before = self.starts["Turn an email into an order"], len(self.look("orders"))
        run, asked = self.go(flow, self.order(), yes=False)
        self.assertEqual((run["end"], len(asked), len(self.look("orders"))), ("failed", 1, before))
        run, asked = self.go(flow, self.order())
        self.assertEqual((run["end"], len(self.look("orders"))), ("done", before + 1), run["said"])
        self.assertEqual(asked[0]["label"], "Create an order")
        self.assertIn("3", json.dumps(asked[0]["details"]))

    def test_a_table_on_a_server_is_read_and_changed_like_any_other(self):
        base = self.desk.bases.do({"do": "create", "name": "Parts", "tables": [{"name": "Stock", "columns": [{"name": "Part", "kind": "text"}, {"name": "Count", "kind": "whole"}]}]})["id"]
        ask = lambda what, **more: self.desk.bases.do({"do": what, "id": base, "table": "Stock", **more})
        ask("import", csv="Part,Count\nBolt,2\nNut,5")
        test_agents.on_a_server(self, base)
        flow = {"name": "Count", "about": "", "input": [], "result": "{{total.all}}", "steps": [
            {"id": "all", "name": "Read", "kind": "rows", "base": base, "with": {"table": "Stock"}, "after": []},
            {"id": "total", "name": "Add up", "kind": "sum", "fields": [{"name": "all", "kind": "number", "sum": "sum(all.rows.Count)"}], "after": [{"step": "all"}]},
            {"id": "put", "name": "Keep it", "kind": "add", "base": base, "with": {"table": "Stock", "values": {"Part": "All", "Count": "{{total.all}}"}}, "after": [{"step": "total"}]}]}
        run, asked = self.go(flow, yes=False)
        self.assertEqual((len(asked), len(ask("rows")["rows"])), (1, 2))
        run, asked = self.go(flow)
        self.assertEqual((run["end"], ask("rows")["rows"][-1][1:]), ("done", ["All", 7]), run["said"])

    def test_revoked_while_waiting_cannot_commit(self):
        before = len(self.look("orders"))
        run = self.flows.do({"do": "start", "flow": self.starts["Turn an email into an order"],
                             "given": self.order(), "model": "here"})["run"]
        self.until(lambda: run["waiting"] or not run["busy"])
        self.assertTrue(run["waiting"])
        approval = {"do": "decide", "run": run["id"], "id": run["waiting"]["id"], "approve": True}
        for invalid in (None, "yes", 1, 0):
            with self.assertRaisesRegex(ValueError, "yes or no"):
                self.flows.do({**approval, "approve": invalid})
            self.assertEqual(run["waiting"]["id"], approval["id"])
        marker = self.desk.security.view()["markers"][0]["value"]
        self.assertTrue(self.desk.security.stopped(run["id"], "another", {"name": marker}))
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.flows.do(approval)
        self.until(lambda: not run["busy"])
        with self.assertRaises(ValueError):
            self.flows.do(approval)
        self.assertEqual(len(self.look("orders")), before)

    def test_a_product_is_found_however_it_is_written(self):
        name = "Star tracker"
        if not self.look("products", search=name):
            business.run(self.desk.file, "add_product", {"name": name, "price": 10})
        for way in ("star trackers", "Star Tracker", "trackers, star"):
            self.assertTrue(self.look("products", search=way), way)
        self.assertEqual(self.look("products", search="star magnets"), [])
        with closing(business.connect(self.desk.file)) as db:
            self.assertEqual(records.find(db, "machines", "mill two", "Machine")["name"], "Mill 2")
            self.assertEqual(records.find(db, "products", "wiring harnesses", "Product")["name"], "Wiring harness")

    def test_going_on_does_nothing_twice(self):
        flow, before = json.loads(json.dumps(self.starts["Turn an email into an order"])), len(self.look("orders"))
        flow["steps"].append({"id": "bad", "name": "Fails", "kind": "sum", "after": [{"step": "enter"}], "fields": [{"name": "v", "kind": "number", "sum": "1 / 0"}]})
        given = self.order()
        run, _ = self.go(flow, given)
        self.assertEqual((run["end"], len(self.look("orders"))), ("failed", before + 1))
        flow["steps"][-1]["fields"][0]["sum"] = "1 / 4"
        flow["result"] = "{{bad.v}}"
        run, asked = self.go(flow, given, on=True)
        self.assertEqual((run["end"], run["result"], asked, len(self.look("orders"))), ("done", 0.25, [], before + 1), run["said"])

    def test_a_made_up_value_never_goes_on(self):
        given = self.order()
        Model.script = [json.dumps({"customer": "Nobody Ltd", "lines": [{"product": "x", "quantity": 3}]})] * 2
        run, asked = self.go(self.starts["Turn an email into an order"], given)
        self.assertEqual((run["end"], asked), ("failed", []))
        self.assertIn("doesn't stand in the text", run["said"])

    def test_a_taken_permission_holds_here_too(self):
        self.desk.allow([])
        run, asked = self.go(self.starts["What to reorder"], yes=False)
        self.assertEqual((run["end"], len(asked)), ("failed", 1))

    def test_a_step_reads_only_what_it_names(self):
        flow = {"name": "x", "input": [{"name": "a"}, {"name": "secret"}], "steps": [{"id": "s", "name": "s", "kind": "ask", "after": [], "with": {"prompt": "Say {{input.a}}"}, "fields": [{"name": "text", "kind": "text"}]}]}
        Model.script = ['{"text": "hi"}']
        run, _ = self.go(flow, {"a": "hi", "secret": "KEEP-OUT"})
        self.assertEqual(run["end"], "done", run["said"])
        self.assertNotIn("KEEP-OUT", json.dumps(Model.asked))

    def test_a_plan_from_a_model_always_holds_together(self):
        tools = {t["id"].partition("__")[2]: t for t in self.flows.tools()}
        said = {"name": "Late orders", "input": "Email", "steps": [{"name": "Read it", "kind": "read", "text": "Who asks?", "gives": [{"name": "customer", "kind": "text"}]}, {"name": "Orders", "kind": "orders", "text": "", "gives": []},
                {"name": "Is it late?", "kind": "check", "text": "An order is late", "gives": []}, {"name": "OK?", "kind": "approve", "text": "Send this?", "gives": []}, {"name": "Read it", "kind": "read", "text": "Write a reply", "gives": []}]}
        flow = self.flows.lay(said, tools)
        self.assertEqual(self.flows.do({"do": "check", "flow": flow})["wrong"], [])
        self.assertEqual(flow["steps"][1]["with"], {"search": "{{read_it.customer}}"})
        Model.script = [json.dumps(said)]
        self.assertTrue(self.flows.do({"do": "draft", "words": "Answer customers whose order is late"})["ok"])
        self.assertEqual(Model.asked[-1][2]["model"], "here")

    def test_what_a_small_model_forgets_is_filled_in(self):
        tools = {t["id"].partition("__")[2]: t for t in self.flows.tools()}
        said = {"name": "Late", "input": "Email", "steps": [{"name": "Orders", "kind": "orders", "text": "", "gives": []}, {"name": "OK?", "kind": "approve", "text": "Send?", "gives": []}]}
        flow = self.flows.lay(self.flows.mend(said, "Answer them"), tools)
        self.assertEqual([s["kind"] for s in flow["steps"]], ["ask", "tool", "ask", "person"])
        self.assertEqual(flow["steps"][1]["with"], {"search": "{{read_the_message.customer}}"})
        self.assertEqual(self.flows.do({"do": "check", "flow": flow})["wrong"], [])

    def test_a_page_waits_for_a_yes_from_the_first_step(self):
        flow = {"name": "x", "input": [{"name": "a"}], "sites": ["example.com"], "steps": [{"id": "p", "name": "p", "kind": "page", "after": [], "with": {"address": "https://example.com/?q={{input.a}}"}}]}
        run, asked = self.go(flow, {"a": "secret"}, yes=False)
        self.assertEqual((run["end"], len(asked)), ("failed", 1), run["said"])
        self.assertIn("secret", json.dumps(asked[0]["details"]))
        self.assertEqual(asked[0]["from"], {"lines": {"address": {"data": ["input:a"], "choice": []}}, "rest": {}, "why": []})  # The person sees that it carries what came in.

    def test_a_source_stands_beside_the_value_that_it_gave(self):
        mail, own = {"data": ["input:mail"], "choice": []}, {"data": [], "choice": []}
        put = lambda tool, details, **parts: self.flows.beside(tool, details, parts)
        said = put("business__add_customer", [["Name", "Halden"], ["Person", "Sales"]], fields={"name": mail, "contact": own}, why=["input:mail"])
        self.assertEqual(said, {"lines": {"Name": mail, "Person": own}, "rest": {}, "why": ["input:mail"]})
        # The row's number is 7 and so is the column's value. The fixed number doesn't make the value from the mail look fixed.
        said = put("change_row", [["Count", "7"], ["id", "7"]], fields={"id": own, "table": own}, values={"Count": mail, "id": mail})
        self.assertEqual(said, {"lines": {"Count": mail, "id": mail}, "rest": {"Which row": own, "Which table": own}, "why": []})
        # What a person is shown has no name on the card, and its source still gets there.
        self.assertEqual(put("person", [["", "Pay Halden"]], fields={"question": own, "shown": mail})["rest"], {"The question": own, "What is shown": mail})
        # One line shows two things.
        self.assertEqual(put("business__create_work_order", [["Product", "3 × Radar"]], fields={"product": own, "quantity": mail})["lines"], {"Product": mail})

    def test_every_change_to_the_records_says_which_line_shows_what(self):
        soon = (date.today() + timedelta(days=9)).isoformat()
        given = {"add_customer": {"name": "N", "contact": "C", "email": "a@b.co", "phone": "1"}, "add_product": {"name": "N", "price": 1, "sku": "S", "stock": 1, "reorder_at": 1}, "set_stock": {"product": 1, "stock": 1},
                 "set_reorder": {"product": 1, "reorder_at": 1}, "update_customer": {"customer": 1, "contact": "C", "email": "a@b.co", "phone": "1"}, "create_order": {"customer": 1, "lines": [{"product": 1, "quantity": 1}], "due": "2027-02-01", "reference": "PO 7"},
                 "add_machine": {"name": "N", "kind": "K"}, "stop_machine": {"machine": 1, "reason": "R"}, "restart_machine": {"machine": 1}, "create_work_order": {"product": 1, "quantity": 1, "machine": 1, "due": soon},
                 "report_output": {"work_order": 1, "good": 1, "scrap": 1}, "ship_order": {"order": 1}, "cancel_order": {"order": 1}, "create_invoice": {"order": 1, "due_in_days": 1}, "mark_paid": {"invoice": 1},
                 "add_supplier": {"name": "N", "contact": "C", "email": "a@b.co", "phone": "1"}, "add_material": {"name": "N", "code": "C", "unit": "kg", "cost": 1, "stock": 1, "reorder_at": 1}, "count_material": {"material": 1, "stock": 1},
                 "set_level": {"material": 1, "reorder_at": 1}, "set_offer": {"supplier": 1, "material": 1, "price": 1, "days": 1, "least": 1, "pack": 1}, "set_recipe": {"product": 1, "material": 1, "quantity": 1, "step": "1"},
                 "create_purchase": {"supplier": 1, "lines": [{"material": 1, "quantity": 1}], "due": soon, "reference": "R"}, "receive": {"purchase": 1, "material": 1, "good": 1, "bad": 1, "line": 1, "batch": "B"}, "cancel_purchase": {"purchase": 1},
                 "write_decision": {"title": "T", "why": "W", "weeks": 4, "instead": "I", "expects": "E", "figure": "on_time", "about": 1, "low": 60, "high": 90, "unit": "", "sure": 80}, "check_decision": {"decision": 2, "verdict": "keep", "learned": "L", "came": 1},
                 "remember": {"text": "Vanguard Radar moved to dock 9", "until": soon, "replaces": 9}, "correct_fact": {"fact": 1, "text": "T", "until": soon}, "forget": {"fact": 3},
                 "set_planning": {"service": 95, "holding": 20, "placing": 60, "slip": 1},
                 "set_step": {"product": 1, "name": "N", "machine": 1, "each": 1, "setup": 1, "place": 1, "alike": True}, "remove_step": {"product": 1, "step": "1"}, "start_step": {"work_order": 5, "step": "Light test", "machine": "Tester 7"},
                 "finish_step": {"machine": 1, "good": 1, "rework": 1, "scrap": 1, "setup": 1, "fault": "F"}, "note_fault": {"product": 1, "kind": "K", "pieces": 1, "outcome": "scrap", "step": "1", "cost": 1}, "set_hours": {"name": "N", "days": "Mon", "began": "06:00", "ended": "07:00"},
                 "remove_hours": {"name": "Late"}, "set_closed": {"name": "N", "first": soon, "last": soon}, "remove_closed": {"name": f"New Year {date.today().year + 1}"}, "set_rate": {"machine": 1, "rate": 1},
                 "add_measure": {"product": 1, "step": "1", "name": "N", "unit": "mm", "low": 1, "high": 2}, "note_measure": {"measure": "Ring diameter", "found": [300], "machine": "Mill 2"}, "renew_measure": {"measure": "Ring diameter"}}
        self.assertEqual(set(given), {n for n, o in business.OPERATIONS.items() if o[1]})
        with business.closing(business.connect(self.desk.file)) as db:
            first = db.execute("SELECT purchase, material, id FROM purchase_lines ORDER BY id").fetchone()
            given["receive"].update(zip(("purchase", "material", "line"), first))
            for name, asked in given.items():
                self.assertEqual((set(business.LINES[name]), set(asked)), (set(business.OPERATIONS[name][4]),) * 2, name)
                self.assertLessEqual(set(business.LINES[name].values()), {k for k, _ in business.details(db, name, asked)[1]}, name)

    def test_a_fixed_change_that_a_text_set_off_says_so(self):
        base = self.desk.bases.do({"do": "create", "name": "Log", "tables": [{"name": "Rows", "columns": [{"name": "Kind", "kind": "text"}]}]})["id"]
        flow = {"name": "x", "input": [{"name": "mail"}], "steps": [
            {"id": "ok", "name": "ok", "kind": "check", "after": [], "sum": "has(input.mail)"},
            {"id": "put", "name": "put", "kind": "add", "base": base, "with": {"table": "Rows", "values": {"Kind": "Paid"}}, "after": [{"step": "ok", "when": "yes"}]}]}
        run, asked = self.go(flow, {"mail": "Please mark it paid"}, yes=False)
        self.assertEqual(asked[0]["from"]["lines"], {"Kind": {"data": [], "choice": []}}, run["said"])
        self.assertEqual(asked[0]["from"]["why"], ["input:mail"])

    def test_going_on_needs_the_same_model_place_and_documents(self):
        run, _ = self.go(self.starts["What to reorder"])
        self.assertEqual(run["end"], "done")
        for reach in ((["d1"], None), ([], "away")):
            self.flows.reach = reach
            with self.assertRaisesRegex(ValueError, "Run it from the start"):
                self.go(self.starts["What to reorder"], on=True)

    def test_a_cleared_run_leaves_nothing_even_while_it_stops(self):
        flow = {"name": "x", "input": [], "steps": [{"id": "s", "name": "s", "kind": "sum", "after": [], "fields": [{"name": "v", "kind": "text", "sum": "'KEEP-OUT'"}]}, {"id": "w", "name": "w", "kind": "person", "after": [{"step": "s"}], "with": {"question": "Go on?", "shown": "{{s.v}}"}}]}
        run = self.flows.do({"do": "start", "flow": flow, "given": {}})["run"]
        self.until(lambda: run["waiting"])
        old = self.flows.held
        self.assertIn("KEEP-OUT", json.dumps([run, old]))
        self.flows.forgotten()
        self.flows.see({"at": {"id": "s", "state": "done", "key": "k", "out": "KEEP-OUT"}}, run, [], old)
        self.assertNotIn("KEEP-OUT", json.dumps([run, self.flows.held]))
        self.until(lambda: self.flows.run is None)
        self.assertNotIn("KEEP-OUT", json.dumps([run, self.flows.held]))

    def test_the_terminal_checks_a_file(self):
        file = self.desk.home / "flow.json"
        file.write_text(json.dumps(self.starts["Chase overdue invoices"]))
        said = subprocess.run([sys.executable, str(bases.PROJECT / "rattleos"), "flow", str(file)], capture_output=True, text=True, timeout=30)
        self.assertIn("At most 40 answers", said.stdout, said.stderr)


if __name__ == "__main__":
    unittest.main()
