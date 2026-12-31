"""The business records, and the desktop's assistant with its approval cards. No model runs here."""

from datetime import date
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from apps import business, server
from launcher import desk, gateway
from launcher.policy import HOST, Policy


# Whole numbers that a model gets as they are. Everything else in the records is an amount, a share or a time, and is written as one.
COUNTED = set("""id took order orders invoice invoices purchase purchases open_purchases open_orders work_order decision material_id jobs job about place stock counted reorder on_order quantity good bad rework scrap pieces
    least most pack days weeks passed sure service holding slip setup each minutes_lost low high found need have tried held now clear hidden missing short value low_only""".split())


class Amounts(unittest.TestCase):
    def test_a_model_never_sees_cents(self):
        with tempfile.TemporaryDirectory() as folder:
            made = desk.Desk(Path(folder).resolve(), Policy(True), lambda: [], lambda model, consent: None)
            made.start({"name": "Orion", "sample": True})
            read = lambda name, given=None: business.run(made.file, name, given or {})
            came = next(p["id"] for p in read("purchases") if any(line["good"] for line in p["lines"]))
            left = {}

            def walk(value, key, name):
                for k, v in (value.items() if isinstance(value, dict) else ((key, v) for v in value) if isinstance(value, list) else ()):
                    walk(v, k, name)
                if type(value) is int and key not in COUNTED:
                    left.setdefault(key, name)
            for name, (_, changes, *_rest) in business.OPERATIONS.items():
                if not changes:
                    walk(server.readable(read(name, {"follow_figure": {"figure": "spent"}, "trace_delivery": {"purchase": came}}.get(name))), "", name)
            self.assertEqual(left, {}, "Is this an amount? Then it belongs to MONEY in apps/server.py, otherwise to COUNTED here.")
            # The same number stands in the records in cents.
            steel, seen = next(m for m in read("materials") if m["cost"]), server.readable(read("materials"))
            self.assertEqual(next(m["cost"] for m in seen if m["id"] == steel["id"]), f"{steel['cost'] / 100:.2f}")
            self.assertIsNone(server.readable([{"cost": 0}])[0]["cost"])  # Nobody entered it, so it isn't free.
            spent, right = (server.readable(read("follow_figure", {"figure": f})) for f in ("spent", "right"))
            self.assertRegex(spent["now"], r"^\d+\.\d\d$")
            self.assertRegex(right["now"], r"^\d+\.\d%$")


class Records(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "company.sqlite"
        business.start(self.path, "Orion", "EUR", "19")
        self.do("add_customer", name="Meridian Satellites")
        self.do("add_product", name="Star tracker", price="100.05", stock=5, reorder_at=2)

    def do(self, operation, **arguments):
        return business.run(self.path, operation, arguments)

    def refused(self, words, operation, **arguments):
        with self.assertRaisesRegex(business.Refused, words):
            self.do(operation, **arguments)

    def test_an_order_from_start_to_payment(self):
        order = self.do("create_order", customer="meridian", lines=[{"product": "star", "quantity": 4}])
        self.assertEqual(order["total"], 40020)
        self.do("ship_order", order=order["id"])
        self.assertEqual(self.do("products")[0]["stock"], 1)
        self.assertEqual(len(self.do("summary")["low_stock"]), 1)
        bill = self.do("create_invoice", order=order["id"])
        self.assertEqual(bill["total"], 40020 + 7604)  # 19 percent of 400.20 is 76.038.
        self.assertEqual(self.do("customers")[0]["owes"], bill["total"])
        self.do("mark_paid", invoice=bill["id"])
        self.assertEqual(self.do("invoices", status="unpaid"), [])
        for operation, arguments in (("ship_order", {"order": 1}), ("create_invoice", {"order": 1}), ("mark_paid", {"invoice": 1})):
            self.refused("already", operation, **arguments)

    def test_what_needs_someone_follows_the_oldest_order_first(self):
        self.do("add_machine", name="Mill 1", kind="5-axis mill")
        for count in (3, 4):
            self.do("create_order", customer="meridian", lines=[{"product": "star", "quantity": count}])
        self.do("create_work_order", product="star", quantity=1, machine="mill", due="2020-01-31")
        found = self.do("summary")  # 5 in stock: the first order takes 3, the second gets 2, 1 is being made and 1 is planned nowhere.
        self.assertEqual([(w["order"], w["waits"][0]["short"], w["waits"][0]["missing"]) for w in found["waits"]], [(2, 2, 1)])
        self.assertEqual([(n["kind"], n["orders"], n["money"]) for n in found["needs"]], [("late", [2], 40020), ("missing", [2], 40020), ("ship", [1], 30015)])
        self.do("stop_machine", machine="Mill 1", reason="Tool change")
        self.assertEqual([n["kind"] for n in self.do("summary")["needs"]], ["stopped", "missing", "ship"])  # Its late job is the same problem.
        self.do("cancel_order", order=2)
        self.assertEqual([(n["kind"], n["money"]) for n in self.do("summary")["needs"]], [("ship", 30015), ("stopped", 0)])

    def test_a_work_order_from_plan_to_stock(self):
        self.do("add_machine", name="Mill 1", kind="5-axis mill")
        self.do("create_work_order", product="star", quantity=10, machine="mill", due="2020-01-31")
        self.assertEqual(self.do("work_orders")[0]["status"], "late")
        self.do("stop_machine", machine="Mill 1", reason="Tool change")
        self.refused("already stopped", "stop_machine", machine="Mill 1", reason="Again")
        self.assertEqual(self.do("summary")["stopped_machines"][0]["name"], "Mill 1")
        self.do("restart_machine", machine="Mill 1")
        self.assertEqual(self.do("machines")[0]["status"], "running")
        self.assertTrue(self.do("stops")[0]["ended"])
        self.refused("only needs 10", "report_output", work_order=1, good=11)
        self.do("report_output", work_order=1, good=6, scrap=1)
        self.do("report_output", work_order=1, good=4)
        self.refused("already finished", "report_output", work_order=1, good=1)
        self.assertEqual((self.do("work_orders")[0]["status"], self.do("products")[0]["stock"], self.do("machines")[0]["status"]), ("finished", 15, "free"))
        self.refused("look like", "create_work_order", product="star", quantity=1, machine="mill", due="tomorrow")

    def test_a_refused_change_leaves_nothing_behind(self):
        self.refused("no product", "create_order", customer="Meridian", lines=[{"product": "star", "quantity": 1}, {"product": "x", "quantity": 1}])
        self.assertEqual(self.do("orders"), [])
        order = self.do("create_order", customer="Meridian", lines=[{"product": "star", "quantity": 3}] * 2)["id"]
        self.refused("needs 6, has 5", "ship_order", order=order)
        self.assertEqual(self.do("products")[0]["stock"], 5)

    def test_bad_values(self):
        for price in ("1.234", "-1", "nan", "1e99", True, None, ""):
            self.refused("Price", "add_product", name="Bolt", price=price)
        for quantity in (0, -1, 1.5, "two", True, None):
            self.refused("Quantity", "create_order", customer="Meridian", lines=[{"product": "star", "quantity": quantity}])
        self.refused("already a customer", "add_customer", name="MERIDIAN  satellites")
        self.refused("accepts", "customers", sql="1")
        self.refused("no customer", "create_order", customer="' OR 1=1 --", lines=[{"product": "star", "quantity": 1}])

    def test_import_is_all_or_nothing(self):
        with self.assertRaisesRegex(business.Refused, "Row 3"):
            business.load(self.path, "products", "Name,Price\nBolt,1\nNut,x\n")
        self.assertEqual(len(self.do("products")), 1)
        business.load(self.path, "products", "\ufeffProduct name,Unit price,Price,Qty\nBolt,9,1.50,7\n\n")
        self.assertEqual([(p["price"], p["stock"]) for p in self.do("products", search="bolt")], [(150, 7)])

    def test_example_records_add_up(self):
        path = self.path.with_name("example.sqlite")
        business.start(path, "Example", sample=True)
        summary = business.run(path, "summary", {})
        self.assertTrue(summary["overdue_invoices"] and summary["to_ship"] and summary["low_stock"])
        self.assertTrue(all(i["due"] < date.today().isoformat() for i in summary["overdue_invoices"]))
        with self.assertRaisesRegex(business.Refused, "already set up"):
            business.start(path, "Again")

    def test_server_speaks_in_whole_amounts(self):
        reply = server.answer(self.path, "tools/call", {"name": "products", "arguments": {}})
        self.assertEqual(json.loads(reply["content"][0]["text"])[0]["price"], "100.05")
        self.assertTrue(server.answer(self.path, "tools/call", {"name": "drop", "arguments": {}})["isError"])


@unittest.skipUnless(HOST.is_file() and gateway.available(), "needs make host models")
class Assistant(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        patcher = patch.object(gateway, "PROFILES", base / "profiles")
        patcher.start()
        self.addCleanup(patcher.stop)
        models = [{"id": "here", "label": "Here", "cloud": False}, {"id": "away", "label": "Away", "cloud": True}]
        self.desk = desk.Desk(base, Policy(True), lambda: models, lambda model, consent: None)
        self.desk.start({"name": "Orion", "sample": True})
        self.desk.bounds.change({"model": "away", "on": True}, self.desk.every())  # An outside model is only there once a person let it in.

    def test_a_tool_that_an_update_brings_is_as_on_the_first_day(self):
        self.desk.allow(["products", "customers"])
        kept = self.desk.profile / "known.json"
        kept.write_text(json.dumps([name for name in business.OPERATIONS if name not in ("facts", "forget")]))
        self.assertEqual(self.desk.allowed(), {"products", "customers", "facts"})  # One that changes something still asks.
        self.desk.allow(["products", "customers"])  # Now a person has decided about it.
        self.assertEqual(self.desk.allowed(), {"products", "customers"})

    def events(self, *calls):
        """What Claude Code prints when it makes these calls and the gate refuses them."""
        for number, (name, arguments) in enumerate(calls):
            yield json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": str(number), "name": f"mcp__business__{name}", "input": arguments}]}})
            yield json.dumps({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": str(number), "is_error": True, "content": f"{desk.DENIED}. This setup"}]}})
        yield "not JSON"
        yield json.dumps({"type": "result", "result": "<think>hm</think>It is waiting for you."})

    def waiting(self, *calls):
        message = {"text": "", "steps": []}
        self.desk.follow(self.events(*calls), message)
        self.assertEqual(message["text"], "It is waiting for you.")
        return self.desk.view()["cards"]

    def test_what_a_window_shows_goes_along_but_private_windows_stay_here(self):
        shown = lambda window, **more: {"window": window, "name": "Data\nbases", "text": "Mill 1 | 81.5", "picked": "81.5", **more}
        # Stand in for the program that asks a model: keep the line that it is given, and its rules.
        told = Path(self.desk.home.parent) / "told"
        script = "import sys,json;open(sys.argv[1],'w').write(json.loads(sys.stdin.readline())+sys.argv[2]);print(json.dumps({'type':'result','result':'81.5'}))"
        def finish():
            until = time.time() + 20
            while self.desk.busy and time.time() < until:
                time.sleep(.02)
            return self.desk.chat[-1]
        with patch.object(desk, "ENGINE", Path("none")), patch.object(self.desk, "asks", lambda model, app, rules, asked, *more, **_: ([sys.executable, "-c", script, str(told), rules], json.dumps(asked) + "\n", None, iter)):
            self.desk.ask({"text": "How hot is it?", "app": "assistant", "window": "bases", "screen": shown("bases")})
            answer = finish()
            self.assertEqual((answer["text"], answer["model"], answer["saw"], answer["private"], answer["seen"]), ("81.5", "Here", True, True, ["outside", "records"]))
            text = told.read_text()
            self.assertLess(text.index("Mill 1 | 81.5"), text.index("person: How hot is it?"))
            self.assertIn("a window called Databases open", text)
            self.assertNotIn("Mill 1", json.dumps(self.desk.view()))  # The window isn't kept.
            self.desk.ask({"text": "And now?", "model": "away", "consent": True})
            finish()
            self.assertNotIn("How hot", told.read_text())  # A model elsewhere never hears of that window.
        for screen, model in ((shown("documents"), "away"), (shown("something new"), "away"), (shown("stock", text="x" * 20_000), "here"), ({"window": 1}, "here"), ("x", "here")):
            with self.assertRaises(ValueError, msg=screen):
                self.desk.ask({"text": "How hot is it?", "model": model, "consent": True, "screen": screen})

    def test_the_kernel_starts_with_reading_only(self):
        self.assertEqual({p["name"] for p in self.desk.permissions() if p["allowed"]}, set(business.OPERATIONS) - desk.WRITES)
        changed = self.desk.allow(["customers", "add_customer"])
        self.assertEqual({p["name"] for p in changed if p["allowed"]}, {"customers", "add_customer"})
        with self.assertRaises(ValueError):
            self.desk.allow(["shell"])

    def test_a_card_does_exactly_what_it_shows_once(self):
        call = {"name": "Bolt", "price": 12.5}
        card, = self.waiting(("add_product", call), ("add_product", dict(call)))
        self.assertEqual(card["details"], [["Name", "Bolt"], ["Price each", "12.50 USD"], ["In stock", "0"], ["Warn at", "0"]])
        self.assertEqual(card["state"], "waiting")
        view = self.desk.decide({"id": card["id"], "approve": True, "arguments": {"name": "Other", "price": 1}})
        self.assertEqual(view["cards"][0]["state"], "done", view["cards"][0])
        self.assertEqual(business.run(self.desk.file, "products", {"search": "Bolt"})[0]["price"], 1250)
        with self.assertRaisesRegex(ValueError, "already been decided"):
            self.desk.decide({"id": card["id"], "approve": True})
        self.assertEqual(list(self.desk.profile.glob("once-*")), [])
        self.assertFalse(next(p for p in self.desk.permissions() if p["name"] == "add_product")["allowed"])

    def test_declined_and_impossible_cards_change_nothing(self):
        before = business.run(self.desk.file, "orders", {})
        first, = self.waiting(("cancel_order", {"order": 50}), ("ship_order", {"order": 1}))  # Order 1 has shipped, so nobody is asked.
        self.assertIn("can't be done", next(turn["text"] for turn in self.desk.chat if turn["who"] == "note"))
        self.assertEqual(first["details"][0], ["Order", "50, open"])
        self.assertRegex(first["details"][-1][1], r"^[\d,]+\.\d\d USD$")
        self.desk.decide({"id": first["id"], "approve": "yes"})  # Only true approves.
        self.assertEqual([card["state"] for card in self.desk.view()["cards"]], ["declined"])
        self.assertEqual(business.run(self.desk.file, "orders", {}), before)

    def test_a_comparison_reads_no_file_that_the_page_names(self):
        seen = []
        self.desk.trials.start = seen.append
        self.desk.compare({"models": ["a"], "repeats": 1, "suite": "/etc/passwd"})
        self.assertEqual(seen, [{"models": ["a"], "repeats": 1}])

    def test_a_rehearsal_leaves_no_trace(self):
        before = business.run(self.desk.file, "products", {})
        business.propose(self.desk.file, "set_stock", {"product": "Magnetorquer", "stock": 3})
        self.assertEqual(business.run(self.desk.file, "products", {}), before)

    def test_an_answer_completes_the_change_it_was_asked_about(self):
        asked = self.desk.say({"text": "we have some magnetorquers left"})
        self.assertEqual((asked["kind"], asked["field"]), ("more", "stock"))
        into = {"name": asked["then"]["name"], "arguments": asked["then"]["arguments"], "field": asked["field"]}
        self.assertIn(["New count", "7"], self.desk.say({"text": "Seven.", "into": into})["details"])
        self.assertNotIn("id", self.desk.say({"text": "seven", "into": {**into, "name": "shell"}}))

    def test_a_card_is_void_once_its_records_change(self):
        order = {"customer": "Polar", "lines": [{"product": "Star tracker", "quantity": 2}]}
        card, = self.waiting(("create_order", order))
        self.assertIn(["Customer", "Polar Ground Stations"], card["details"])
        self.assertTrue(any("2 × Star tracker at" in value for _, value in card["details"]))
        # A new record with a closer name can't take the place of the one that was shown.
        business.run(self.desk.file, "add_customer", {"name": "Polar"})
        self.assertEqual(self.desk.cards[card["id"]]["arguments"]["customer"], business.run(self.desk.file, "customers", {"search": "Polar Ground"})[0]["id"])
        with closing(business.connect(self.desk.file)) as db:
            db.execute("UPDATE products SET price=price+1 WHERE name='Star tracker'")
        before = business.run(self.desk.file, "orders", {})
        done = self.desk.decide({"id": card["id"], "approve": True})["cards"][-1]
        self.assertEqual(done["state"], "failed")
        self.assertIn("records changed", done["said"])
        self.assertEqual(business.run(self.desk.file, "orders", {}), before)

    def test_a_change_that_cannot_be_meant_gets_no_card(self):
        self.assertEqual(self.waiting(("set_stock", {"product": "nonsense", "stock": 1})), [])
        self.assertIn("no product called nonsense", self.desk.chat[-1]["text"])
        # The reason can name records, so only the person sees it.
        self.assertEqual(self.waiting(("create_order", {"customer": "a", "lines": []})), [])
        self.assertIn("Aquila Defense Systems", self.desk.chat[-1]["text"])
        self.desk.chat.append({"who": "assistant", "text": ""})
        self.assertNotRegex("".join(self.desk.earlier(self.desk.told(False))), "Aquila|nonsense")

    def test_taking_a_permission_away_stops_the_assistant(self):
        self.desk.allow(["customers", "add_customer"])
        self.desk.child = child = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.desk.allow(["customers", "add_customer", "orders"])
        self.assertIsNone(child.poll())
        self.desk.allow(["customers"])
        self.assertIsNotNone(child.poll())
        self.assertIn("permission", self.desk.stopped)

    def test_companies_keep_apart(self):
        other = desk.Desk(self.desk.home.parent / "other", Policy(True), list, None)
        self.desk.allow(list(business.OPERATIONS))
        self.assertEqual(other.allowed(), set(business.OPERATIONS) - desk.WRITES)
        other.home.mkdir(parents=True)
        (other.home / "setup.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "belongs to an AI setup"):
            other.start({"name": "Orion"})

    def test_the_gate_refuses_other_arguments(self):
        routes = self.desk.profile / "routes.json"
        self.desk.write_routes(routes, [{"name": "ship_order", "arguments": {"order": 50}}])
        lines = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
            {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list", "params": {}},
            {"id": 3, "method": "tools/call", "params": {"name": "ship_order", "arguments": {"order": 49}}},
        ]
        done = subprocess.run(self.desk.gate(routes), input="".join(json.dumps(dict(l, jsonrpc="2.0")) + "\n" for l in lines), capture_output=True, text=True, timeout=60)
        self.assertIn(desk.DENIED, json.loads(done.stdout.splitlines()[-1])["error"]["message"])

    def test_stopping_what_has_just_ended_is_no_error(self):
        # Nobody has collected this one yet. macOS answers "not permitted" here, and that once looked like a failed answer.
        child = subprocess.Popen(["true"], start_new_session=True)
        os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT) if hasattr(os, "waitid") else time.sleep(0.5)
        desk.end(child)
        self.assertEqual(child.wait(5), 0)
        desk.end(child)

    def test_cloud_needs_consent_and_stopping_ends_everything(self):
        with self.assertRaisesRegex(ValueError, "Anthropic"):
            self.desk.ask({"text": "What is a spindle?", "model": "away"})
        with self.assertRaisesRegex(ValueError, "isn't there any more"):
            self.desk.ask({"text": "What is a spindle?", "model": "other"})
        shell = subprocess.Popen(["sh", "-c", "sleep 60 & echo $!; wait"], stdout=subprocess.PIPE, text=True, start_new_session=True)
        inner = int(shell.stdout.readline())
        self.desk.child = shell
        self.desk.stop()
        shell.wait(5)
        shell.stdout.close()
        with self.assertRaises(ProcessLookupError):
            for _ in range(200):
                os.kill(inner, 0)
                time.sleep(0.01)


if __name__ == "__main__":
    unittest.main()
