"""Cutoff and reproducibility checks without model weights, downloads or third-party packages."""
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest

from ci import field_trial


class FieldTrial(unittest.TestCase):
    def test_future_edits_cannot_change_the_inputs_or_past_scores(self):
        rows = [((date(2020, 1, 1) + timedelta(days=i)).isoformat(), float(i % 9)) for i in range(725)]
        changed = rows[:455] + [(day, 500.) for day, _ in rows[455:]]
        self.assertEqual(field_trial.features(rows, rows, 455), field_trial.features(changed, changed, 455))
        before, after = list(field_trial.forward(rows)), list(field_trial.forward(changed))
        self.assertEqual(before[0], after[0])
        self.assertEqual(before[1]["selected"], after[1]["selected"])
        self.assertNotEqual(before[1]["mae"], after[1]["mae"])
        for a, b in zip(before, before[1:]):
            self.assertLess(a["end"], b["start"])

    def test_changed_input_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "example.csv"
            path.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "original hourly"):
                field_trial.daily(path, field_trial.HASHES[0])
