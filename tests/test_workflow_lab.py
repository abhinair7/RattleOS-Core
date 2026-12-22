import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from desktop import idea, replay, probe


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.items = replay.profiles(replay.PROFILES)
        self.spec = dict(
            supported=True,
            channels=["light", "temperature"],
            supply="3.3V",
            width_mm=42,
            wall_mm=3,
        )

    def test_profile_is_data(self):
        f = self.root / "file"
        for bad in [
            dict(command="open"),
            dict(minutes=True),
            dict(minutes=999),
            dict(query=""),
            dict(name="a" * 60),
            dict(source="invalid\ntext"),
        ]:
            f.write_text(json.dumps([dict(self.items[0], **bad)]))
            with self.assertRaises(ValueError):
                replay.profiles(f)
        f.write_text(json.dumps([self.items[1]] * 2))
        with self.assertRaises(ValueError):
            replay.profiles(f)

    def test_scoped_search(self):
        for p in self.items:
            info = replay.retrieval(p, 3, 20)
            self.assertEqual(info["quote"], p["record"] + " " + p["evidence"])
            self.assertLessEqual(info["decoys"], 3)
        empty = replay.retrieval(dict(self.items[0], query="QX-77398"), 1, 0)
        self.assertFalse(empty["quote"])

    def test_same_arrivals(self):
        scenario = ([120, 240], 2, 4, 12, 42)
        base = replay.queue(*scenario)
        self.assertEqual(base, replay.queue(*scenario))
        self.assertGreater(base["p95"], replay.queue(*scenario, burst=False)["p95"])
        self.assertGreater(
            base["wait"], replay.queue([120, 240], 2, 10, 12, 42)["wait"]
        )

    def test_scoped_reads_and_matched_arrivals(self):
        latencies = [150, 200, 250, 300]
        reviewed = replay.queue(latencies, 2, 4, 12, 42)
        scoped = replay.queue(latencies, 2, 4, 12, 42, read_only=True)
        self.assertLess(scoped["p95"], reviewed["p95"])
        self.assertLess(scoped["late"], reviewed["late"])

    def test_capacity_requires_a_completed_run(self):
        from desktop.capacity import capacity

        with self.assertRaises(ValueError):
            list(capacity({"stage": "Failed"}))

    def test_wrong_gate_result_stops(self):
        with patch.object(
            replay, "checked", side_effect=lambda rule, args, log: log.append({}) or 1
        ):
            with self.assertRaises(PermissionError):
                replay.gate([], "release_data", (1, 1, 1), 0)

    def test_checkpoint_corruption(self):
        f = self.root / "router"
        f.write_bytes(b"abc")
        key = hashlib.sha256(b"abc").hexdigest()
        self.assertEqual(probe.checked_bytes(f, key, 3), b"abc")
        f.write_bytes(b"abd")
        with self.assertRaises(ValueError):
            probe.checked_bytes(f, key, 3)
        link = self.root / "link"
        link.symlink_to(f)
        with self.assertRaises(ValueError):
            probe.checked_bytes(link, hashlib.sha256(b"abd").hexdigest(), 3)

    def test_design_limits(self):
        self.assertEqual(idea.validate(self.spec), self.spec)
        for bad in [
            dict(supported=1),
            dict(channels=["green"] * 5),
            dict(channels=[]),
            dict(channels=["cpu"]),
            dict(shell="echo"),
            dict(supply="12V"),
            dict(wall_mm=True),
            dict(width_mm=91),
        ]:
            with self.assertRaises(ValueError):
                idea.validate(dict(self.spec, **bad))

    def test_model_never_runs_after_denial(self):
        with patch.object(idea, "checked", return_value=0), patch.object(
            idea, "infer"
        ) as model:
            with self.assertRaises(PermissionError):
                idea.workflow(
                    dict(task="Idea", idea="An LED"), self.root, lambda _: None
                )
            model.assert_not_called()

    def test_voltage_mismatch_blocks_output(self):
        for prompt in ("12V indicator", "5 V LED"):
            with patch.object(
                idea, "checked", side_effect=[0, 0, 1, 1, 1]
            ), patch.object(idea, "infer", return_value=self.spec):
                with self.assertRaisesRegex(ValueError, "voltage"):
                    idea.workflow(
                        dict(task="Idea", idea=prompt), self.root, lambda _: None
                    )
            self.assertFalse((self.root / "product.zip").exists())
