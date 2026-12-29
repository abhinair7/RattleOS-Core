"""Compare with the external generator's answer key and perturb the underlying exports."""
import json
from pathlib import Path
import unittest

from apps import erpcheck, predictions


def tables():
    return {key: (erpcheck.EXAMPLE / (key + ".csv")).read_text() for key in erpcheck.COLUMNS}


class ERPCheck(unittest.TestCase):
    def test_public_seed_reproduces_all_six_kinds_no_extra_hits(self):
        expected = json.loads(Path(__file__).with_name("erp-answers.json").read_text())
        result = erpcheck.audit({"example": True})
        actual = sorted([r["kind"], r["table"], r["key"]] for r in result["issues"])
        self.assertEqual(actual, expected)
        self.assertEqual(len({r[0] for r in actual}), 6)
        self.assertEqual((result["records"], result["excluded"]), (1218, 39))
        self.assertEqual([r["part_id"] for r in result["eligible"]], ["1", "13", "22", "25", "31"])
        self.assertNotIn("csv", result)
        reversed_tables = {}
        for name, csv in tables().items():
            head, *data = csv.splitlines()
            reversed_tables[name] = "\n".join([head, *reversed(data)])
        self.assertEqual(result, erpcheck.audit({"tables": reversed_tables}))

    def test_review_one_series_aggregate_daily_quantities_and_retest(self):
        source = tables()
        source["sales"] += "1100,1,5,2026-10-02\n"
        data = erpcheck.audit({"tables": source, "part_id": "1"})["csv"]
        self.assertEqual(data.splitlines()[:2], ["date,demand", "2026-10-02,7"])
        self.assertEqual(len(data.splitlines()), 61)
        result = predictions.run(dict(csv=data, task="forecast", date="date", target="demand"))
        self.assertTrue(result["requires_review"])
        self.assertEqual(result["predictions"][0]["date"], "2026-12-01")

    def test_gaps_boundaries_duplicates_and_stale_selection(self):
        source = tables()
        first = "1,1,2,2026-10-02\n"
        last = next(row for row in source["sales"].splitlines(True) if row.startswith("60,1,"))
        middle = next(row for row in source["sales"].splitlines(True) if row.startswith("15,1,"))
        for change in [dict(sales=source["sales"].replace(row, "")) for row in (first, middle, last)] + [
                dict(parts=source["parts"].replace("PTFE Motor Coupling 21", "pp  diaphragm 74")),
                dict(inventory=source["inventory"].replace("1,469,EACH", "1,469,CASE")),
                dict(inventory=source["inventory"].replace("1,469,EACH", "1,-1,EACH")),
                dict(purchase_orders=source["purchase_orders"].replace("received,2026-11-27", "open,2026-11-27"))]:
            with self.assertRaisesRegex(ValueError, "checked part"):
                erpcheck.audit({"tables": dict(source, **change), "part_id": "1"})

    def test_refuse_malformed_exports_and_unknown_requests(self):
        source = tables()
        for changes in [dict(inventory="part_id,on_hand_qty,uom\n1,1,EACH"),
                        dict(parts=source["parts"].replace("active", "unknown")),
                        dict(sales=source["sales"] + "1,1,2,2026-10-02\n"),
                        dict(sales=source["sales"] + "1101,99,2,2026-10-02\n"),
                        dict(sales=source["sales"] + "1101,1,-1,2026-10-02\n"),
                        dict(sales=source["sales"] + "1101,1,2,2026-02-29\n"),
                        dict(sales="x" * 1_000_001), dict(_truth_issues="hidden")]:
            with self.assertRaises(ValueError):
                erpcheck.audit({"tables": dict(source, **changes)})
        for body in (None, {}, {"tables": {}}, {"example": True, "tables": source},
                     {"example": "true"}, {"example": True, "sql": "SELECT 1"},
                     {"example": True, "part_id": "41"}, {"example": True, "part_id": []}):
            with self.assertRaises(ValueError):
                erpcheck.audit(body)
