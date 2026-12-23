"""Recalls: from a bad delivery to the orders that have something of it, on records made the way people make them."""
from contextlib import closing
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from apps import business, recall
from launcher import gateway
from launcher.connections import Session
from launcher.desk import Desk
from launcher.policy import Policy
from launcher.voice import understand
from unittest.mock import patch

LATER = "UPDATE {} SET day=? WHERE day=?"


class Recall(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.file = self.home / "company.sqlite"

    def do(self, operation, **arguments):
        return business.run(self.file, operation, arguments)

    def back(self, days):
        """Everything of today happened this many days ago, so that the next thing has a day of its own."""
        then, today = (date.today() - timedelta(days=days)).isoformat(), date.today().isoformat()
        with closing(sqlite3.connect(self.file)) as db, db:
            for table, column in (("receipts", "day"), ("uses", "day"), ("made", "day"), ("moves", "day"), ("orders", "shipped"), ("orders", "day")):
                db.execute(f"UPDATE {table} SET {column}=? WHERE {column}=?", (then, today))

    def company(self):
        business.start(self.file, "Works")
        self.back(90)
        for name in ("Near", "Middle", "Far"):
            self.do("add_customer", name=name)
        self.do("add_product", name="Pump", price="10", stock=0)
        self.do("add_material", name="Screw", unit="pieces", stock=0)
        self.do("add_machine", name="Mill")
        self.do("set_recipe", product="Pump", material="Screw", quantity=4)
        for firm in ("Good", "Bad"):
            self.do("add_supplier", name=firm)
            self.do("set_offer", supplier=firm, material="Screw", price="1", days=1)
            self.do("create_purchase", supplier=firm, lines=[{"material": "Screw", "quantity": 8}])
        self.do("create_work_order", product="Pump", quantity=9, machine="Mill", due=date.today().isoformat())
        self.back(80)

    def make(self, customer, count):
        self.do("report_output", work_order=1, good=count)
        self.do("create_order", customer=customer, lines=[{"product": "Pump", "quantity": count}])
        orders = self.do("orders")
        self.do("ship_order", order=max(o["id"] for o in orders))

    def test_sure_maybe_and_not_at_all(self):
        self.company()
        self.do("receive", purchase=1, material="Screw", good=8, batch="G-1")
        self.back(70)
        self.make("Near", 1)
        self.back(60)
        self.do("receive", purchase=2, material="Screw", good=8, batch="B-1")
        self.back(50)
        self.make("Middle", 1)  # 4 of 4 good and 8 bad ones.
        self.back(40)
        self.make("Far", 2)  # The last 8, and at most 4 of them can be good.
        out = self.do("trace_delivery", batch="b-1")
        self.assertEqual([(o["customer"], o["sure"], o["least"], o["most"]) for o in out["orders"]], [("Far", True, 1, 2), ("Middle", False, 0, 1)])
        self.assertEqual((out["clear"], out["hidden"], out["supplier"], out["left"]), (1, 0, "Bad", {"least": 0, "most": 0, "now": 0}))
        first = self.do("trace_delivery", purchase=1)
        self.assertEqual([(o["customer"], o["sure"]) for o in first["orders"]], [("Near", True), ("Far", False), ("Middle", False)])
        for wrong in ({}, {"batch": "none"}, {"purchase": 99}, {"batch": "B-1", "material": "Nothing"}):
            with self.assertRaises(business.Refused):
                self.do("trace_delivery", **wrong)

    def test_a_count_by_hand_and_a_file_make_it_less_sure(self):
        self.company()
        self.do("receive", purchase=2, material="Screw", good=8, batch="B-1")
        self.back(70)
        self.make("Near", 1)
        self.back(60)
        self.assertTrue(self.do("trace_delivery", batch="B-1")["orders"][0]["sure"])
        self.do("count_material", material="Screw", stock=20)  # Sixteen that nobody had written down.
        self.back(50)
        self.make("Far", 1)
        out = self.do("trace_delivery", batch="B-1")
        self.assertEqual([(o["customer"], o["sure"]) for o in out["orders"]], [("Near", True), ("Far", False)])
        business.load(self.file, "uses", "material,day,quantity\nScrew,2026-01-05,3\n")
        out = self.do("trace_delivery", batch="B-1")
        self.assertEqual(out["since"], date.today().isoformat())
        self.assertFalse(any(o["sure"] for o in out["orders"]))
        self.assertEqual(len(out["orders"]), 2)

    def test_taking_back_leaves_no_trace_in_the_sums(self):
        self.company()
        before = self.do("materials")[0]["stock"]
        done = self.do("receive", purchase=2, material="Screw", good=8, batch="B-1")
        self.do("take_back", change=done["change"])
        self.assertEqual(self.do("materials")[0]["stock"], before)
        self.do("receive", purchase=1, material="Screw", good=8, batch="G-1")
        with closing(business.connect(self.file)) as db:
            given = recall.asked(db, recall.suspects(db, batch="G-1"))
        self.assertEqual(given["material"]["counted"], [])

    def test_a_supplier_file_brings_batches(self):
        self.company()
        day = (date.today() - timedelta(days=30)).isoformat()
        business.load(self.file, "purchases", f"supplier,material,quantity,ordered,due,received,lot\nBad,Screw,5,{day},{day},{day},L-7\n")
        self.assertEqual(self.do("trace_delivery", batch="L-7")["deliveries"][0]["good"], 5)

    def test_the_made_up_company_can_be_traced(self):
        business.start(self.file, "Sample", sample=True)
        with closing(business.connect(self.file)) as db:
            some = [r["id"] for name in ("Titanium bar, 40 mm", "Titanium screw, M4") for r in recall.deliveries(db, name)[:4]]
            seen = [recall.trace(db, delivery=i) for i in some]
        self.assertTrue(any(t["orders"] for t in seen))
        self.assertTrue(seen[0]["orders"] and seen[0]["clear"])  # The newest one can't be in what left before it came.

    def test_words_for_it(self):
        for said, batch in (("Which customers got batch CT-2611-21?", "ct-2611-21"), ("who has lot B 1", "b 1"), ("Trace batch L-7", "l-7"), ("which orders have parts from batch 77", "77")):
            self.assertEqual(understand(said, {"materials": [], "company": {}})["find"], f"batch {batch}", said)
        self.company()
        self.do("receive", purchase=1, material="Screw", good=4, batch="GX-1")
        for typed in ("gx-1", "GX1", "gx 1"):  # As a person may say it.
            self.assertEqual(self.do("trace_delivery", batch=typed)["deliveries"][0]["batch"], "GX-1")
        self.do("receive", purchase=1, material="Screw", good=4, batch="GX1")
        self.assertEqual(len(self.do("trace_delivery", batch="GX1")["deliveries"]), 1)
        with self.assertRaises(business.Refused):  # Two batches could be meant.
            self.do("trace_delivery", batch="g x 1")

    def test_a_model_elsewhere_hears_of_no_order_that_stays_here(self):
        self.company()
        self.do("receive", purchase=2, material="Screw", good=8, batch="B-1")
        self.back(70)
        self.make("Near", 1)
        self.make("Far", 1)
        self.do("keep_here", customer="Far", stays=True)
        out = business.run_veiled(self.file, "trace_delivery", {"batch": "B-1"})
        self.assertEqual(([o["customer"] for o in out["orders"]], out["hidden"]), (["Near"], 1))
        self.assertNotIn("Far", json.dumps(out))
        self.do("keep_here", supplier="Bad", stays=True)
        with self.assertRaises(business.Refused):  # That delivery then doesn't exist for it.
            business.run_veiled(self.file, "trace_delivery", {"batch": "B-1"})

    def test_an_assistant_can_ask_through_the_gate(self):
        with patch.object(gateway, "PROFILES", self.home / "profiles"):
            desk = Desk(self.home, Policy(True), list, None)
            self.addCleanup(desk.close)
            desk.start({"name": "Sample", "sample": True})
            desk.allow(["trace_delivery"])
            with closing(business.connect(desk.file)) as db:
                batch = recall.deliveries(db, "Titanium screw, M4")[0]["batch"]
            with Session(desk.gate(desk.profile / "routes.json", ["--run", "one"])) as session:
                session.tools()
                said = session.ask("tools/call", {"name": "trace_delivery", "arguments": {"batch": batch}})
            self.assertIn("Titanium screw", said["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
