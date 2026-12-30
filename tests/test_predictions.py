"""Chronological selection, baseline fallback, input privacy, and bounded CPU comparison."""
from contextlib import redirect_stdout
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from apps import predictions
from apps.specialists import LocalModels, TAB
from launcher import prediction, voice
from launcher.desk import Desk


def case(task="forecast"):
    raw = predictions.example(task)
    return dict(predictions.inspect({"csv": raw}), csv=raw, features=["backlog"] if task == "risk" else [])


class Predictions(unittest.TestCase):
    def test_time_series_uses_only_past_values(self):
        body = case()
        result = predictions.run(body)
        self.assertEqual(result["selected"], "Recent trend")
        self.assertEqual([m["test"] for m in result["methods"]], [2, 5, 1.5])
        self.assertEqual(result["predictions"][0]["estimate"], 218.5)
        self.assertTrue(result["requires_review"])
        self.assertEqual(result["test_rows"], 12)
        # Perturb the final holdout. Selection and every validation score must stay fixed.
        rows = body["csv"].splitlines()
        for i in range(49, 61):
            rows[i] = rows[i].split(",")[0] + ",500"
        changed = predictions.run(dict(body, csv="\n".join(rows)))
        self.assertEqual(changed["selected"], result["selected"])
        self.assertEqual([m["validation"] for m in result["methods"]], [m["validation"] for m in changed["methods"]])
        self.assertFalse(changed["beat_baseline"])
        self.assertEqual(changed["used"], "Last value")

    def test_equally_good_guesses_stay_on_baseline(self):
        body = case()
        rows = body["csv"].splitlines()
        rows[1:-1] = [r.split(",")[0] + ",6" for r in rows[1:-1]]
        answer = predictions.run(dict(body, csv="\n".join(rows)))
        self.assertFalse(answer["beat_baseline"])
        self.assertEqual(answer["predictions"][0]["estimate"], 6)

    def test_grouped_dates_and_numeric_only_input(self):
        body = case("risk")
        task, rows, future, a, b = predictions.prepare(body)
        for cut in (a, b):
            self.assertLess(rows[cut-1][0], rows[cut][0])
        self.assertEqual((a,b,len(future)), (72,96,2))
        answer = prediction.run(None, body)
        low, high = answer["predictions"]
        self.assertLess(low["estimate"], high["estimate"])
        self.assertTrue(answer["beat_baseline"])
        self.assertNotIn("O00", json.dumps(answer))
        self.assertNotIn("order_id", json.dumps(answer))
        self.assertEqual(answer["metric"], "Brier score")

    def test_specialist_does_not_see_holdout_or_other_columns(self):
        class Probe:
            def __init__(self):
                self.sizes = []
            def classify(self, pairs, items):
                self.sizes.append((len(pairs), len(items)))
                assert all(len(x) == 1 for x, y in pairs)
                return [.5] * len(items)
            def forecast(self, contexts):
                self.sizes.extend(map(len, contexts))
                return [h[-1] for h in contexts]
        probe = Probe()
        self.assertNotEqual(predictions.run(case("risk"), probe)["selected"], "TabICL")
        self.assertEqual(probe.sizes, [(72,24), (96,24), (120,2)])
        probe = Probe()
        predictions.run(case(), probe)
        self.assertEqual(probe.sizes, list(range(36, 61)))
        for wrong in ([], [math.nan] * 12, [math.inf] * 12):
            with self.assertRaises(ValueError):
                predictions.run(case(), SimpleNamespace(forecast=lambda ctx: wrong))

    def test_invalid_or_leaky_data_does_not_score(self):
        body = case("risk")
        for change in [dict(target="date"), dict(features=["order_id"]), dict(features=["late"]),
                       dict(features=["backlog"] * 2), dict(features=[]), dict(features=["unknown"]),
                       dict(csv=body["csv"].replace(",0,0", ",NaN,0", 1)),
                       dict(csv=body["csv"].replace("backlog", "delivered"), features=["delivered"]),
                       dict(csv=body["csv"].replace(",0,0", ",0,8", 1))]:
            with self.assertRaises(ValueError):
                predictions.run(dict(body, **change))
        lines = body["csv"].splitlines()
        lines[1:-2] = [",".join([*r.split(",")[:2], r.split(",")[-1], r.split(",")[-1]]) for r in lines[1:-2]]
        with self.assertRaisesRegex(ValueError, "leakage"):
            predictions.run(dict(body, csv="\n".join(lines)))
        body = case()
        lines = body["csv"].splitlines()
        for bad in (lines[:10], lines + [lines[-1]], lines[:8] + lines[9:], lines+[lines[1]],
                    lines[:-1] + ["2024-01-01,"], ["week,week"] + lines[1:]):
            with self.assertRaises(ValueError):
                predictions.run(dict(body, csv="\n".join(bad)))

    def test_model_restrictions_and_integrity(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, RATTLEOS_PREDICTION_MODELS=folder):
            desk = SimpleNamespace(halted=lambda: True, bounds=SimpleNamespace(against=lambda m: "no"))
            with self.assertRaisesRegex(ValueError, "restricted"):
                prediction.run(desk, dict(case(), specialist=True))
            desk.halted = lambda: False
            with self.assertRaisesRegex(ValueError, "restricted"):
                prediction.run(desk, dict(case("risk"), specialist=True))
            (Path(folder)/TAB).write_bytes(b"invalid")
            with self.assertRaisesRegex(ValueError, "Unexpected weights"):
                LocalModels(folder).classify([], [])
        with self.assertRaisesRegex(ValueError, "private workspace"):
            Desk.screen({"window":"predictions", "private":False, "name":"table", "text":"private", "picked":""})

    def test_voice_and_automation(self):
        for question in ("Forecast demand", "Predict late orders", "Which orders are likely to ship late?"):
            self.assertEqual(voice.understand(question, {})["app"], "predictions")
        body = case()
        with patch.object(sys, "argv", ["predictions", "--task", "forecast", "--date", "week", "--target", "demand"]), \
                patch.object(sys, "stdin", io.StringIO(body["csv"])), redirect_stdout(io.StringIO()) as out:
            predictions.main()
        self.assertEqual(json.loads(out.getvalue()), predictions.run(body))

    def test_late_labels_are_excluded_before_each_decision(self):
        body = dict(case("risk"), delay_days=7, reviews_per_day=1)
        result = predictions.run(body)
        self.assertEqual(result["fit_rows"], [70, 94, 118])
        self.assertEqual((result["validation_rows"], result["test_rows"]), (22, 22))
        self.assertEqual(result["impact"]["reviewed"], 11)
        rows = body["csv"].splitlines()
        for i in (119,120):
            rows[i] = rows[i][:-1] + str(1-int(rows[i][-1]))
        self.assertEqual(predictions.run(dict(body, csv="\n".join(rows))), result)
        for options in (dict(delay_days=60), dict(reviews_per_day=0), dict(delay_days=-1),
                        dict(tolerance=1), dict(reviews_per_day=True)):
            with self.assertRaises(ValueError):
                predictions.run(dict(body, **options))

    def test_business_limits_and_reproducible_ties(self):
        result = predictions.run(dict(case(), tolerance=2))
        self.assertEqual(result["impact"], dict(tolerance=2, outside=4, baseline_outside=8))
        result = predictions.run(dict(case("risk"), reviews_per_day=2))
        self.assertEqual(result["impact"]["missed"], 0)
        self.assertIn("file order", " ".join(result["warnings"]))
        result = predictions.review([(1, 2, [], 0), (1, 3, [], 1)], [.4, .4], 1)
        self.assertEqual((result["caught"], result["missed"], result["false_alarms"]), (0,1,1))

    def test_infer_next_date_without_inventing_history(self):
        from datetime import date
        rows = case()["csv"].splitlines()
        r = predictions.run(dict(case(), csv="\n".join(rows[:-1])))
        self.assertIsNone(r["predictions"][0]["row"])
        self.assertEqual(r["predictions"][0]["date"], "2026-03-02")
        self.assertEqual(predictions.next_date([date(2024,1,31),date(2024,2,29)]), date(2024,3,31))
        for col in ("unit", "sensor_id"):
            csv = "\n".join(row + "," + (col if not i else str(i%2)) for i,row in enumerate(rows))
            with self.assertRaises(ValueError):
                predictions.run(dict(case(), csv=csv))
        self.assertEqual(case("risk")["candidates"], ["backlog"])

    def test_paired_time_diagnostics_cover_every_test_row(self):
        for task in ("forecast", "risk"):
            result = predictions.run(case(task))
            checks = result["diagnostics"]
            first, last = checks["periods"]
            self.assertLess(first["end"], last["start"])
            for field, name in (("score", "selected"), ("baseline", "baseline")):
                overall = sum(p[field]*p["count"] for p in checks["periods"]) / result["test_rows"]
                expected = next(m["test"] for m in result["methods"] if m["name"] == result[name])
                self.assertAlmostEqual(overall, expected)
            bins = checks["calibration"]
            self.assertEqual(sum(c["count"] for c in bins), result["test_rows"] if task == "risk" else 0)
            if task == "risk":
                self.assertEqual(sum(c["count"] * c["event_rate"] for c in bins), 11)
