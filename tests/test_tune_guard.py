import tempfile
import unittest
from unittest.mock import Mock
from launcher.tune import Tune, KNOBS, write


class Promotion(unittest.TestCase):
    def test_only_reviewed_current_results_can_change_defaults(self):
        with tempfile.TemporaryDirectory() as home:
            desk = Mock()
            desk.halted.return_value = False
            desk.documents.readable.return_value = ["doc"]
            tune = Tune(home, desk)
            tune.mark = Mock(return_value="current")
            tune.view = Mock(return_value={})
            score = dict(right=8, of=10, low=.1, high=.9)
            best = dict.fromkeys(KNOBS, 1)
            best["model"] = 0
            result = dict(verdict="better", best=best, new=score)
            rows = tune.keep([dict(ask="Where?", answers=["Boston"], checked=True)])["questions"]
            run = dict(checked_version=tune.checked_version(rows), id="reviewed", tested_ids=["doc"], remote=True, documents="current",
                       ids=["local"], models=["Local"], embed=None, at="today", result=result)
            request = dict(do="use", run="reviewed")
            for change in [dict(checked_version=None), dict(busy=True), dict(failed="exit"), dict(id="new"),
                           dict(documents="old"), dict(tested_ids=["removed"]),
                           dict(result=dict(result, verdict="worse")), dict(result=dict(result, same=True))]:
                tune.run = dict(run, **change)
                with self.assertRaises(ValueError):
                    tune.do(request)
                self.assertFalse((tune.home / "use.json").exists())
            tune.run = run
            with self.assertRaises(ValueError):
                tune.do(dict(do="use"))
            desk.halted.return_value = True
            with self.assertRaises(ValueError):
                tune.do(request)
            desk.halted.return_value = False
            for correction in [dict(answers=["Chicago"]), dict(checked=False), dict(found="Updated evidence"), dict(none=True)]:
                tune.keep([{**rows[0], **correction}])
                with self.assertRaisesRegex(ValueError, "checked questions"):
                    tune.do(request)
                self.assertIsNone(tune.setting())
            tune.keep(rows + [dict(ask="New draft?", answers=["Yes"], checked=False)])
            tune.do(request)
            desk.documents.readable.assert_called_with("agents", True)
            self.assertEqual(tune.setting()["run"], "reviewed")
            tune.do(dict(do="back"))
            self.assertIsNone(tune.setting())

    def test_saved_result_needs_new_test_after_a_correction(self):
        with tempfile.TemporaryDirectory() as home:
            desk = Mock()
            desk.halted.return_value = False
            desk.documents.readable.return_value = ["doc"]
            desk.documents.view.return_value = {"rows": []}
            desk.agents.models.return_value = []
            first = Tune(home, desk)
            rows = first.keep([dict(ask="Refund window?", answers=["30 days"], checked=True)])["questions"]
            run = dict(id="first", checked_version=first.checked_version(rows), tested_ids=["doc"],
                       documents="current", remote=False, ids=["small"], models=["Small"], embed=None,
                       at="today", result=dict(verdict="better", best={**dict.fromkeys(KNOBS, 1), "model": 0},
                                               new=dict(right=8, of=10, low=.1, high=.9)))
            write(first.home / "result.json", run)
            tune = Tune(home, desk)
            tune.mark = Mock(return_value="current")
            self.assertFalse(tune.view()["run"]["cases_changed"])
            tune.do(dict(do="use", run="first"))
            corrected = tune.keep([{**rows[0], "answers": ["14 days"]}])["questions"]
            self.assertTrue(tune.view()["run"]["cases_changed"])
            self.assertTrue(tune.view()["now"]["old"])
            with self.assertRaisesRegex(ValueError, "checked questions"):
                tune.do(dict(do="use", run="first"))
            self.assertEqual(tune.setting()["run"], "first")
            tune.run = dict(run, id="second", checked_version=tune.checked_version(corrected))
            fresh = tune.do(dict(do="use", run="second"))
            self.assertFalse(fresh["now"]["old"])
            self.assertEqual(fresh["now"]["run"], "second")
