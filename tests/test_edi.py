"""Files that companies, insurers and practices send each other: read into plain tables, and refused when they are damaged."""

import csv
import io
import json
from pathlib import Path
import unittest

from apps import edi

HERE = Path(__file__).resolve().parent.parent / "examples/edi"
rows = lambda said: list(csv.DictReader(io.StringIO(said["text"])))  # noqa: E731


class Edi(unittest.TestCase):
    def test_an_order(self):
        got = rows(edi.any_((HERE / "order.edi").read_text()))
        self.assertEqual([(r["Order number"], r["Product"], r["Quantity"], r["Unit price"]) for r in got], [("PO-88121", "Star tracker", "4", "18400"), ("PO-88121", "Sun sensor", "12", "950")])

    def test_what_the_insurer_decided_stays_with_its_patient(self):
        got = rows(edi.any_((HERE / "prior-authorizations.edi").read_text()))
        self.assertEqual([(r["Patient"], r["Decision"], r["Authorization"]) for r in got], [("ROSA SAMPLE", "Approved", "AUTH70211"), ("THEO EXAMPLE", "Still open", ""), ("MINA TESTER", "Not approved", "")])

    def test_a_result_gets_a_line_of_its_own(self):
        got = rows(edi.any_((HERE / "arrivals.hl7").read_text()))
        self.assertEqual([(r["Patient"], r["What happened"], r["Test"], r["Out of range"]) for r in got], [("ROSA SAMPLE", "Arrived", "", ""), ("THEO EXAMPLE", "Result", "Glucose", "High"), ("THEO EXAMPLE", "Result", "Sodium", "")])

    def test_health_records_name_the_patient_and_not_a_number(self):
        got = rows(edi.any_((HERE / "coverage.fhir.json").read_text()))
        self.assertEqual({r["Patient"] for r in got if r["Kind"] != "Patient"}, {"Rosa Sample"})
        self.assertEqual(got[3]["Result"], "128 mg/dL")

    def test_an_unknown_code_stays_as_it_is(self):
        text = (HERE / "prior-authorizations.edi").read_text().replace("HCR*A4", "HCR*ZZ")
        self.assertEqual(rows(edi.any_(text))[1]["Decision"], "ZZ")

    def test_a_damaged_file_is_refused(self):
        whole = (HERE / "order.edi").read_text()
        for text in (whole[:80], whole.replace("*850*", "*999*"), "", "MSH|", '{"resourceType": "Bundle"', json.dumps({"resourceType": "Bundle", "entry": []}), "MSH|^~\\&|A\n" * 400_000):
            with self.assertRaises(ValueError, msg=text[:40]):
                edi.any_(text)


if __name__ == "__main__":
    unittest.main()
