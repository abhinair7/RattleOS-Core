"""Figures worked out by hand, and the traps: stops across midnight, overlaps, a running stop, and time that nobody recorded."""

from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
import tempfile
import unittest

from apps import business
from launcher.reports import Reports
from launcher.traces import FIELDS, TABLE

NOW = datetime(2026, 3, 10, 12, 0)


class ReportsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file, self.traces = Path(folder.name) / "company.sqlite", Path(folder.name) / "traces.sqlite"
        business.start(self.file, "Test", sample=False)
        self.reports = Reports(self.file, self.traces)

    def put(self, table, *rows):
        with closing(sqlite3.connect(self.file)) as db, db:
            for row in rows:
                names = [c[1] for c in db.execute(f"PRAGMA table_info({table})")][:len(row)]
                db.execute(f"INSERT INTO {table}({','.join(names)}) VALUES({','.join('?' * len(row))})", row)

    def view(self, report, days=7):
        said = self.reports.view({"report": report, "days": days}, NOW)
        return said, {f["id"]: f for f in said["figures"]}

    def test_an_empty_company_has_no_made_up_numbers(self):
        said, figures = self.view("factory")
        self.assertEqual((figures["lost"]["before"], figures["scrap"]["value"], said["reaches"]), (None, None, None))
        self.assertEqual({d["minutes"] for d in said["days_lost"]}, {None})
        self.assertIsNone(self.view("money")[1]["waited"]["value"])
        said, figures = self.view("ai")
        self.assertEqual((figures["half"]["value"], figures["cost"]["value"], said["models"]), (None, None, []))
        for body in ({"report": "x"}, {"report": "money", "days": 8}, {"report": "money", "days": True}):
            with self.assertRaises(ValueError):
                self.reports.view(body)

    def test_stops_are_cut_at_midnight_and_overlaps_count_once(self):
        self.put("machines", (1, "Mill", "mill", "", "2026-01-01T00:00"), (2, "Lathe", "lathe", "x", "2026-01-01T00:00"))
        self.put("stops",
                 (1, 1, "Old", "2026-02-20T00:00", "2026-02-20T01:00"),  # Before both periods, so the earlier one is covered.
                 (2, 1, "Tool", "2026-02-28T10:00", "2026-02-28T10:30"),  # The period before: 30 minutes.
                 (3, 1, "Tool", "2026-03-03T23:00", "2026-03-04T02:00"),  # Two of these three hours are in the period.
                 (4, 1, "Heat", "2026-03-05T22:30", "2026-03-06T00:30"),
                 (5, 1, " heat ", "2026-03-06T00:00", "2026-03-06T01:00"),  # Overlaps for 30 minutes: 150 together.
                 (6, 2, "Heat", "2026-03-10T11:00", None))  # Still stopped: 60 minutes until now.
        said, figures = self.view("factory")
        self.assertEqual((figures["lost"]["value"], figures["lost"]["before"]), (120 + 150 + 60, 30))
        self.assertEqual((figures["stops"]["value"], figures["stops"]["before"]), (4, 1))
        self.assertEqual([(r["reason"], r["minutes"], r["stops"], r["machines"]) for r in said["reasons"]], [("Heat", 210, 3, ["Lathe", "Mill"]), ("Tool", 120, 1, ["Mill"])])
        self.assertEqual({d["day"][-2:]: d["minutes"] for d in said["days_lost"]}, {"04": 120, "05": 90, "06": 60, "07": 0, "08": 0, "09": 0, "10": 60})
        self.assertTrue(next(t for t in said["timeline"] if t["machine"] == "Lathe")["open"])
        self.assertIsNone(self.view("factory", 30)[1]["lost"]["before"])  # The records don't reach back 60 days.

    def test_late_jobs_and_scrap(self):
        self.put("machines", (1, "Mill", "mill", "", "2026-01-01T00:00"))
        self.put("products", (1, "A", "Ring", 100, 0, 0))
        self.put("jobs", (1, 1, 1, 10, 6, 2, "2026-03-09", None), (2, 1, 1, 10, 0, 0, "2026-03-10", None), (3, 1, 1, 10, 10, 2, "2026-03-01", "2026-03-02"))
        said, figures = self.view("factory")
        self.assertEqual((figures["late"]["value"], figures["scrap"]["value"]), (1, 4 / 20))
        self.assertEqual((said["late"][0]["machine"], said["late"][0]["product"]), ("Mill", "Ring"))

    def test_money(self):
        self.put("customers", (1, "Ada", "", "", ""), (2, "Bo", "", "", ""))
        self.put("products", (1, "A", "Ring", 100, 0, 0))
        self.put("orders", *[(n, 1 + n % 2, "2026-03-06", "cancelled" if n == 5 else "shipped") for n in range(1, 6)])
        self.put("lines", (1, 1, 1, 3, 100), (2, 5, 1, 50, 100))
        self.put("invoices",
                 (1, 1, "2026-02-20", "2026-03-20", 0, 1000, "2026-03-04"),  # Paid in the period after 12 days.
                 (2, 2, "2026-02-25", "2026-03-10", 0, 200, None),  # Due today, so not late.
                 (3, 3, "2026-03-05", "2026-03-09", 0, 30, None),  # One day late.
                 (4, 4, "2025-10-01", "2025-11-01", 0, 4, None))  # 129 days late.
        said, f = self.view("money")
        self.assertEqual([f[k]["value"] for k in ("invoiced", "received", "overdue", "waited")], [30, 1000, 34, 12])
        self.assertEqual((f["invoiced"]["before"], f["received"]["before"], f["waited"]["before"], said["unpaid"]), (200, 0, None, 234))
        self.assertEqual([(a["amount"], a["count"]) for a in said["aging"]], [(200, 1), (30, 1), (0, 0), (0, 0), (4, 1)])
        self.assertEqual(sum(b["invoiced"] for b in said["buckets"]), 30)
        self.assertEqual([(b["from"][-2:], b["to"][-2:], b["partial"]) for b in said["buckets"]], [("04", "08", True), ("09", "10", True)])
        self.assertEqual(said["products"], [{"product": "Ring", "quantity": 3, "revenue": 300}])  # The cancelled order doesn't count.
        self.assertEqual([b["partial"] for b in self.view("money", 365)[0]["buckets"]][1:-1], [False] * 11)

    def test_a_percentile_needs_enough_answers_and_an_unknown_cost_is_not_nothing(self):
        def fill(count, **more):
            with closing(sqlite3.connect(self.traces)) as db, db:
                db.execute(TABLE)
                for n in range(count):
                    row = {**dict.fromkeys(FIELDS), "id": f"{more}{n}", "at": int(datetime(2026, 3, 9, 10).timestamp() * 1000), "app": "a", "model": "M", "place": "here", "question": "", "answer": "", "state": "done", "total": (n + 1) * 10, "spans": "[]", "documents": "[]", **more}
                    db.execute(f"INSERT INTO traces({','.join(FIELDS)}) VALUES({','.join('?' * len(FIELDS))})", [row[k] for k in FIELDS])
        fill(19)
        f = self.view("ai")[1]
        self.assertEqual((f["half"]["value"], f["half"]["most"], f["cost"]["value"], f["cost"]["uncosted"], f["right"]["value"]), (100, None, None, 19, None))
        fill(1, total=200, cost=.5, good=1)
        said, f = self.view("ai")
        self.assertEqual((f["half"]["most"], f["cost"]["value"], f["right"]["value"], f["right"]["rated"]), (190, .5, 1, 1))
        self.assertEqual([d["answers"] for d in said["answers"]], [None] * 5 + [20, 0])


if __name__ == "__main__":
    unittest.main()
