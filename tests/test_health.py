"""Health: what is wrong with records that are intact, and what counts as broken."""

from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from apps import business
from launcher import health

NOW = datetime(2026, 12, 22, 10, 0)


class HealthTest(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.file = Path(held.name) / "company.sqlite"
        business.start(self.file, "Test")

    def write(self, *steps):
        with closing(sqlite3.connect(self.file)) as db, db:
            for step in steps:
                db.execute(step)

    def names(self):
        return {f["name"]: f["count"] for f in health.findings(self.file, NOW)}

    def test_clean_records_have_no_findings(self):
        self.assertEqual(self.names(), {})

    def test_each_finding(self):
        self.write("INSERT INTO customers VALUES(1,'Orbit Inc.','','a@b.co',''),(2,'ORBIT','','',''),(3,'Other','','o@b.co','')",
                   "INSERT INTO products(id,sku,name,price,stock,reorder) VALUES(1,'P1','Free part',0,1,0),(2,'P2','Part',100,1,0)",
                   "INSERT INTO orders(id,customer,day,status) VALUES(1,1,'2026-10-01','open'),(2,1,'2026-10-01','shipped'),(3,1,'2026-12-20','open'),(4,3,'2026-09-01','shipped')",
                   "INSERT INTO invoices VALUES(1,4,'2026-09-01','2026-10-01',0,100,NULL)",
                   "INSERT INTO machines(id,name,kind,stopped,since) VALUES(1,'Mill','mill','Too hot','2026-12-20T09:00')",
                   "INSERT INTO stops VALUES(1,1,'Too hot','2026-12-20T09:00',NULL)",
                   "INSERT INTO jobs VALUES(1,2,1,5,0,0,'2026-12-20',NULL,NULL)")
        self.assertEqual(self.names(), {
            "Shipped without an invoice": 1, "Orders open for over 30 days": 1, "Invoices over 30 days late": 1, "Stops that began over a day ago": 1, "Late jobs": 1,
            "Jobs that wait for a stopped machine": 1, "Products that cost nothing": 1, "Customers without an email address": 1, "Customers that look the same": 1})

    def test_a_check_that_fails_makes_the_whole_broken(self):
        class Works:
            trouble = None
            def view(self):
                return {"place": None, "trouble": None, "connections": [], "rows": []}

        class Breaks:
            def view(self):
                raise RuntimeError("The file is gone")

        base = [{"name": "Company records", "state": "ok", "detail": ""}]
        with mock.patch.object(health.proofs, "health", lambda *_: [dict(c) for c in base]), mock.patch.object(health.urllib.request, "urlopen", side_effect=OSError):
            self.assertEqual(health.Health(None, self.file, Works(), Works(), Works()).view()["state"], "warn")
            seen = health.Health(None, self.file, Works(), Works(), Breaks()).view()
        self.assertEqual(seen["state"], "bad")
        self.assertIn("The file is gone", [c["detail"] for c in seen["checks"]])


if __name__ == "__main__":
    unittest.main()
