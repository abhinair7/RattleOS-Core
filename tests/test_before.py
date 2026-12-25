"""What a change touches, in words and exactly, and the way back from it."""

from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

from apps import before, business, store


class BeforeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "company.sqlite"
        business.start(self.file, "Halden", sample=True)

    def rows(self):
        """Everything in the records, apart from the log and the ways back."""
        with closing(business.connect(self.file)) as db:
            return {t: sorted(map(tuple, db.execute(f'SELECT * FROM "{t}"')), key=str) for t in before.tables(db)}

    def do(self, operation, who="person", **arguments):
        return business.run(self.file, operation, arguments, who=who)

    def read(self, name, **arguments):
        return business.run(self.file, name, arguments)

    def ready(self):
        """An order whose products are all in stock."""
        stock = {p["name"]: p["stock"] for p in self.read("products")}
        return next(o for o in self.read("orders") if o["status"] == "open" and all(stock[x["product"]] >= x["quantity"] for x in o["lines"]))

    def given(self):
        """One good example of every change there is."""
        ship = self.ready()
        waits = next(o for o in self.read("orders") if o["status"] == "open" and not o["invoice"])
        bare = next(o for o in self.read("orders") if o["status"] != "cancelled" and not o["invoice"])
        stopped, going = (next(m for m in self.read("machines") if bool(m["stopped"]) is s) for s in (True, False))
        job = next(j for j in self.read("work_orders") if not j["finished"] and j["good"] < j["quantity"])
        coming = next(p for p in self.read("purchases") if p["status"] == "open")
        line = next(x for x in coming["lines"] if x["good"] < x["quantity"])
        bill = next(i for i in self.read("invoices") if i["status"] != "paid")
        offer = next(s for s in self.read("suppliers"))
        material = self.read("materials")[0]
        with closing(business.connect(self.file)) as db:
            price = db.execute("SELECT * FROM offers LIMIT 1").fetchone()
        return {
            "add_customer": {"name": "New Customer", "email": "a@example.com"}, "add_product": {"name": "New Product", "price": 5}, "set_stock": {"product": 1, "stock": 77},
            "set_reorder": {"product": 1, "reorder_at": 99}, "update_customer": {"customer": 1, "phone": "555 0000"}, "create_order": {"customer": 1, "lines": [{"product": 1, "quantity": 2}, {"product": 2, "quantity": 1}], "due": "2027-02-01", "reference": "PO 7"},
            "ship_order": {"order": ship["id"]}, "cancel_order": {"order": waits["id"]}, "create_invoice": {"order": bare["id"]}, "mark_paid": {"invoice": bill["id"]}, "add_machine": {"name": "Mill 77"},
            "stop_machine": {"machine": going["id"], "reason": "Belt torn"}, "restart_machine": {"machine": stopped["id"]}, "create_work_order": {"product": 1, "quantity": 5, "machine": going["id"], "due": "2030-01-02"},
            "report_output": {"work_order": job["id"], "good": 1, "scrap": 0}, "add_supplier": {"name": "New Supplier"}, "add_material": {"name": "New Material"}, "count_material": {"material": material["id"], "stock": material["stock"] + 3},
            "set_level": {"material": material["id"], "reorder_at": 12345}, "set_offer": {"supplier": offer["id"], "material": material["id"], "price": 3.21, "days": 9}, "set_recipe": {"product": 1, "material": material["id"], "quantity": 41},
            "create_purchase": {"supplier": price["supplier"], "lines": [{"material": price["material"], "quantity": price["least"] * price["pack"]}]}, "receive": {"purchase": coming["id"], "material": line["material"], "good": 1, "bad": 1},
            "cancel_purchase": {"purchase": coming["id"]}, "remember": {"text": "The audit is on January 8"}, "correct_fact": {"fact": 1, "text": "Vanguard Radar takes deliveries at gate 3"}, "share_fact": {"fact": 2, "stays": False}, "forget": {"fact": 3}, "set_planning": {"service": 90}, "write_decision": {"title": "T", "why": "W", "weeks": 4, "figure": "on_time", "low": 80}, "check_decision": {"decision": 2, "verdict": "keep"}, "keep_here": {"customer": 1, "stays": True},
            "set_step": {"product": 1, "name": "Paint it", "machine": going["id"], "each": 2.5, "setup": 10}, "remove_step": {"product": 1, "step": "2"}, "start_step": {"work_order": 5}, "finish_step": {"machine": 1, "good": 1, "scrap": 1, "fault": "Too thin"},
            "note_fault": {"product": 1, "kind": "Lens scratched", "pieces": 2}, "set_hours": {"name": "Night", "days": "Mon to Thu", "began": "22:00", "ended": "06:00"}, "remove_hours": {"name": "Late"}, "set_closed": {"name": "Summer", "first": "2030-08-01", "last": "2030-08-14"},
            "remove_closed": {"name": self.read("closed")[0]["name"]}, "set_rate": {"machine": 1, "rate": 99}, "add_measure": {"product": 1, "step": "1", "name": "Width", "low": 1, "high": 2}, "note_measure": {"measure": "Ring diameter", "found": [300.01, 300.02]}, "renew_measure": {"measure": "Ring diameter"},
        }

    def test_every_change_shows_all_it_does_and_goes_back(self):
        changes = {n for n, op in {**business.OPERATIONS, **business.PERSONAL}.items() if op[1]} - {"take_back"}
        given = self.given()
        self.assertEqual(set(given), changes)
        for name, arguments in given.items():
            with self.subTest(name):
                was = self.rows()
                shown = business.propose_all(self.file, [(name, arguments)])[0][4]
                self.assertEqual(self.rows(), was)  # Showing it changes nothing.
                said = self.do(name, **arguments)
                self.assertEqual(said["touched"], shown)  # What was shown is what happened.
                self.assertTrue(shown)
                self.assertTrue(all(t["before"] != t["after"] for t in shown), shown)
                self.assertNotEqual(self.rows(), was)
                self.assertEqual("change" in said, name not in business.STAYS_DONE)
                if name in business.STAYS_DONE:
                    with self.assertRaisesRegex(business.Refused, "any more"), closing(business.connect(self.file)) as db:
                        self.do("take_back", change=db.execute("SELECT max(id) FROM changes").fetchone()[0])
                    continue
                now = self.rows()
                back = self.do("take_back", change=said["change"])
                self.assertEqual(self.rows(), was)
                with self.assertRaisesRegex(business.Refused, "any more"):
                    self.do("take_back", change=said["change"])
                again = self.do("take_back", change=back["change"])  # And what was taken back can be done again.
                self.assertEqual(self.rows(), now)
                self.do("take_back", change=again["change"])
                self.assertEqual(self.rows(), was)
        self.assertGreater(store.verify(self.file)["changes"], 60)  # Each step is in the log, whose chain is whole.

    def test_what_a_person_reads(self):
        order = self.ready()
        said = self.do("ship_order", order=order["id"])["touched"]
        self.assertIn({"what": "order", "id": order["id"], "name": f"Order {order['id']}", "field": "State", "before": "To ship", "after": "Shipped"}, said)
        self.assertEqual({t["name"] for t in said if t["field"] == "In stock"}, {line["product"] for line in order["lines"]})
        self.do("stop_machine", machine=next(m["name"] for m in self.read("machines") if not m["stopped"]), reason="Belt torn")
        with closing(business.connect(self.file)) as db:
            before.watch(db)
            db.execute("UPDATE products SET stock=5 WHERE id=1")
            db.execute("UPDATE products SET stock=6 WHERE id=1")
            db.execute("UPDATE products SET stock=6 WHERE id=1")
            self.assertEqual(len(before.touched(db)), 1)
            db.execute("UPDATE products SET stock=stock WHERE id=1")
            db.execute("INSERT INTO machines(id,name,kind,since) VALUES(99,'x','','')")
            db.execute("DELETE FROM machines WHERE id=99")
            self.assertEqual(before.touched(db), [])  # Nothing is left of it.

    def test_a_table_is_shown_or_left_out_on_purpose(self):
        with closing(business.connect(self.file)) as db:
            for table, columns in before.tables(db).items():
                if table not in before.QUIET:
                    row = db.execute(f'SELECT * FROM "{table}" LIMIT 1').fetchone()
                    self.assertTrue(row or table in ("kept", "planning"), table)
                    if row:
                        self.assertTrue(before.told(db, [[table, None, dict(zip(row.keys(), row))]], str), table)

    def test_not_past_what_came_later(self):
        first = self.do("set_stock", product=1, stock=5)
        second = self.do("set_stock", product=1, stock=6)
        with self.assertRaisesRegex(business.Refused, "changed since"):
            self.do("take_back", change=first["change"])
        self.do("take_back", change=second["change"])
        self.do("take_back", change=first["change"])
        made = self.do("create_order", customer=1, lines=[{"product": 1, "quantity": 1}])
        self.do("create_invoice", order=made["id"])
        was = self.rows()
        with self.assertRaisesRegex(business.Refused, "hangs on it"):
            self.do("take_back", change=made["change"])
        self.assertEqual(self.rows(), was)

    def test_only_a_person_and_the_whole_of_it(self):
        said = self.do("set_stock", product=1, stock=5)
        with self.assertRaises(business.Refused):
            self.do("take_back", who="assistant", change=said["change"])
        self.assertNotIn("touched", self.do("set_stock", who="assistant", product=1, stock=6))
        for bad in (0, "x", 10**9, None):
            with self.assertRaises(business.Refused):
                self.do("take_back", change=bad)
        with closing(business.connect(self.file)) as db:
            business.veil(db)
            self.assertEqual(db.execute("SELECT count(*) FROM ways_back").fetchone()[0], 0)
            before.keep(db, 10_000, [["products", {"id": 1}, None]])
            self.assertEqual([r[0] for r in db.execute("SELECT change FROM main.ways_back")], [10_000])  # The old ones go.
        self.assertNotIn("ways_back", json.dumps(self.read("summary")))


if __name__ == "__main__":
    unittest.main()
