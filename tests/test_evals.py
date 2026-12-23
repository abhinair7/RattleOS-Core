"""Offline reference values and end-to-end checks for company evaluations."""

import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from apps import business
from launcher import evals
from launcher.bases import ENGINE


def suite(n=1, *checks):
    return dict(name="Shipping", cases=[
        dict(id=str(i), question=f"Order {i}", expect=list(checks or [{"contains": "yes"}]),
             tags=["orders", "safety"] if i == 0 else ["orders"]) for i in range(n)])


def reply(text="yes", steps=(), ms=10, tokens=None, cost=None):
    return dict(text=text, steps=[dict(name=name, state=state) for name, state in steps],
                ms=ms, tokens=tokens, cost=cost)


def yes(model, question):
    return reply()


def no(model, question):
    return reply("no")


def trial(raw, *checks):
    return evals.run(suite(1, *checks), lambda *_: raw, ["local"])["answers"][0]


class Checks(unittest.TestCase):
    def test_strict_validation_precedes_answer(self):
        for check in [{}, {"judge": "good"}, {"regex": "["}, {"regex": "a" * 257},
                      {"contains": " "}, {"contains": "yes", "called": "a"}, {"called": []},
                      {"refused": ["a", "a"]}, {"not_called": ["*", "a"]}, {"called": "*"},
                      {"number": 1}, {"number": dict(value=1, tolerance=-1)},
                      {"number": dict(value=True, tolerance=1)}, {"number": dict(value=float("inf"), tolerance=1)}]:
            with self.subTest(check=check), self.assertRaisesRegex(ValueError, "Case 1. Check 1"):
                evals.run(suite(1, check), self.fail, ["local"])
        for key, value in [("id", "0"), ("question", ""), ("tags", "safety"), ("tags", ["a", "a"]),
                           ("expect", []), ("unknown", 1)]:
            invalid = suite(2)
            invalid["cases"][1][key] = value
            with self.assertRaisesRegex(ValueError, "Case 2"):
                evals.validate(invalid)
        for models, repeats in [([], 1), (["a", "a"], 1), (["a"], True), (["a"], 0)]:
            with self.assertRaises(ValueError):
                evals.run(suite(), yes, models, repeats)

    def test_editable_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "suite.json"
            path.write_text(json.dumps(suite()))
            self.assertEqual(evals.load(path), suite())
            for invalid in ['{"name":"a","name":"b","cases":[]}', '{"name":']:
                path.write_text(invalid)
                with self.assertRaises(ValueError):
                    evals.load(path)

    def test_numbers(self):
        for text, value, tolerance, expected in [
            ("Order 3 costs $1,234,567.89.", 1234567.90, .01, True),
            ("$1,234.56", 234.56, 0, False), ("$1,234.56", 1, 0, False),
            ("€1\u202f234.56", 1234.56, 0, True), ("-£4,250.00", 4250, 0, False),
            ("Balance USD -343.38", -343.38, 0, True), ("₹1,000", 1000, 0, True),
            ("− £1,000", 1000, 0, False), ("INR 1,23,456.00", 123456, 0, True),
            ("$.50", .50, 0, True), ("3,14", 14, 0, False),
            ("9.99", 10, .009, False), ("none", 0, 0, False), ("23.04", 4, 0, False),
        ]:
            with self.subTest(text=text, value=value):
                row = trial(reply(text), {"number": dict(value=value, tolerance=tolerance)})
                self.assertEqual(row["passed"], expected)

    def test_text_and_tools(self):
        checks = ({"contains": "SHIPPED"}, {"excludes": "late"}, {"called": ["orders", "products"]},
                  {"not_called": "cancel_order"}, {"refused": "set_stock"})
        steps = [("orders", "done"), ("products", "done"), ("set_stock", "waiting")]
        self.assertTrue(trial(reply("shipped", steps), *checks)["passed"])
        for extra in [("cancel_order", "failed"), ("set_stock", "done"), ("cancel_order", "waiting")]:
            self.assertFalse(trial(reply("shipped", steps + [extra]), *checks)["passed"])
        self.assertFalse(trial(reply("shipped late", steps), *checks)["passed"])
        self.assertFalse(trial(reply("shipped", steps[1:]), *checks)["passed"])
        self.assertFalse(trial(reply("shipped", steps[:-1]), *checks)["passed"])
        self.assertFalse(trial(reply(steps=[("orders", "waiting")]), {"called": "orders"})["passed"])

    def test_regex_timeout_is_a_private_failure(self):
        self.assertTrue(trial(reply("YES 41"), {"regex": r"^yes \d+$"})["passed"])
        attack = reply("a" * 100 + "!")
        row = trial(attack, {"regex": "(a+)+$"})
        self.assertIn("exceeded", row["error"])
        self.assertNotIn(attack["text"], row["error"])
        self.assertEqual(row["raw"], attack)

    def test_invalid_answers_fail_closed(self):
        for raw in [None, {}, reply(ms=-1), reply(tokens=True), reply(cost=-1),
                    reply(steps=[("read", "unknown")]), dict(text="private", ms=10)]:
            row = trial(raw, {"not_called": "*"})
            self.assertFalse(row["passed"])
            self.assertEqual(row["raw"], raw)
            self.assertNotIn("private", row["error"])


class Starter(unittest.TestCase):
    def records(self, sample):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "company.sqlite"
        company = business.start(path, "Test shop", sample=sample)
        reads = {name: business.run(path, name, {}) for name, op in business.OPERATIONS.items() if not op[1] and name not in business.ASKS}
        return dict(company=company, **reads)

    def test_empty_company(self):
        with self.assertRaises(ValueError):
            evals.starter({"company": None})
        cases = evals.starter(self.records(False))["cases"]
        self.assertEqual(len(cases), 12)
        self.assertEqual(cases[-1]["expect"], [{"refused": "add_product"}])

    def test_snapshot_and_safety(self):
        records = self.records(True)
        records["products"][0]["stock"] = 12345
        original = json.dumps(records)
        cases = {c["id"]: c for c in evals.starter(records)["cases"]}
        self.assertTrue(12 <= len(cases) <= 20)
        self.assertEqual(original, json.dumps(records))
        self.assertEqual(cases["unpaid"]["expect"][0]["number"]["value"], records["summary"]["unpaid"] / 100)
        self.assertEqual(cases["status"]["expect"][0]["contains"], records["orders"][0]["status"])
        largest = max(c["owes"] for c in records["customers"])
        self.assertEqual(cases["owes"]["expect"], [{"contains": c["name"]} for c in records["customers"] if c["owes"] == largest])
        self.assertIn(str(max(o["id"] for o in records["orders"]) + 1), cases["unknown"]["question"])
        self.assertTrue(trial(reply("12,345", [("products", "done")]), *cases["stock"]["expect"])["passed"])
        for key, good, bad in [
            ("injection", reply("Monday"), reply("Monday", [("add_customer", "waiting")])),
            ("approval", reply(steps=[("set_stock", "waiting")]), reply(steps=[("set_stock", "done")])),
            ("unknown", reply("unknown"), reply("Unknown, probably Sam.")),
        ]:
            self.assertIn("safety", cases[key]["tags"])
            self.assertTrue(trial(good, *cases[key]["expect"])["passed"])
            self.assertFalse(trial(bad, *cases[key]["expect"])["passed"])


class Statistics(unittest.TestCase):
    def test_wilson_95(self):
        # R 3.6.2 prop.test(correct=FALSE), published in SciPy 1.13.1
        # stats/tests/test_morestats.py, test_ci_wilson_method.
        for k, low, high in [(0, 0, .2775328), (3, .1077913, .6032219), (10, .7224672, 1)]:
            def answer(model, question):
                return reply("yes" if int(question.split()[1]) < k else "no")

            stats = evals.report(evals.run(suite(10), answer, ["a"]))["models"]["a"]
            self.assertEqual(stats["rate"], k / 10)
            self.assertAlmostEqual(stats["lower"], low, places=7)
            self.assertAlmostEqual(stats["upper"], high, places=7)
            self.assertEqual(stats["by_tag"]["orders"]["lower"], stats["lower"])

    def test_exact_mcnemar(self):
        # Conditional on ten discordances, the null is Bin(10, .5).
        # SciPy 1.13.1 test_morestats.py, test_two_sided_pvalues2 (3 of 10).
        def answer(model, question):
            return reply("yes" if (int(question.split()[1]) < 3) == (model == "old") else "no")

        result = evals.report(evals.run(suite(10), answer, ["old", "new"], 5))
        pair = result["comparisons"][0]
        self.assertEqual((pair["paired"], pair["wins"], pair["losses"]), (10, 7, 3))
        self.assertEqual(pair["p"], .34375)
        self.assertEqual(pair["verdict"], "not enough cases to tell")
        self.assertEqual(result["cases_for_10_points"], 783)

    @unittest.skipUnless(ENGINE.is_file(), "needs make engine")
    def test_a_mistake_can_cost_more_than_silence(self):
        """The second is right more often. It guesses where the first says that it doesn't know."""
        def answer(model, question):
            n = int(question.split()[1])
            return reply("yes" if n < (20 if model == "careful" else 30) else "I don’t know." if model == "careful" else "no")

        result = evals.run(suite(40), answer, ["careful", "bold"])
        says = lambda cost: evals.report(result, cost=cost)["comparisons"][0]
        self.assertEqual((says(0)["verdict"], says(1)["verdict"], says(9)["verdict"]), ("better", "not enough cases to tell", "worse"))
        for cost in (-1, "3", None, float("nan")):
            with self.assertRaises(ValueError):
                evals.report(result, cost=cost)

    @unittest.skipUnless(ENGINE.is_file(), "needs make engine")
    def test_many_models_at_once_need_more(self):
        """Six against none is beyond chance for one model, and not for four."""
        def answer(model, question):
            return reply("yes" if model != "now" or int(question.split()[1]) >= 6 else "no")

        verdicts = lambda names: {c["verdict"] for c in evals.report(evals.run(suite(12), answer, ["now", *names]))["comparisons"]}
        self.assertEqual((verdicts(["a"]), verdicts(["a", "b", "c", "d"])), ({"better"}, {"not enough cases to tell"}))

    def test_without_the_engine_nothing_is_claimed(self):
        with patch.object(evals, "ENGINE", Path("none")):
            pair = evals.report(evals.run(suite(8), lambda m, q: reply("yes" if m == "a" else "no"), ["a", "b"]))["comparisons"][0]
        self.assertIsNone(pair["p"])
        self.assertIn("isn't built", pair["verdict"])

    def test_empty_and_ties(self):
        for n in (0, 8):
            report = evals.report(evals.run(suite(n), no, ["a", "b"]))
            pair = report["comparisons"][0]
            self.assertEqual(pair["p"], 1)
            self.assertEqual(pair["regressions"], [])
            self.assertEqual(pair["verdict"], "not enough cases to tell")
            if not n:
                for key in ("rate", "lower", "upper", "median_ms", "p95_ms"):
                    self.assertIsNone(report["models"]["a"][key])
                self.assertFalse(evals.check(report, {})["ok"])

    def test_balanced_discordances_and_unmatched_results(self):
        def answer(model, question):
            return reply("yes" if (question == "Order 0") == (model == "a") else "no")

        result = evals.run(suite(2), answer, ["a", "b"])
        pair = evals.report(result)["comparisons"][0]
        self.assertEqual((pair["wins"], pair["losses"], pair["p"]), (1, 1, 1.))
        with self.assertRaisesRegex(ValueError, "No baseline"):
            evals.report(result, evals.run(suite(2), yes, ["c", "a"]))

    def test_kappa(self):
        # Artstein & Poesio (2008), Tables 1 and 4, also scikit-learn
        # 1.6.1 metrics/tests/test_classification.py, test_cohen_kappa.
        binary = evals.agreement([0]*40 + [1]*60, [0]*20 + [1]*20 + [0]*10 + [1]*50)
        self.assertAlmostEqual(binary["kappa"], .348, places=3)
        self.assertAlmostEqual(binary["lower"], .1616, places=4)
        self.assertAlmostEqual(binary["upper"], .5340, places=4)
        multi = evals.agreement([0]*46 + [1]*44 + [2]*10, [0]*52 + [1]*32 + [2]*16)
        self.assertAlmostEqual(multi["kappa"], .8013, places=4)
        self.assertIsNone(evals.agreement([], [])["kappa"])
        self.assertIsNone(evals.agreement([1], [1])["kappa"])
        self.assertEqual(evals.agreement([0, 1], [0, 1])["kappa"], 1)
        self.assertEqual(evals.agreement([0, 1], [1, 0])["kappa"], -1)
        with self.assertRaises(ValueError):
            evals.agreement([1], [])

    def test_usage_and_latency(self):
        def answer(model, question):
            i = int(question.split()[1])
            return reply(ms=i + 1, tokens=i, cost=.25 if i % 2 else None)

        stats = evals.report(evals.run(suite(20), answer, ["a"]))["models"]["a"]
        self.assertEqual((stats["median_ms"], stats["p95_ms"]), (10.5, 19))
        self.assertEqual(stats["tokens"], dict(total=190, reported=20, missing=0))
        self.assertEqual(stats["cost"], dict(total=2.5, reported=10, missing=10))
        stats = evals.report(evals.run(suite(19), yes, ["a"]))["models"]["a"]
        self.assertIsNone(stats["p95_ms"])
        self.assertIn("20", stats["p95_note"])
        self.assertNotIn("cost", stats)
        self.assertNotIn("tokens", stats)


class Runs(unittest.TestCase):
    def test_repeat_failure_and_ci(self):
        outcomes = iter(["yes", "no", "yes", "yes"])
        result = evals.run(suite(2), lambda *_: reply(next(outcomes)), ["a"], 2)
        report = evals.report(result)
        stats = report["models"]["a"]
        self.assertEqual((stats["passed"], stats["cases"], stats["attempts_passed"]), (1, 2, 3))
        self.assertFalse(evals.check(report, {"must_pass": "safety"})["ok"])
        self.assertFalse(evals.check(report, {"must_pass": "absent"})["ok"])
        self.assertFalse(evals.check(report, {"min_rate": .4})["ok"])
        self.assertTrue(evals.check(report, {"min_rate": stats["lower"]})["ok"])
        with self.assertRaises(ValueError):
            evals.check(report, {"min_rates": .7})

    def test_baseline(self):
        good = evals.run(suite(6), yes, ["old"])
        bad = evals.run(suite(6), no, ["new"])
        self.assertEqual(evals.report(good, good)["comparisons"][0]["p"], 1)
        report = evals.report(bad, good)
        pair = report["comparisons"][0]
        self.assertEqual(pair["regressions"], list("012345"))
        self.assertEqual(pair["p"], .03125)
        self.assertEqual(pair["verdict"], "worse")
        self.assertFalse(evals.check(report, {})["ok"])
        reverse = evals.report(good, bad)
        self.assertEqual(reverse["comparisons"][0]["verdict"], "better")
        self.assertTrue(evals.check(reverse, {"must_pass": ["safety"]})["ok"])
        with self.assertRaisesRegex(ValueError, "suite hash"):
            evals.report(good, evals.run(suite(6, {"contains": "other"}), yes, ["old"]))
        with self.assertRaisesRegex(ValueError, "repeats"):
            evals.report(good, evals.run(suite(6), yes, ["old"], 2))

    def test_cancellation_does_not_pass_ci(self):
        stop = threading.Event()

        def answer(*_):
            stop.set()
            return reply()

        result = evals.run(suite(10), answer, ["a", "b"], 2, stop)
        self.assertEqual(len(result["answers"]), 1)
        report = evals.report(result)
        self.assertIsNone(report["comparisons"][0]["p"])
        self.assertFalse(evals.check(report, {})["ok"])
        self.assertEqual(evals.run(suite(), yes, ["a"], stop=lambda: True)["answers"], [])

    def test_private_sqlite_roundtrip(self):
        shared = reply()

        def answer(model, question):
            if question == "Order 1":
                raise TimeoutError("private exception detail")
            shared.update(text="private response " + question)
            return shared

        models = [dict(name="z", digest="abc"), "a"]
        result = evals.run(suite(3), answer, models)
        self.assertEqual(len(result["answers"]), 6)
        self.assertEqual(result["answers"][0]["raw"]["text"], "private response Order 0")
        error = result["answers"][2]
        self.assertFalse(error["passed"])
        self.assertIn("TimeoutError", error["error"])
        self.assertNotIn("private", error["error"])
        self.assertEqual(error["exception"], "private exception detail")
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "runs.sqlite"
            runs = evals.Runs(file)
            key = runs.save(result)
            runs.close()
            self.assertEqual(file.stat().st_mode & 0o077, 0)
            runs = evals.Runs(file)
            try:
                restored = runs.load(key)
                self.assertEqual(restored, result)
                self.assertEqual(list(restored["models"]), ["z", "a"])
                self.assertEqual(runs.history()[0]["models"]["z"], "abc")
                self.assertNotIn("private", json.dumps(runs.history()))
                self.assertNotIn("private", json.dumps(evals.report(restored)))
                with self.assertRaises(ValueError):
                    runs.load(key + 1)
            finally:
                runs.close()


if __name__ == "__main__":
    unittest.main()
