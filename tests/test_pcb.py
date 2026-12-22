"""Circuit boards: from a wish to files, with the kernel's own answer."""

import base64
import copy
import csv
import io
import unittest
import zipfile

from launcher import pcb
from launcher.bases import ENGINE
from launcher.policy import HOST, Policy


@unittest.skipUnless(ENGINE.is_file() and HOST.is_file(), "needs make engine and make host")
class Boards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board = pcb.design(Policy(True), {"temperature": 1, "bus": True, "lamps": 1}, 1, 3000)

    def test_a_board_holds_up(self):
        said = self.board
        self.assertEqual((said["kernel"]["said"], said["check"]["wrong"]), (1, []), said["kernel"])
        self.assertTrue(all(p["held"] for p in said["kernel"]["parts"]))

    def test_the_same_wish_gives_the_same_board(self):
        again = pcb.design(Policy(True), {"temperature": 1, "bus": True, "lamps": 1}, 1, 3000)
        self.assertEqual(again["files"], self.board["files"])

    def test_the_kernel_refuses_each_kind_of_fault(self):
        def broken(change):
            said = copy.deepcopy({k: self.board[k] for k in ("check", "trial", "nets")})
            change(said)
            return pcb.judge(Policy(True), said)

        def hot(said):
            next(x for x in said["trial"]["limits"] if x["what"] == "Heat of the converter")["high"] = 126.0
        for part, change in enumerate((lambda s: s["check"]["wrong"].append("a pin is open"), lambda s: s["check"].update(nearest=0.19), lambda s: s["trial"].update(good=2990), hot)):
            ruled = broken(change)
            self.assertEqual(ruled["said"], 0, part)
            self.assertEqual([p["held"] for p in ruled["parts"]], [i != part for i in range(4)])

    def test_the_files_are_whole(self):
        files = self.board["files"]
        for name in ("top.gtl", "bottom.gbl", "top-mask.gts", "bottom-mask.gbs", "top-paste.gtp", "top-print.gto", "outline.gm1"):
            self.assertTrue(files[name].endswith("M02*\n"), name)
            self.assertIn("%FSLAX46Y46*%", files[name])
        made = files["board.kicad_pcb"]
        self.assertEqual(made.count("("), made.count(")"))
        self.assertEqual(made.count("(segment "), len(self.board["tracks"]))
        rows = list(csv.DictReader(io.StringIO(files["parts.csv"])))
        self.assertEqual(sum(int(r["Quantity"]) for r in rows), sum(p["package"] != "3.2 mm hole" for p in self.board["parts"]))
        drilled = sum(1 for line in files["holes.drl"].splitlines() if line.startswith("X"))
        self.assertEqual(drilled, len(self.board["vias"]) + sum(p[4] > 0 for p in self.board["pads"]))

    def test_a_wish_that_makes_no_sense_is_refused(self):
        for wish in ({}, {"lamps": 99}, {"lamps": 1, "volts": 230}, {"wifi": 1}, {"lamps": -1}, None):
            with self.assertRaises(ValueError):
                pcb.design(Policy(True), wish)

    def test_what_the_words_ask_for_and_the_wish_lacks_is_said(self):
        none = {**dict.fromkeys(pcb.BLOCKS, 0), "bus": False}
        self.assertEqual(pcb.doubts("See if the room gets too hot, and tell our PLC", none), ["temperature", "bus"])
        self.assertEqual(pcb.doubts("See if the room gets too hot, and tell our PLC", {**none, "temperature": 1, "bus": True}), [])

    def test_words_are_read_by_rules_without_any_model(self):
        wish = lambda text: {k: v for k, v in pcb.plain(text)["wish"].items() if v}  # noqa: E731
        self.assertEqual(wish("Measure the temperature at two spots, send it to our PLC over Modbus, and show with a light that it runs."), {"temperature": 2, "lamps": 1, "bus": True, "ambient": 50})
        self.assertEqual(wish("Read 3 pressure transmitters (4-20 mA) and two limit switches, RS-485 to the PLC, hall up to 60 °C"), {"loops": 3, "inputs": 2, "bus": True, "ambient": 60})
        self.assertEqual(wish("I want six 24 V inputs, a status light and Modbus. It sits in air of 45 degrees."), {"inputs": 6, "lamps": 1, "bus": True, "ambient": 45})
        self.assertEqual(pcb.plain("Drive a stepper motor over wifi")["missing"], ["Wi-Fi", "a motor driver"])
        self.assertEqual(wish("Two limit switches and two proximity sensors"), {"inputs": 4, "ambient": 50})
        self.assertEqual(wish("Two status LEDs"), {"lamps": 2, "ambient": 50})
        self.assertEqual(wish("One pressure sensor. No status lamps or Modbus"), {"loops": 1, "ambient": 50})
        self.assertEqual(wish("No temperature sensors, lamps or Modbus, but two limit switches"), {"inputs": 2, "ambient": 50})
        self.assertEqual(wish("No lamps, two limit switches"), {"inputs": 2, "ambient": 50})
        self.assertEqual(wish("No more than two lamps, and it doesn't need a PLC"), {"lamps": 2, "ambient": 50})
        self.assertEqual(pcb.plain("Three lamps without wifi")["missing"], [])
        many = pcb.plain("Eight 24 V inputs")
        self.assertEqual((many["wish"]["inputs"], many["over"]), (6, {"inputs": 8}))
        self.assertEqual(pcb.words(None, {"words": "four temperature sensors"})["wish"]["temperature"], 4)  # It asks nothing of the desktop, so no model runs.

    def test_a_zip_holds_only_plain_names(self):
        said = pcb.packed("Hot / cold", self.board["files"])
        self.assertEqual(said["name"], "hot-cold")
        self.assertEqual(set(zipfile.ZipFile(io.BytesIO(base64.b64decode(said["zip"]))).namelist()), set(self.board["files"]))
        for name in ("../x.gtl", "/etc/passwd", "a/b.gtl"):
            with self.assertRaises(ValueError):
                pcb.packed("x", {name: "x"})


if __name__ == "__main__":
    unittest.main()
