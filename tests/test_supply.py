"""Buying: suppliers, materials, purchase orders, deliveries, the plan made from them, and files from other programs."""

import contextlib
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import random
import sqlite3
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

from apps import business, records, supply
from launcher import voice
from launcher.bases import ENGINE, Bases
from launcher.desk import HOST, Desk
from launcher.supply import Supply
from tests.test_agents import on_a_server

ago = lambda n: (date.today() - timedelta(days=n)).isoformat()  # noqa: E731


class Base(unittest.TestCase):
    sample = False

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "company.sqlite"
        business.start(self.path, "Orion", "EUR", "19", self.sample)

    def do(self, operation, **arguments):
        return business.run(self.path, operation, arguments)

    def refused(self, words, operation, **arguments):
        with self.assertRaisesRegex(business.Refused, words):
            self.do(operation, **arguments)

    def one(self, operation, **arguments):
        return self.do(operation, **arguments)[0]


class Buying(Base):
    def setUp(self):
        super().setUp()
        self.do("add_supplier", name="Calder Titanium", contact="Rhea Calder", email="rhea@calder.example")
        self.do("add_material", name="Titanium bar", unit="m", cost="200", stock=30, reorder_at=12)
        self.do("set_offer", supplier="calder", material="titanium", price="212.50", days=35, least=10, pack=5)

    def test_from_the_order_to_the_shelf(self):
        self.refused("from 10 m up, in packs of 5", "create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": 12}])
        self.refused("before today", "create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": 10}], due=ago(1))
        made = self.do("create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": 20}])
        self.assertEqual(made["total"], 425000)
        self.assertIn("wasn't sent", made["done"])
        order = self.one("purchases")
        self.assertEqual((order["lines"][0]["due"], order["late"], self.one("materials")["on_order"]), (ago(-35), False, 20))
        self.refused("Only 20 more", "receive", purchase=1, material="titanium", good=21)
        self.refused("how many arrived", "receive", purchase=1, material="titanium", good=0)
        self.assertIn("More is still to come", self.do("receive", purchase=1, material="titanium", good=15, bad=2)["done"])
        self.assertEqual((self.one("materials")["stock"], self.one("materials")["on_order"], self.one("purchases")["status"]), (45, 5, "open"))
        self.do("receive", purchase=1, material="titanium", good=5)
        self.assertEqual((self.one("materials")["stock"], self.one("purchases")["status"]), (50, "received"))
        self.refused("already received", "receive", purchase=1, material="titanium", good=1)
        self.refused("already received", "cancel_purchase", purchase=1)

    def test_a_price_is_needed_before_an_order(self):
        self.do("add_supplier", name="Norrholm")
        self.refused("has no price for Titanium bar", "create_purchase", supplier="Norrholm", lines=[{"material": "titanium", "quantity": 10}])
        self.assertEqual(self.do("purchases"), [])  # Nothing is left of an order that was refused halfway.
        self.refused("at least one material", "create_purchase", supplier="calder", lines=[])
        self.refused("isn't an email", "add_supplier", name="X", email="nobody")
        self.refused("already a material", "add_material", name="titanium BAR")

    def test_making_parts_takes_materials(self):
        self.do("add_product", name="Ring", price="10")
        self.do("add_machine", name="Mill 1")
        self.do("set_recipe", product="ring", material="titanium", quantity=3)
        self.do("create_work_order", product="ring", quantity=20, machine="Mill 1", due=ago(-9))
        self.do("report_output", work_order=1, good=4, scrap=1)
        self.assertEqual(self.one("materials")["stock"], 15)  # Scrap was made of something too.
        said = self.do("report_output", work_order=1, good=6)["done"]
        self.assertIn("Titanium bar (18 used, 15 counted)", said)
        self.assertEqual(self.one("materials")["stock"], 0)
        # The ten that are left need 30, and nobody ordered them.
        short = [n for n in self.do("summary")["needs"] if n["kind"] == "part"][0]
        self.assertEqual((short["material"], short["short"], short["jobs"]), ("Titanium bar", 30, [1]))
        self.do("create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": 30}])
        self.assertFalse([n for n in self.do("summary")["needs"] if n["kind"] == "part"])
        with closing(business.connect(self.path)) as db:
            db.execute("UPDATE purchase_lines SET due=?", (ago(3),))
        late = [n for n in self.do("summary")["needs"] if n["kind"] == "delivery"][0]
        self.assertEqual((late["supplier"], late["since"], late["jobs"]), ("Calder Titanium", ago(3), [1]))

    def test_what_a_person_approves_is_what_is_done(self):
        given = {"supplier": "calder", "lines": [{"material": "titanium", "quantity": 20}]}
        exact, shown, seal = business.propose(self.path, "create_purchase", given)
        self.assertIn(["Total", "4,250.00 EUR"], [list(x) for x in shown])
        self.assertIn(["Sent to the supplier", "No"], [list(x) for x in shown])
        self.do("set_offer", supplier="calder", material="titanium", price="999", days=35)
        with self.assertRaisesRegex(business.Refused, "changed after this was shown"):
            business.run(self.path, "create_purchase", exact, approved=seal)
        self.assertEqual(self.do("purchases"), [])

    def test_a_purchase_keeps_the_day_that_was_shown(self):
        given = {"supplier": "calder", "lines": [{"material": "titanium", "quantity": 20}]}
        exact, shown, seal = business.propose(self.path, "create_purchase", given)
        when = ago(-35)
        self.assertEqual(exact["lines"], [{"material": 1, "quantity": 20, "due": when}])
        self.assertIn(["Material", f"20 m of Titanium bar at 212.50 EUR, for {when}"], [list(x) for x in shown])
        self.do("set_offer", supplier="calder", material="titanium", price="212.50", days=90, least=10, pack=10)
        business.run(self.path, "create_purchase", exact, approved=seal)
        self.assertEqual(self.one("purchases")["lines"][0]["due"], when)
        self.do("create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": 10, "due": ago(-3)}, {"material": "titanium", "quantity": 10}], due=ago(-9))
        self.assertEqual([x["due"] for x in self.do("purchases")[0]["lines"]], [ago(-3), ago(-9)])
        self.refused("before today", "create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": 10, "due": ago(1)}])

    def test_what_making_parts_takes_is_shown_and_sealed(self):
        self.do("add_product", name="Ring", price="10")
        self.do("add_machine", name="Mill 1")
        self.do("set_recipe", product="ring", material="titanium", quantity=3)
        self.do("create_work_order", product="ring", quantity=20, machine="Mill 1", due=ago(-9))
        given = {"work_order": 1, "good": 4, "scrap": 1}
        exact, shown, seal = business.propose(self.path, "report_output", given)
        self.assertIn(["Takes", "15 m of Titanium bar, of 30 in stock"], [list(x) for x in shown])
        for name, change in (("set_recipe", {"product": "ring", "material": "titanium", "quantity": 1}), ("count_material", {"material": "titanium", "stock": 29})):
            with self.subTest(name):
                self.do(name, **change)
                with self.assertRaisesRegex(business.Refused, "changed after this was shown"):
                    business.run(self.path, "report_output", exact, approved=seal)
        self.assertEqual((self.one("work_orders")["good"], self.one("materials")["stock"]), (0, 29))

    def test_amounts_stay_within_what_the_file_can_add_up(self):
        most = 10**9
        self.do("add_product", name="Ring", price="1")
        self.do("add_machine", name="Mill 1")
        self.do("set_recipe", product="ring", material="titanium", quantity=most)
        self.do("create_work_order", product="ring", quantity=most, machine="Mill 1", due=ago(-9))
        self.refused("would take 1,000,000,000,000,000,000 m of Titanium bar", "report_output", work_order=1, good=0, scrap=most)
        for _ in range(12):
            self.do("report_output", work_order=1, good=1)
        self.do("set_offer", supplier="calder", material="titanium", price=most, days=3)
        self.refused("too large", "create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": most}])
        self.do("set_offer", supplier="calder", material="titanium", price=100, days=3)
        self.do("create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": most}])
        self.do("add_customer", name="Big")
        self.do("add_product", name="Dear", price=most)
        self.refused("too large", "create_order", customer="Big", lines=[{"product": "Dear", "quantity": 1000}])
        with closing(business.connect(self.path)) as db:
            held = supply.everything(db)
        self.assertEqual((sum(u["quantity"] for u in held["uses"]), held["lines"][0]["quantity"]), (12 * most, most))
        self.do("summary")

    def test_rejected_ones_are_still_to_come(self):
        for _ in range(2):
            self.do("create_purchase", supplier="calder", lines=[{"material": "titanium", "quantity": 10}])
        state = lambda: {name: self.do(name) for name in ("purchases", "materials", "suppliers", "products", "customers", "machines")}  # noqa: E731
        self.do("receive", purchase=1, material="titanium", good=0, bad=10)
        said = voice.understand("we received 10 titanium bars", state())  # Both orders still wait for ten good ones, so it has to ask.
        self.assertEqual((said["kind"], [x["label"] for x in said["options"]]), ("choose", ["Purchase order 1", "Purchase order 2"]))
        self.do("receive", purchase=2, material="titanium", good=10)
        said = voice.understand("we received 10 titanium bars", state())
        self.assertEqual((said["kind"], said["name"], said["arguments"]["purchase"]), ("do", "receive", 1))

    def test_the_desktop_does_only_what_it_showed_and_once(self):
        desk = Desk.__new__(Desk)
        desk.file, desk.lock, desk.waiting = self.path, threading.Lock(), {}
        buy = {"name": "create_purchase", "arguments": {"supplier": 1, "lines": [{"material": 1, "quantity": 20}]}}
        meant = desk.do(buy)
        self.assertEqual((self.do("purchases"), meant["changes"][0]["label"]), ([], "Create a purchase order"))
        self.assertIn("Nobody is told yet", meant["changes"][0]["final"])
        self.do("set_offer", supplier="calder", material="titanium", price="999", days=35)
        with self.assertRaisesRegex(business.Refused, "changed after this was shown"):
            desk.confirm({"id": meant["id"], "yes": True})
        for wrong in (None, "", 0, "0" * 32, [], {}, meant["id"]):
            with self.subTest(wrong), self.assertRaisesRegex(ValueError, "already done or decided"):
                desk.confirm({"id": wrong, "yes": True})
        meant = desk.do(buy)
        self.assertEqual(desk.confirm({"id": meant["id"], "yes": True})["total"], 20 * 99900)
        with self.assertRaisesRegex(ValueError, "already done or decided"):  # A second click, or a request that is sent again.
            desk.confirm({"id": meant["id"], "yes": True})
        meant = desk.do(buy)
        self.assertEqual(desk.confirm({"id": meant["id"], "yes": 1})["done"], "Nothing was changed.")
        self.assertEqual(len(desk.do({"name": "purchases"})), 1)  # Reading needs no second step.
        self.assertTrue(set(business.FINAL) <= {name for name, x in business.OPERATIONS.items() if x[1]})
        for wrong in ([], {}, "x", [buy, {"name": "purchases"}], [None], [buy] * 5001):
            with self.assertRaisesRegex(business.Refused, "no such change"):
                desk.do({"changes": wrong})

    def test_several_changes_are_done_together_or_not_at_all(self):
        self.do("add_supplier", name="Norrholm")
        self.do("set_offer", supplier="norrholm", material="titanium", price="10", days=3)
        wanted = [("create_purchase", {"supplier": who, "lines": [{"material": 1, "quantity": 20}]}) for who in (1, 2)]
        held = business.propose_all(self.path, wanted)
        self.do("set_offer", supplier="norrholm", material="titanium", price="20", days=3)
        with self.assertRaisesRegex(business.Refused, "changed after this was shown"):
            business.run_all(self.path, [(n, exact, seal) for n, exact, _, seal, _ in held])
        self.assertEqual(self.do("purchases"), [])
        self.assertEqual([x["id"] for x in business.run_all(self.path, [(n, exact, seal) for n, exact, _, seal, _ in business.propose_all(self.path, wanted)])], [1, 2])
        # The second of two deliveries is shown with what the first will have changed.
        arrive = [("receive", {"purchase": 1, "material": 1, "good": 5}), ("receive", {"purchase": 1, "material": 1, "good": 15})]
        held = business.propose_all(self.path, arrive)
        self.assertEqual([dict(shown)["Promised for"].split(", ")[1] for _, _, shown, *_ in held], ["20 m still to come", "15 m still to come"])
        business.run_all(self.path, [(n, exact, seal) for n, exact, _, seal, _ in held])
        self.assertEqual(self.do("purchases")[1]["status"], "received")

    def test_what_is_shown_is_read_in_the_same_moment_as_its_seal(self):
        given = {"supplier": 1, "lines": [{"material": 1, "quantity": 20}]}
        read = business.details

        def slow(db, name, arguments):
            said = read(db, name, arguments)
            with closing(business.connect(self.path)) as other:  # Someone else changes the price right after it was read.
                other.execute("PRAGMA busy_timeout=0")
                with contextlib.suppress(sqlite3.OperationalError):
                    other.execute("UPDATE offers SET price=99000")
            return said

        with patch.object(business, "details", slow):
            exact, shown, seal = business.propose(self.path, "create_purchase", given)
        self.assertEqual(dict(shown)["Total"], "4,250.00 EUR")
        self.assertEqual(business.run(self.path, "create_purchase", exact, approved=seal)["total"], 425000)

    def test_a_delivery_goes_to_the_line_that_was_picked(self):
        self.do("create_purchase", supplier="calder", lines=[{"material": 1, "quantity": 10, "due": ago(-1)}, {"material": 1, "quantity": 10, "due": ago(-10)}])
        first, second = self.do("purchases")[0]["lines"]
        exact, shown, seal = business.propose(self.path, "receive", {"purchase": 1, "material": 1, "good": 10, "line": second["id"]})
        self.assertEqual((exact["line"], dict(shown)["Promised for"]), (second["id"], f"{ago(-10)}, 10 m still to come"))
        business.run(self.path, "receive", exact, approved=seal)
        self.assertEqual([x["good"] for x in self.do("purchases")[0]["lines"]], [0, 10])
        self.refused("Only 0 more", "receive", purchase=1, material=1, good=1, line=second["id"])
        self.refused("isn't Titanium bar on purchase order 1", "receive", purchase=1, material=1, good=1, line=99)
        self.assertEqual(business.propose(self.path, "receive", {"purchase": 1, "material": 1, "good": 1})[0]["line"], first["id"])

    def test_rules_have_limits(self):
        self.do("set_planning", service=98, placing="45.50")
        self.assertEqual(self.do("planning"), {"service": 98, "holding": 20, "placing": 4550, "slip": 0})
        for words, rule in (("99 of 100", {"service": 100}), ("50 or more", {"service": 20}), ("100 percent a year", {"holding": 101}), ("at most 100 percent", {"slip": 101})):
            self.refused(words, "set_planning", **rule)


class Files(Base):
    PAST = """Vendor;Item;PO Number;Qty;Order date;Promised date;Received date;Received quantity;Unit price
Calder;Titanium bar;77;100;03.02.2026;10.03.2026;24.03.2026;100;212,00
Calder;Titanium screw;77;500;03.02.2026;24.02.2026;24.02.2026;480;1,90
Norrholm;Titanium bar;78;50;15.04.2026;14.05.2026;;;220,00
"""

    def load(self, kind, words):
        return business.load(self.path, kind, words)

    def test_past_orders_bring_everything_along(self):
        self.assertEqual(self.load("purchases", self.PAST)["done"], "Added 3 deliveries and orders.")
        orders = {o["reference"]: o for o in self.do("purchases")}
        self.assertEqual({k: (v["supplier"], v["day"], v["status"], len(v["lines"])) for k, v in orders.items()}, {"77": ("Calder", "2026-02-03", "open", 2), "78": ("Norrholm", "2026-04-15", "open", 1)})
        bar = self.one("materials", search="bar")
        self.assertEqual((bar["cost"], [(o["supplier"], o["price"], o["days"]) for o in bar["offers"]], bar["on_order"]), (22000, [("Calder", 21200, 35), ("Norrholm", 22000, 29)], 50))
        self.assertEqual(self.load("uses", "item,date,quantity\nTitanium bar,2026-03-30,12\n")["done"], "Added 1 rows of use.")

    def test_a_file_is_taken_whole_or_not_at_all(self):
        for words, kind, file in (
            ("Row 3: It arrived before it was ordered", "purchases", "supplier,item,qty,order date,due,received\nA,B,1,2026-01-10,2026-01-20,2026-01-20\nA,B,1,2026-01-10,2026-01-20,2026-01-02\n"),
            ("can be read as day and month or as month and day", "purchases", "supplier,item,qty,order date,due\nA,B,1,03/04/2026,05/06/2026\n"),
            ("isn't a date", "purchases", "supplier,item,qty,order date,due\nA,B,1,2026-02-30,2026-05-06\n"),
            ("a column called promised date", "purchases", "supplier,item,qty,order date\nA,B,1,2026-01-10\n"),
            ("There is no material called Steel", "uses", "item,date,qty\nSteel,2026-01-10,1\n"),
            ("Row 2: Quantity has to be a whole number", "purchases", "supplier,item,qty,order date,due\nA,B,1.5,2026-01-10,2026-05-06\n"),
            ("headings and no rows", "suppliers", "name\n"), ("empty", "suppliers", "  "), ("what the file holds", "weather", "a\n1\n"),
        ):
            with self.subTest(words), self.assertRaisesRegex(business.Refused, words):
                self.load(kind, file)
        self.assertEqual((self.do("suppliers"), self.do("materials"), self.do("purchases")), ([], [], []))

    def test_dates_in_every_common_form(self):
        self.assertEqual(records.dated(["13/04/2026", "03/04/2026"]), ["2026-04-13", "2026-04-03"])
        self.assertEqual(records.dated(["04/13/26", "03/04/26"]), ["2026-04-13", "2026-03-04"])
        self.assertEqual(records.dated(["2026-04-13T08:00:00", "2026/4/3"]), ["2026-04-13", "2026-04-03"])

    def test_numbers_in_every_common_form(self):
        for given, meant in (
            (["12,50"], ["12.50"]), (["1.234,50", "3,10", "2.000"], ["1234.50", "3.10", "2000"]), (["12.50", "1,234"], ["12.50", "1234"]), (["1 234,50"], ["1234.50"]),
            (["1'234.50"], ["1234.50"]), (["1.234.567"], ["1234567"]), (["0,125"], ["0.125"]), (["1234", "none"], ["1234", "none"]), (["-3,50"], ["-3.50"]),
        ):
            with self.subTest(given):
                self.assertEqual(records.plain(given), meant)
        for words, given in (("two ways", ["1.000"]), ("two ways", ["1,234", "17"]), ("some a point", ["1.5", "2,5"]), ("isn't a number", ["1.2345,5", "3,1"])):
            with self.subTest(given), self.assertRaisesRegex(business.Refused, words):
                records.plain(given)
        self.assertEqual((records.cents("212,00", "Price"), records.cents("1.234,50", "Price"), records.cents(3, "Price")), (21200, 123450, 300))

    def test_a_file_that_comes_twice_is_counted_once(self):
        self.load("purchases", self.PAST)
        held = self.do("purchases")
        said = self.load("purchases", self.PAST)["done"]
        self.assertEqual((said, self.do("purchases")), ("Added 0 deliveries and orders. 3 were here already.", held))
        # The same file a month later: what was missing has come, and there is one more order.
        later = self.PAST.replace("24.02.2026;480", "20.03.2026;500").replace("14.05.2026;;", "14.05.2026;18.05.2026;50") + "Norrholm;Titanium bar;79;20;01.06.2026;30.06.2026;;;220,00\n"
        self.assertEqual(self.load("purchases", later)["done"], "Added 1 deliveries and orders. More has arrived on 2 that were here, which goes into stock. 1 were here already.")
        self.assertEqual({m["name"]: (m["stock"], m["on_order"]) for m in self.do("materials")}, {"Titanium bar": (50, 20), "Titanium screw": (20, 0)})
        orders = {o["reference"]: o for o in self.do("purchases")}
        self.assertEqual({k: (o["status"], [(l["good"], l["bad"]) for l in o["lines"]]) for k, o in orders.items()}, {"77": ("received", [(100, 0), (500, 0)]), "78": ("received", [(50, 0)]), "79": ("open", [(0, 0)])})
        # Without a number, the supplier, material, amount and both dates tell that it is the same.
        bare = "supplier,item,qty,order date,due\nCalder,Titanium bar,7,2026-05-01,2026-06-05\nCalder,Titanium bar,7,2026-05-01,2026-06-05\n"
        self.assertEqual([self.load("purchases", bare)["done"].split(".")[0] for _ in range(2)], ["Added 2 deliveries and orders", "Added 0 deliveries and orders"])
        self.assertEqual([self.load("uses", "item,date,quantity\nTitanium bar,2026-03-30,12\nTitanium bar,2026-03-30,12\n")["done"] for _ in range(2)], ["Added 2 rows of use.", "Added 0 rows of use. 2 were here already."])
        with self.assertRaisesRegex(business.Refused, "Order 77 is here already with other terms"):
            self.load("purchases", self.PAST.replace("77;100", "77;110"))

    def test_the_order_of_the_rows_does_not_matter(self):
        head, rows = "supplier,item,qty,order date,due,po,received,good\n", ["Acme,Steel,10,2026-10-01,2026-10-08,77,,\n", "Acme,Steel,10,2026-10-01,2026-10-08,77,2026-10-08,10\n"]
        self.load("purchases", head + "".join(rows))
        held = self.do("purchases")
        for file in (rows[::-1], rows):
            self.assertIn("2 were here already", self.load("purchases", head + "".join(file))["done"])
            self.assertEqual(self.do("purchases"), held)
        with self.assertRaisesRegex(business.Refused, "Row 2: Here, 10 of this arrived by 2026-10-08. The file says 4"):
            self.load("purchases", head + "Acme,Steel,10,2026-10-01,2026-10-08,77,2026-10-08,4\n" + rows[0])

    def test_what_arrived_has_to_be_possible(self):
        head = "supplier,item,qty,order date,due,po,received,good\n"
        self.load("purchases", head + "Acme,Steel,10,2026-10-01,2026-10-08,77,,\n")
        for words, line in (("1,000 arrived, but only 10 were ordered", "2026-10-08,1000"), ("is still to come", f"{ago(-3)},10")):
            with self.subTest(words), self.assertRaisesRegex(business.Refused, "Row 2: .*" + words):
                self.load("purchases", head + "Acme,Steel,10,2026-10-01,2026-10-08,77," + line + "\n")
        with self.assertRaisesRegex(business.Refused, "2 arrived, but only 1 were ordered"):
            self.load("purchases", head + "Acme,Steel,1,2026-10-02,2026-10-08,78,2026-10-08,2\n")
        with self.assertRaisesRegex(business.Refused, "is still to come"):
            self.load("uses", f"item,date,quantity\nSteel,{ago(-1)},12\n")
        self.assertEqual((self.one("materials")["stock"], self.one("purchases")["status"]), (0, "open"))
        self.load("purchases", head + "Acme,Steel,10,2026-10-01,2026-10-08,77,2026-10-09,11\n")  # One more than ordered is common.
        self.assertEqual((self.one("materials")["stock"], self.one("purchases")["status"]), (11, "received"))
        # That order was complete. If the file has one more line that is on its way, the order is open again.
        self.load("purchases", head + "Acme,Steel,10,2026-10-01,2026-10-08,77,2026-10-09,11\n" + f"Acme,Copper,5,2026-10-01,{ago(-9)},77,,\n")
        self.assertEqual((self.one("purchases")["status"], [(m["name"], m["on_order"]) for m in self.do("materials")]), ("open", [("Copper", 5), ("Steel", 0)]))

    def test_a_closed_order_stays_closed(self):
        head, first = "supplier,item,qty,order date,due,po\n", "Acme,Steel,10,2026-10-01,2026-10-08,77\n"
        self.load("purchases", head + first)
        self.do("cancel_purchase", purchase=1)
        held = self.do("purchases")
        with self.assertRaisesRegex(business.Refused, "Row 3: Order 77 is closed here"):
            self.load("purchases", head + first + "Acme,Copper,1,2026-10-01,2026-10-08,77\n")
        self.assertEqual((self.do("purchases"), [m["name"] for m in self.do("materials")]), (held, ["Steel"]))

    def test_what_arrived_needs_its_day(self):
        with self.assertRaisesRegex(business.Refused, "Row 4: 50 arrived, but the row doesn't say on which day"):
            self.load("purchases", self.PAST.replace("14.05.2026;;", "14.05.2026;;50"))
        self.assertEqual(self.do("suppliers"), [])

    def test_the_newest_price_counts_whatever_the_order_of_the_rows(self):
        rows = ["Calder,Bar,10,2026-05-01,2026-05-31,300", "Calder,Bar,10,2026-01-01,2026-01-11,200"]
        for order in (rows, rows[::-1]):
            with self.subTest(order):
                with closing(business.connect(self.path)) as db:
                    for table in ("purchase_lines", "purchases", "offers"):
                        db.execute(f"DELETE FROM {table}")
                self.load("purchases", "supplier,item,qty,order date,due,price\n" + "\n".join(order))
                bar = self.one("materials")
                self.assertEqual((bar["cost"], [(o["price"], o["days"]) for o in bar["offers"]]), (30000, [(30000, 30)]))
        # A row without a price says nothing about it. And what a person enters today is newer than any old file.
        said = self.load("purchases", "supplier,item,qty,order date,due\nCalder,Bar,10,2026-06-01,2026-06-05\n")["done"]
        self.assertIn("no price", said)
        self.assertEqual((self.one("materials")["cost"], self.one("materials")["offers"][0]["price"]), (30000, 30000))
        self.do("set_offer", supplier="calder", material="bar", price="333", days=40)
        self.load("purchases", "supplier,item,qty,order date,due,price\nCalder,Bar,10,2026-06-02,2026-06-05,250\n")
        self.assertEqual([(o["price"], o["days"]) for o in self.one("materials")["offers"]], [(33300, 40)])


@unittest.skipUnless(ENGINE.is_file(), "needs the engine")
class Planned(Base):
    sample = True

    def test_the_example_company(self):
        desk = Supply(self.path)
        said = desk.view()
        self.assertIs(desk.view(), said)  # Nothing changed, so nothing is worked out again.
        names = {m["id"]: m["name"] for m in self.do("materials")}
        late = next(a for a in said["arriving"] if names[a["material"]] == "Titanium bar, 40 mm")
        self.assertEqual((late["due"], late["orders"], late["late"]), (ago(5), [50], 1.0))
        self.assertTrue(late["low"] <= late["when"] <= late["high"])
        firms = {s["name"]: s["id"] for s in self.do("suppliers")}
        self.assertEqual([s["id"] for s in said["suppliers"] if s["says"] == "worse"], [firms["Calder Titanium"]])
        before, after = said["tried"]["short"]
        self.assertLess(after, before)
        self.assertLess(said["tried"]["sure"]["short"][2], 0.05)
        for m in said["materials"]:
            self.assertGreaterEqual(m["plan"]["point"], 1)
            self.assertEqual(m["plan"]["others"], sorted(m["plan"]["others"], key=lambda o: o["more"]))
        # A stricter promise needs more on the shelf.
        self.do("set_planning", service=99)
        strict = {m["id"]: m["plan"]["point"] for m in desk.view()["materials"]}
        self.assertTrue(all(strict[m["id"]] >= m["plan"]["point"] for m in said["materials"]))
        with self.assertRaisesRegex(ValueError, "only while it has no suppliers"):
            desk.example()

    def signals(self):
        """The supply chain of the example company, with databases beside it."""
        home = self.path.parent / "home"
        home.mkdir()
        bases = Bases(home, HOST)
        self.addCleanup(bases.stop)
        return Supply(self.path, home, bases), bases

    def table(self, bases, rows, name="Counts", head="Day,Count"):
        return bases.create({"name": name, "table": "Counted", "csv": "\n".join([head, *rows])})["id"]

    def test_a_signal_changes_the_plan_only_while_it_helps(self):
        desk, _ = self.signals()
        before = desk.view()
        # The company's own counts are tried without anyone asking. The example has too few weeks of them.
        self.assertEqual([(s["id"], s["kept"], s["tested"]) for s in before["signals"]], [("orders", False, 0), ("overdue", False, 0), ("stops", False, 0)])
        ident = desk.listen({"do": "example"})["id"]
        after = desk.view()
        said = next(s for s in after["signals"] if s["id"] == ident)
        self.assertTrue(said["kept"] and 0 < said["low"] < said["gain"] < said["high"])
        for old, new in zip(before["materials"], after["materials"]):
            self.assertEqual(new["signal"]["id"], ident)
            self.assertAlmostEqual(new["week"], old["week"] * new["signal"]["lift"], places=6)
        desk.listen({"do": "leave out", "id": ident})
        self.assertEqual(desk.view()["materials"], before["materials"])
        desk.listen({"do": "try", "id": ident})
        self.assertEqual(desk.view()["materials"], after["materials"])
        desk.listen({"do": "remove", "id": ident})
        self.assertEqual(desk.view(), before)
        with self.assertRaisesRegex(ValueError, "no such signal"):
            desk.listen({"do": "leave out", "id": ident})

    def test_what_has_nothing_to_do_with_use_is_not_let_in(self):
        desk, bases = self.signals()
        dice = random.Random(3)
        base = self.table(bases, [f"{ago(back)},{dice.randint(0, 40)}" for back in range(0, 728, 2)])
        for name, number, adds in (("Visitors", "Count", True), ("Entries", None, True), ("Oil price", "Count", False)):
            desk.listen({"do": "add", "name": name, "base": base, "table": "Counted", "day": "Day", "number": number, "adds": adds})
        said = desk.view()
        self.assertEqual([(s["name"], s["kept"]) for s in said["signals"][3:]], [("Visitors", False), ("Entries", False), ("Oil price", False)])
        self.assertTrue(all(s["tested"] > 50 for s in said["signals"][3:]))
        self.assertFalse(any("signal" in m for m in said["materials"]))

    def test_a_signal_that_cannot_be_read_never_stops_the_plan(self):
        desk, bases = self.signals()
        old = self.table(bases, [f"{ago(back)},3" for back in range(40, 700)])
        add = {"do": "add", "name": "Letters", "base": old, "table": "Counted", "day": "Day", "number": "Count"}
        for wrong, words in (({"day": "Count"}, "no date column Count"), ({"number": "Day"}, "no number column Day"), ({"table": "Other"}, "Other"), ({"base": "../company"}, "isn't there"),
                             ({"adds": False, "number": None}, "needs a column"), ({"material": 999}, "no such material"), ({"material": "1"}, "no such material"), ({"name": "\n"}, "needs a name"), ({"day": None}, "Choose a table")):
            with self.assertRaisesRegex(ValueError, words):
                desk.listen({**add, **wrong})
        desk.listen(add)
        self.assertEqual(desk.view()["signals"][-1]["trouble"], f"It has no entry since {ago(40)}.")
        bases.do({"do": "delete", "id": old})
        said = desk.view()
        self.assertIn("isn't there any more", said["signals"][-1]["trouble"])
        self.assertEqual(len(said["materials"]), 16)

    def test_a_signal_can_live_on_a_server(self):
        desk, bases = self.signals()
        ident = desk.listen({"do": "example"})["id"]
        here = desk.view()
        self.desk = types.SimpleNamespace(bases=bases)
        double = on_a_server(self, bases.view()["bases"][0]["id"])
        self.assertEqual(desk.view(), here)
        desk.key = None
        self.assertEqual(desk.view()["materials"], here["materials"])
        double.close()
        desk.key = None
        self.assertTrue(next(s for s in desk.view()["signals"] if s["id"] == ident)["trouble"])

    def test_an_example_from_before_gets_its_suppliers(self):
        with closing(business.connect(self.path)) as db:
            for table in ("planning", "uses", "receipts", "purchase_lines", "purchases", "offers", "recipes", "materials", "suppliers"):
                db.execute(f"DELETE FROM {table}")
        desk = Supply(self.path)
        self.assertEqual(desk.view()["materials"], [])
        desk.example()
        self.assertEqual(len(desk.view()["materials"]), 16)

    def test_spoken_questions_need_no_model(self):
        state = {name: self.do(name) for name in ("materials", "products", "machines", "customers")}
        for said, find in (("What do we need to order?", "order"), ("what's on the way", "coming"), ("Which supplier is late?", "suppliers"), ("When does the titanium bar arrive?", "Titanium bar, 40 mm"), ("where are the image sensors", "Image sensor"), ("open supply chain", None)):
            with self.subTest(said):
                got = voice.understand(said, state)
                self.assertEqual((got["kind"], got["app"], got["find"]), ("open", "supply", find))


if __name__ == "__main__":
    unittest.main()
