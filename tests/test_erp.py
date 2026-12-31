"""One key for the ERP: it is read and shown, comes in after a yes, stays up to date, and nothing is ever written there."""
from contextlib import closing
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import types
import unittest
from unittest import mock
from urllib.parse import parse_qs, unquote, urlsplit

from apps import business
from launcher import erp

DUE, TODAY = str(date.today() + timedelta(days=9)), str(date.today())


def odoo():
    line = {"display_type": False, "price_unit": 12.5}
    return {"sale.order": [{"id": 1, "name": "S001", "date_order": f"{TODAY} 08:00:00", "commitment_date": f"{DUE} 00:00:00", "delivery_status": "pending"}, {"id": 2, "name": "S002", "date_order": f"{TODAY} 09:00:00", "commitment_date": False, "delivery_status": "full"}],
            "product.product": [{"id": 5, "default_code": "P-10", "name": "Pump head", "list_price": 12.5, "qty_available": 40.0}, {"id": 6, "default_code": False, "name": "Seal", "list_price": 2.0, "qty_available": 0.0}],
            "sale.order.line": [{**line, "order_id": [1, "S001"], "order_partner_id": [7, "Keller Pumps"], "product_id": [5, "[P-10] Pump head"], "product_uom_qty": 8.0, "state": "sale"},
                                {**line, "order_id": [2, "S002"], "order_partner_id": [7, "Keller Pumps"], "product_id": [6, "Seal"], "product_uom_qty": 3.0, "state": "sale"}],
            "stock.move": [], "purchase.order.line": [{"id": 3, "partner_id": [9, "Nordic Steel"], "product_id": [6, "Seal"], "product_qty": 100.0, "price_unit": 0.4, "date_order": f"{TODAY} 07:00:00", "date_planned": f"{DUE} 00:00:00"}],
            "res.partner": [{"id": 7, "name": "Keller Pumps", "email": "hello@keller.example", "phone": False}]}


def erpnext():
    return {"Bin": [{"item_code": "P-10", "actual_qty": 30.0}, {"item_code": "P-10", "actual_qty": 10.0}], "Customer": [{"customer_name": "Keller Pumps", "email_id": None, "mobile_no": None}], "Supplier": [{"supplier_name": "Nordic Steel"}],
            "Item": [{"item_code": "P-10", "item_name": "Pump head", "standard_rate": 12.5}],
            "Sales Order": [{"name": "SO-1", "customer_name": "Keller Pumps", "transaction_date": TODAY, "status": "To Deliver and Bill", "item_code": "P-10", "item_name": "Pump head", "qty": 8.0, "rate": 12.5, "delivery_date": DUE}],
            "Purchase Receipt": [{"posting_date": TODAY, "purchase_order_item": "L3", "qty": 60.0}], "Purchase Order": [{"line": "L3", "rate": 0.4, "supplier_name": "Nordic Steel", "transaction_date": TODAY, "item_name": "Seal", "qty": 100.0, "schedule_date": DUE}]}


class There(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, model, start, size, wrap=lambda r: r):
        s = self.server
        s.seen.append((self.command, self.path.split("?")[0]))
        right = self.headers["Authorization"] == s.key
        data = json.dumps(wrap(s.holds.get(model, [])[start:start + size]) if right else {}).encode()
        self.send_response(200 if right else 401)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.answer(self.path.split("/")[3], body["offset"], body["limit"])

    def do_GET(self):
        parts = urlsplit(self.path)
        asked = parse_qs(parts.query)
        self.answer(unquote(parts.path.split("/")[-1]), int(asked["limit_start"][0]), int(asked["limit_page_length"][0]), lambda r: {"data": r})


class OneKey(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name).resolve()
        business.start(home / "company.sqlite", "Orion")
        self.keys = {}
        for name, work in {"put": self.keys.__setitem__, "get": self.keys.__getitem__, "drop": lambda r: self.keys.pop(r, None)}.items():
            patch = mock.patch.object(erp.vault, name, work)
            patch.start()
            self.addCleanup(patch.stop)
        self.there = ThreadingHTTPServer(("127.0.0.1", 0), There)
        self.there.seen, self.there.key, self.there.holds = [], "bearer k1", odoo()
        threading.Thread(target=self.there.serve_forever, daemon=True).start()
        self.addCleanup(self.there.server_close)
        self.addCleanup(self.there.shutdown)
        self.address = f"http://127.0.0.1:{self.there.server_address[1]}"
        self.desk = types.SimpleNamespace(file=home / "company.sqlite", home=home, links=types.SimpleNamespace(tag="t"))
        self.erp = erp.Erp(self.desk)

    def count(self, sql):
        with closing(business.connect(self.desk.file)) as db:
            return db.execute(sql).fetchone()[0]

    def test_odoo_from_the_key_to_the_records(self):
        said = self.erp.do({"do": "connect", "kind": "odoo", "address": self.address + "/odoo/sales?x=1", "key": "k1"})
        self.assertEqual(said["found"], {"customers": 1, "suppliers": 1, "products": 2, "order lines": 2, "purchase lines": 1})
        self.assertEqual((self.count("SELECT count(*) FROM orders"), self.erp.fresh()), (0, None))  # Not before the yes.
        self.assertNotIn("k1", self.erp.file.read_text() + json.dumps(said))
        said = self.erp.do({"do": "add"})
        self.assertEqual(said["out"], [])
        self.assertEqual((self.count("SELECT count(*) FROM orders"), self.count("SELECT count(*) FROM orders WHERE status='shipped'"), self.count("SELECT count(*) FROM products"), self.count("SELECT count(*) FROM purchase_lines")), (2, 1, 2, 1))
        self.assertEqual(self.count("SELECT stock FROM products WHERE sku='P-10'"), 40)

    def test_it_stays_up_to_date_and_never_writes(self):
        self.erp.do({"do": "connect", "kind": "odoo", "address": self.address, "key": "k1"})
        self.erp.do({"do": "add"})
        self.assertEqual(self.erp.fresh()["done"], "")  # Nothing is there twice.
        self.there.holds["sale.order.line"][0]["product_uom_qty"] = 11.0
        self.there.holds["stock.move"] = [{"id": 1, "purchase_line_id": [3, "P1"], "quantity": 60.0, "date": f"{TODAY} 10:00:00"}, {"id": 2, "purchase_line_id": [3, "P1"], "quantity": 40.0, "date": f"{TODAY} 11:00:00"}]
        self.assertEqual(self.erp.fresh()["out"], [])
        self.assertEqual((self.count("SELECT count(*) FROM orders"), self.count("SELECT max(quantity) FROM lines"), self.count("SELECT sum(good) FROM receipts"), self.count("SELECT count(*) FROM purchases")), (2, 11, 100, 1))
        self.assertEqual({p for _, p in self.there.seen if not p.endswith("/search_read")}, set())

    def test_erpnext(self):
        self.there.key, self.there.holds = "token a:b", erpnext()
        self.assertRaisesRegex(ValueError, "colon", self.erp.do, {"do": "connect", "kind": "erpnext", "address": self.address, "key": "ab"})
        self.erp.do({"do": "connect", "kind": "erpnext", "address": self.address, "key": "a:b"})
        self.assertEqual(self.erp.do({"do": "add"})["out"], [])
        self.assertEqual((self.count("SELECT stock FROM products WHERE sku='P-10'"), self.count("SELECT count(*) FROM orders WHERE status='open'") + self.count("SELECT sum(good) FROM receipts") - 60, {m for m, _ in self.there.seen}), (40, 1, {"GET"}))

    def test_a_wrong_key_is_not_kept(self):
        self.assertRaisesRegex(ValueError, "didn’t take this key", self.erp.do, {"do": "connect", "kind": "odoo", "address": self.address, "key": "bad"})
        self.assertRaisesRegex(ValueError, "https", self.erp.do, {"do": "connect", "kind": "odoo", "address": "http://company.example", "key": "k1"})
        self.assertEqual((self.keys, self.erp.load()), ({}, None))
        self.erp.do({"do": "connect", "kind": "odoo", "address": self.address, "key": "k1"})
        self.erp.do({"do": "forget"})
        self.assertEqual((self.keys, self.erp.load()), ({}, None))

    def test_more_than_one_page(self):
        with mock.patch.object(erp, "PAGE", 1):
            self.assertEqual(self.erp.do({"do": "connect", "kind": "odoo", "address": self.address, "key": "k1"})["found"]["products"], 2)


if __name__ == "__main__":
    unittest.main()
