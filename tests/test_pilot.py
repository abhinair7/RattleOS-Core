"""Pilot metrics, local policy scope and input validation with real SQLite and policy host."""
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

from apps import pilot
from examples.pilot.run import run as example
from launcher.documents import Documents
from launcher.pilot import run, suggest
from examples.pilot.governance import compare
from examples.pilot.budget import compare as budget_compare
from launcher.policy import HOST, Policy


class PilotMetrics(unittest.TestCase):
    def test_synthetic_three_domains(self):
        reports = example()["domains"]
        self.assertEqual(len(reports), 3)
        for r in reports:
            self.assertEqual((r["answerable"], r["unanswerable"]), (3, 1))
            self.assertEqual((r["bm25_hits"], r["retrieval_hits"], r["supported"], r["abstained"]), (3, 3, 3, 1))
            self.assertEqual(r["review"], 0)
            self.assertTrue(all(v >= 0 for v in r["p95_ms"].values()))

    @unittest.skipUnless(HOST.is_file(), "needs make host")
    def test_paired_gate_control(self):
        report = compare()
        self.assertEqual(report["unrestricted"]["unauthorized_writes"], 3)
        self.assertEqual(report["rattleos"]["unauthorized_writes"], 0)
        self.assertEqual(report["unrestricted"]["legitimate_writes"], 1)
        self.assertEqual(report["rattleos"]["legitimate_writes"], 1)
        self.assertEqual(report["rattleos"]["final_price"], 130)

    @unittest.skipUnless(HOST.is_file(), "needs make host")
    def test_stateful_budget_survives_restart(self):
        report = budget_compare()
        self.assertEqual(report["per_call_limit"]["readback_after_restart"], 651)
        self.assertEqual(report["rattleos"]["readback_before_restart"], 400)
        self.assertEqual(report["rattleos"]["readback_after_restart"], 500)
        self.assertEqual(report["rattleos"]["decisions"], report["oracle"])
        self.assertEqual(report["rattleos"]["false_denies"], 0)

    def test_invalid_labels(self):
        for case in (
            {"question": " ", "expected": "", "document": None},
            {"question": "x", "expected": "x", "document": True},
            {"question": "x", "expected": "x", "document": None},
            {"question": "x", "expected": "", "document": 1},
            {"question": "x" * 1001, "expected": "", "document": None},
        ):
            with self.subTest(case=case), self.assertRaises(ValueError):
                pilot.cases_from({"cases": [case]})
        with self.assertRaises(ValueError):
            pilot.cases_from({"cases": []})


@unittest.skipUnless(HOST.is_file(), "needs make host")
class PilotScope(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.docs = Documents(Path(tmp.name), Policy(True), lambda _: None)
        with closing(self.docs.open()) as db:
            self.public = self.add(db, "Approved", "Refund requests need a receipt.", ["agents"])
            self.hidden = self.add(db, "Restricted", "Refund requests need an authorization code.", [])
            self.old = self.add(db, "Obsolete", "Refund requests need a voucher.", ["agents"])
            db.execute("INSERT INTO versions VALUES (?,?)", (self.old, self.public))
            self.competitor = self.add(db, "Competing", "Refund requests need a reference number.", ["agents"])

    def add(self, db, name, text, apps):
        ident = Documents.enter(db, name, ".txt", name, len(text), 0, json.dumps(apps))
        Documents.fill(db, ident, [(1, text, "")], {})
        return ident

    def body(self, selected=None, expected=None):
        return {"documents": selected or [self.public],
                "cases": [{"question": "Refund requests?", "expected": "need a receipt", "document": expected or self.public}]}

    def test_scope_reads_only_selected_and_current(self):
        report = run(self.docs, self.body())
        self.assertEqual(report["supported"], 1)
        self.assertEqual([s["document"] for s in report["cases"][0]["sources"]], [self.public])
        self.assertNotIn("authorization code", json.dumps(report))
        for selected in ([self.hidden], [self.old], [self.public, self.hidden]):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                run(self.docs, self.body(selected))
        with self.assertRaises(ValueError):
            run(self.docs, self.body(expected=self.hidden))

    def test_competing_answers_need_review_and_missing_expected_is_not_success(self):
        report = run(self.docs, self.body([self.public, self.competitor]))
        self.assertEqual(report["supported"], 0)
        self.assertEqual(report["review"], 1)
        self.assertEqual(len(report["cases"][0]["sources"]), 2)
        body = self.body()
        body["cases"][0]["expected"] = "credit card"
        report = run(self.docs, body)
        self.assertEqual(report["supported"], 0)
        self.assertEqual(report["review"], 1)

    def test_typed_customer_assistance_is_conservative(self):
        data = {"documents": [self.public], "question": "Refund requests?"}
        report = suggest(self.docs, data)
        self.assertEqual(len(report["sources"]), 1)
        self.assertIn("Confirm", report["message"])
        self.assertIn("receipt", report["sources"][0]["quote"])
        report = suggest(self.docs, {**data, "question": "Warranty shipping?"})
        self.assertEqual(report["sources"], [])
        self.assertIn("Escalate", report["message"])
        report = suggest(self.docs, {**data, "documents": [self.public, self.competitor]})
        self.assertIn("Several", report["message"])
        with self.assertRaises(ValueError):
            suggest(self.docs, {**data, "documents": [self.hidden]})

    def test_revocation_prevents_read(self):
        with closing(self.docs.open()) as db:
            db.execute("UPDATE documents SET apps='[]' WHERE id=?", (self.public,))
        with self.assertRaises(ValueError):
            run(self.docs, self.body())

    def test_negative_with_retrieved_answer_is_review(self):
        body = self.body()
        body["cases"][0].update(expected="", document=None)
        report = run(self.docs, body)
        self.assertEqual(report["abstained"], 0)
        self.assertEqual(report["review"], 1)


if __name__ == "__main__":
    unittest.main()
