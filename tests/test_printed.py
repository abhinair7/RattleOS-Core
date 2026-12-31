"""A board from one sentence: what was said is on it, what doesn't fit goes on a second one, and what isn't there is said."""
import base64
import io
from pathlib import Path
import unittest
import zipfile

from launcher import pcb, printed
from tests.test_desk import Policy


class Boards(unittest.TestCase):
    def test_numbers_belong_to_what_they_count(self):
        for text, k, n in (("Design a board that reads two pressure sensors with 4 to 20 mA and has a lamp", "loops", 2), ("Design a small circuit board with one temperature sensor and another one", "temperature", 1),
                           ("I need a pcb for five limit switches and a lamp", "inputs", 5), ("I need a pcb for five limit switches and a lamp", "lamps", 1)):
            self.assertEqual(pcb.plain(text)["wish"][k], n, text)

    def test_one_board_with_its_files(self):
        said = printed.answer(Policy(True), "Design a board that reads two pressure sensors with 4 to 20 mA and has wifi")
        self.assertEqual(said["say"], "Your board is ready to order.")
        self.assertIn("left out Wi-Fi", said["more"])
        self.assertIn("Nobody has built this one yet", said["more"])
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(said["file"]["zip"]))) as z:
            self.assertTrue({"board.kicad_pcb", "top.gtl", "holes.drl", "parts.csv"} <= set(z.namelist()))

    def test_what_does_not_fit_on_one_goes_on_several(self):
        said = printed.answer(Policy(True), "Design a circuit board with 7 limit switches and 2 lamps")
        self.assertTrue(said["say"].startswith("That needs 2 boards"), said["say"])
        self.assertIn(("Does", "7 × 24 V input and 2 × lamp"), said["rows"])
        for n in range(1, 5):
            wish = {"temperature": 4, "loops": 5, "inputs": 10, "lamps": 4, "bus": False, "ambient": 50}
            self.assertEqual({k: sum(p[k] for p in printed.shares(wish, n)) for k in pcb.BLOCKS}, {k: wish[k] for k in pcb.BLOCKS})
        self.assertIn("more than 4 boards", printed.answer(Policy(True), "Design a pcb with 90 limit switches")["say"])

    def test_other_boards_are_left_alone(self):
        for text in ("I need the board meeting notes", "Create a report for the board", "Who is on the board?", "Design a poster"):
            self.assertIsNone(printed.answer(Policy(True), text), text)
        self.assertEqual(printed.answer(Policy(True), "Design a circuit board")["say"], "What should it read or show?")


if __name__ == "__main__":
    unittest.main()
