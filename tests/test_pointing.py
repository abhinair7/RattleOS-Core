"""Point at a record and say a few words. Each has to mean one change, or ask, and never touch another record."""

from contextlib import closing
from datetime import date
from pathlib import Path
import tempfile
import unittest

from apps import business
from launcher import pointing
from launcher.pointing import when


class PointingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "company.sqlite"
        business.start(self.file, "Halden", sample=True)

    def read(self):
        return pointing.Records(lambda name: {k: [r["id"] for r in rows] for k, rows in business.kept(self.file).items()} if name == "kept" else business.run(self.file, name, {}))

    def say(self, kind, ident, text, into=None):
        return pointing.meaning({"kind": kind, "id": ident}, text, into, self.read())

    def first(self, name, test=lambda r: True):
        return next(r for r in business.run(self.file, name, {}) if test(r))

    def test_a_few_words(self):
        going = self.first("machines", lambda m: not m["stopped"] and m["job"] and m["job"]["quantity"] - m["job"]["good"] > 6)
        stopped = self.first("machines", lambda m: m["stopped"])
        free = self.first("orders", lambda o: o["status"] == "open" and not o["invoice"])
        job, bill = going["job"], self.first("invoices", lambda i: i["status"] != "paid")
        part, stuff, who, firm = (self.first(n) for n in ("products", "materials", "customers", "suppliers"))
        coming = self.first("purchases", lambda p: p["status"] == "open")
        two = [p["name"] for p in business.run(self.file, "products", {})[:2]]
        for kind, ident, text, name, arguments in (
            ("machine", going["id"], "stopped, belt torn", "stop_machine", {"machine": going["id"], "reason": "belt torn"}),
            ("machine", going["id"], "It's down because of the Belt", "stop_machine", {"machine": going["id"], "reason": "the Belt"}),
            ("machine", stopped["id"], "it's running again", "restart_machine", {"machine": stopped["id"]}),
            ("machine", going["id"], "5 good 1 scrap", "report_output", {"work_order": job["id"], "good": 5, "scrap": 1}),
            ("machine", going["id"], f"make 20 {two[0]} by 2030-01-02", "create_work_order", {"product": two[0], "machine": going["id"], "quantity": 20, "due": "2030-01-02"}), ("product", part["id"], f"make 9 on {going['name']} by jan 2 2030", "create_work_order", {"product": part["id"], "machine": going["name"], "quantity": 9, "due": "2030-01-02"}),
            ("job", job["id"], "five", "report_output", {"work_order": job["id"], "good": 5, "scrap": 0}),
            ("job", job["id"], "2 broken", "report_output", {"work_order": job["id"], "good": 0, "scrap": 2}),
            ("order", free["id"], "Ship it", "ship_order", {"order": free["id"]}), ("order", free["id"], "shipped today", "ship_order", {"order": free["id"]}),
            ("order", free["id"], "please cancel", "cancel_order", {"order": free["id"]}), ("order", free["id"], "invoice due in 14 days", "create_invoice", {"order": free["id"], "due_in_days": 14}),
            ("invoice", bill["id"], "they paid", "mark_paid", {"invoice": bill["id"]}), ("order", bill["order"], "paid", "mark_paid", {"invoice": bill["id"]}),
            ("product", part["id"], "7", "set_stock", {"product": part["id"], "stock": 7}), ("product", part["id"], "only seven left", "set_stock", {"product": part["id"], "stock": 7}),
            ("product", part["id"], "warn me at 12", "set_reorder", {"product": part["id"], "reorder_at": 12}), ("material", stuff["id"], "we have 40", "count_material", {"material": stuff["id"], "stock": 40}),
            ("material", stuff["id"], "warn when below 9", "set_level", {"material": stuff["id"], "reorder_at": 9}),
            ("customer", who["id"], "email a.b@example.com", "update_customer", {"customer": who["id"], "email": "a.b@example.com"}), ("customer", who["id"], "phone is 555 0101", "update_customer", {"customer": who["id"], "phone": "555 0101"}),
            ("customer", who["id"], "keep it here", "keep_here", {"customer": who["id"], "stays": True}), ("supplier", firm["id"], "private", "keep_here", {"supplier": firm["id"], "stays": True}),
            ("customer", who["id"], f"order 2 {two[0]} and 1 {two[1]}", "create_order", {"customer": who["id"], "lines": [{"product": two[0], "quantity": 2}, {"product": two[1], "quantity": 1}]}),
            ("purchase", coming["id"], "cancel it", "cancel_purchase", {"purchase": coming["id"]}),
        ):
            with self.subTest(f"{kind}: {text}"):
                said = self.say(kind, ident, text)
                self.assertEqual((said["kind"], said.get("changes")), ("do", [{"name": name, "arguments": arguments}]), said)
                business.operation(name)
                business.accepts(name, arguments)
        came = self.say("purchase", coming["id"], "it all arrived")["changes"]
        self.assertEqual([(c["name"], c["arguments"]["good"]) for c in came], [("receive", x["quantity"] - x["good"]) for x in coming["lines"] if x["good"] < x["quantity"]])
        business.propose_all(self.file, [(c["name"], c["arguments"]) for c in came])

    def test_what_is_missing_is_asked_and_the_answer_completes_it(self):
        going, part = self.first("machines", lambda m: not m["stopped"]), self.first("products")
        for kind, ident, text, answer, field, value in (("machine", going["id"], "it stopped", "Belt torn", "reason", "Belt torn"), ("product", part["id"], "count it", "just 12", "stock", 12), ("product", part["id"], f"make 20 on {going['name']}", "2030-01-02", "due", "2030-01-02")):
            with self.subTest(text):
                asked = self.say(kind, ident, text)
                self.assertEqual((asked["kind"], asked["into"]["field"]), ("more", field))
                said = self.say(kind, ident, answer, asked["into"])
                self.assertEqual(said["changes"][0]["arguments"][field], value)
                business.propose_all(self.file, [(c["name"], c["arguments"]) for c in said["changes"]])
        self.assertEqual(self.say("product", part["id"], "lots", self.say("product", part["id"], "count it")["into"])["kind"], "help")

    def test_every_way_that_is_offered_can_be_done(self):
        answers = {"reason": "Belt torn", "good": "1", "product": "", "quantity": "", "stock": "4321", "reorder_at": "6", "email": "a@example.com", "phone": "555", "lines": ""}
        names = {k: business.run(self.file, k, {}) for k in ("products", "machines")}
        with closing(business.connect(self.file)) as db:
            sells = {r[0]: r[1] for r in db.execute("SELECT supplier, m.name || '|' || (least * pack) FROM offers JOIN materials m ON m.id=material")}
        seen = set()
        for kind, (where, _, _) in pointing.KINDS.items():
            for r in business.run(self.file, where, {})[:12]:
                for words in self.say(kind, r["id"], "").get("ways"):
                    said = pointing.meaning({"kind": kind, "id": r["id"], "way": words}, "", None, self.read())
                    if said["kind"] == "more":
                        field = said["into"]["field"]
                        if field == "lines" and kind == "supplier" and r["id"] not in sells:
                            continue
                        answer = answers[field] or {"product": f"20 {names['products'][0]['name']} by friday", "quantity": f"20 on {names['machines'][0]['name']} by friday", "lines": f"2 {names['products'][0]['name']}" if kind == "customer" else " ".join(reversed(sells.get(r["id"], "|").split("|")))}[field]
                        said = self.say(kind, r["id"], answer, said["into"])
                    with self.subTest(f"{kind} {r['id']}: {words}"):
                        self.assertEqual(said["kind"], "do", said)
                        try:
                            shown = business.propose_all(self.file, [(c["name"], c["arguments"]) for c in said["changes"]])
                            self.assertTrue(all(s[4] for s in shown))
                        except business.Refused as error:  # Such as an order whose parts aren't there yet.
                            self.assertRegex(str(error), "enough stock|only needs|enough|lack|short|needs")
                    seen.add((kind, words))
        self.assertGreater(len(seen), 18)

    def test_nothing_happens_by_accident(self):
        order, other = [o for o in business.run(self.file, "orders", {}) if o["status"] == "open"][:2]
        for text in ("don't ship it", "never ship", "maybe cancel", "do not cancel it", f"ship order {other['id']}", "hello", "banana 7 banana", "yes"):
            with self.subTest(text):
                self.assertNotEqual(self.say("order", order["id"], text)["kind"], "do")
        self.assertEqual(self.say("order", order["id"], "why is it late?")["kind"], "ask")
        for bad in (None, {}, {"kind": "order"}, {"kind": "company", "id": 1}, {"kind": "order", "id": "1"}, {"kind": "order", "id": 10**6}, {"kind": "order", "id": order["id"], "way": "Delete it"}):
            with self.assertRaises(ValueError):
                pointing.meaning(bad, "ship it", None, self.read())
        for into in ({"name": "take_everything", "arguments": {}, "field": "x"}, {"name": "set_stock", "arguments": 4, "field": "stock"}, {"name": "set_stock", "arguments": {}, "field": 4}):
            with self.assertRaises(ValueError):
                self.say("order", order["id"], "7", into)

    def test_days_as_people_say_them(self):
        today = date(2026, 12, 22)  # A Tuesday.
        for text, day in (("friday", "2026-12-25"), ("tuesday", "2026-12-29"), ("tomorrow", "2026-12-23"), ("today", "2026-12-22"), ("in 3 days", "2026-12-25"), ("in two weeks", "2027-01-05"), ("jan 5", "2027-01-05"), ("5th of January", "2027-01-05"), ("Dec 30", "2026-12-30"), ("2027-02-01", "2027-02-01"), ("march 3 2028", "2028-03-03")):
            self.assertEqual(str(when(text, today)), day, text)
        for text in ("soon", "feb 31", "", "13", "someday"):
            self.assertIsNone(when(text, today), text)


if __name__ == "__main__":
    unittest.main()
