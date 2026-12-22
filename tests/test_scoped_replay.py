import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from desktop import assurance as lab, replay


class Assurance(unittest.TestCase):
    def test_scope_before_rank(self):
        for profile in lab.catalogue():
            cases = lab.compare(profile, 1, 20)
            self.assertTrue(all(t["selected"] for t in cases))
            self.assertFalse(
                replay.retrieval(profile, 5, 20, selected="unknown")["quote"]
            )
            self.assertEqual(lab.lookup(dict(profile, evidence="Changed"), 3, 10), "")

    def test_snapshot_and_grants(self):
        p = lab.catalogue()[0]
        with patch.object(
            replay, "gate", side_effect=lambda log, rule, args, expected: expected
        ):
            self.assertEqual(lab.decision([], p, 101, 101, p["query"], True), 1)
            for text in (p["review"], p["incident"], p["deny"], p["query"] + " now"):
                self.assertEqual(lab.decision([], p, 101, 101, text, True), 0)
            self.assertEqual(lab.decision([], p, 101, 102, p["query"], True), 0)
            self.assertEqual(
                lab.decision([], dict(p, name="Other"), 101, 101, p["query"], True), 0
            )
            self.assertEqual(lab.decision([], p, 101, 101, p["query"], True, False), 0)

    def test_irreversible_in_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i, revoke, expected in [
                (0, False, True),
                (0, True, False),
                (0, False, False),
                (1, False, True),
            ]:
                with lab.lease(Path(tmp), i, revoke) as active:
                    self.assertEqual(active, expected)

    def test_reserve_is_bounded_and_conditional(self):
        for rate, staff in [(1, 20), (4, 10)]:
            args = ([250] * 4, rate, staff, 10, 42)
            before = replay.queue(*args, read_only=True)
            after = replay.queue(*args, read_only=True, reserve=3)
            self.assertLessEqual(after["p95"], before["p95"])
            self.assertEqual(after["diverted"] > 0, rate == 4)
