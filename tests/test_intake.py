from contextlib import closing
from io import BytesIO
from pathlib import Path
import tempfile
import time
import unittest

from apps import business, intake
from launcher.documents import Documents
from launcher.policy import Policy


class Intake(unittest.TestCase):
    def test_uncertainty_and_source_offsets(self):
        text = "Invoice 2028-02-29 2027-02-29 03/04/2025 EUR 12.00 $12.45 12,50 EUR SKU: T-901."
        fields = intake.extract(text)
        self.assertEqual([r["raw"] for r in fields if not r["check"]], ["2028-02-29", "EUR 12.00"])
        self.assertEqual([r["raw"] for r in fields if r["check"]], ["Invoice", "2027-02-29", "03/04/2025", "$12.45", "12,50 EUR", "T-901"])
        self.assertTrue(all(text[r["start"]:r["end"]] == r["raw"] for r in fields))
        self.assertTrue(all(r["check"] for r in intake.extract(text, True)))
        self.assertEqual(len(intake.extract("USD 12 " * 500)), 51)

    def test_arrival_link_ambiguity_and_removal(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            file = home / "company.sqlite"
            business.start(file, "Mill")
            business.run(file, "add_product", {"name": "Clamp", "sku": "P-99", "price": "12"})
            docs = Documents(home, Policy(True), lambda why: None)
            raw = b"Invoice 2026-03-12\nPart no. p-99. Total USD 15.25"
            ident = docs.add("Bill.txt", BytesIO(raw), len(raw))["added"]
            with closing(docs.open()) as db:
                self.assertEqual(db.execute("select count(*) from intake").fetchone()[0], 1)
            def part():
                return next(f for f in docs.source({"document": ident, "page": 1})["fields"] if f["kind"] == "Part")
            self.assertEqual(part()["record"]["name"], "Clamp")
            began = time.monotonic()
            intake.link([], file, "a/" * 200_000 + "a." * 200_000)  # A page made to be slow.
            self.assertLess(time.monotonic() - began, 1)
            loose = intake.link([], file, "Fit P-99, not P-991 or XP-99. Then p-99 again.")
            self.assertEqual([(r["raw"], r["start"], r["record"]["name"]) for r in loose], [("P-99", 4, "Clamp")])
            business.run(file, "add_material", {"name": "Bar", "code": "P-99"})
            self.assertNotIn("record", part())
            self.assertEqual(business.run(file, "invoices", {}), [])
            docs.remove({"id": ident})
            with closing(docs.open()) as db:
                self.assertEqual(db.execute("select count(*) from intake").fetchone()[0], 0)
