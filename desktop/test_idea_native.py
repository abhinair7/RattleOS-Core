"""Offline hardware integration tests on the provisioned Mac. No inference or network."""

import json, tempfile, unittest
from pathlib import Path
from desktop.circuit import design, housing
from desktop.idea import drc, fit


class NativeHardware(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.job = Path(tmp.name).resolve()

    def board(self, rows, width, wall):
        return design(
            dict(channels=rows, width_mm=width, wall_mm=wall, supply="3.3V"), self.job
        )

    def test_short_is_rejected(self):
        self.board(["red"], 40, 2)
        path = self.job / "product.kicad_pcb"
        source = path.read_text().rstrip()
        path.write_text(
            source[:-1]
            + '(segment (start 6 8.73) (end 6 11.27) (width 0.5) (layer "F.Cu") (net 1)))'
        )
        with self.assertRaisesRegex(ValueError, "KiCad blocked"):
            drc(self.job)
        self.assertIn(
            "shorting_items",
            {
                i["type"]
                for i in json.loads((self.job / "drc.json").read_text())["violations"]
            },
        )

    def test_blocked_window(self):
        layout = self.board(["red", "temperature"], 50, 2)
        housing(layout, self.job)
        x, y = layout["ports"][0]
        layout["lid"].append(
            [x - 4, layout["Y"] - y - 4, 0, x + 4, layout["Y"] - y + 4, 2]
        )
        from desktop.indicator import geometry

        geometry(layout["lid"], self.job / "lid.stl")
        (self.job / "layout.json").write_text(json.dumps(layout))
        with self.assertRaisesRegex(ValueError, "Lid access"):
            fit(self.job)

    def test_four_channels(self):
        layout = self.board(["red", "green", "temperature", "light"], 90, 3)
        housing(layout, self.job)
        self.assertEqual(drc(self.job), 0)
        self.assertEqual(fit(self.job)["windows"], 4)

    def test_compact(self):
        layout = self.board(["amber"], 40, 2)
        housing(layout, self.job)
        self.assertEqual(drc(self.job), 0)
        self.assertEqual(fit(self.job)["parts"], 3)
