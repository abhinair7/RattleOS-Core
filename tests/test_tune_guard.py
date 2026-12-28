import tempfile
import unittest
from unittest.mock import Mock
from launcher.tune import Tune, KNOBS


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
            run = dict(id="reviewed", tested_ids=["doc"], remote=True, documents="current",
                       ids=["local"], models=["Local"], embed=None, at="today", result=result)
            request = dict(do="use", run="reviewed")
            for change in [dict(busy=True), dict(failed="exit"), dict(id="new"),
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
            tune.do(request)
            desk.documents.readable.assert_called_with("agents", True)
            self.assertEqual(tune.setting()["run"], "reviewed")
            tune.do(dict(do="back"))
            self.assertIsNone(tune.setting())
