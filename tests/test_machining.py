"""Milling programs: checked before a machine runs them, with the kernel's own answer."""

import json
import subprocess
import sys
import unittest

from launcher import machining
from launcher.bases import ENGINE, PROJECT
from launcher.policy import HOST, Policy

CRASH = "T1 M6\nS8000 M3\nG0 X20 Y25 Z5\nG1 Z-4 F200\nG0 X60\nM30"


@unittest.skipUnless(ENGINE.is_file() and HOST.is_file(), "needs make engine and make host")
class Machining(unittest.TestCase):
    def setUp(self):
        self.policy = Policy(True)

    def test_the_sample_holds_up(self):
        said = machining.do(self.policy, {"sample": True})
        self.assertEqual((said["kernel"]["said"], said["wrong"], said["guessed"]), (1, [], []), said["kernel"])
        self.assertTrue(all(p["held"] for p in said["kernel"]["parts"]))

    def test_the_kernel_refuses_a_crash_a_weak_spindle_and_a_long_run(self):
        for more, part in (({"text": CRASH}, 0), ({"power": 500}, 4), ({"longest": 60}, 3)):
            text = more.pop("text", machining.SAMPLE.read_text())
            said = machining.check(self.policy, text, {"block": [0, 0, 120, 80, 25], **more})
            self.assertEqual(said["kernel"]["said"], 0)
            self.assertFalse(said["kernel"]["parts"][part]["held"], more)

    def test_nothing_is_accepted_on_a_guess_or_an_unknown_code(self):
        safe = "T1 M6 (T1 D=10)\nS8000 M3\nG0 X20 Y25 Z30\nG1 Z-4 F200\nG1 X60 F900\nG0 Z30\nM30"
        given = {"block": [0, 0, 120, 80, 25]}
        self.assertEqual(machining.check(self.policy, safe, given)["kernel"]["said"], 1)
        for text, more, part in ((safe, {}, 1), (safe.replace(" (T1 D=10)", ""), given, 1), (safe.replace("M3\n", "M3\nG65 P9010\n"), given, 0), (safe.replace("G0 X20", "/G0 X20"), given, 0)):
            said = machining.check(self.policy, text, more)
            self.assertEqual(said["kernel"]["said"], 0)
            self.assertFalse(said["kernel"]["parts"][part]["held"], said["kernel"])

    def test_what_makes_no_sense_is_refused(self):
        for body in ({"text": ""}, {"text": "hello"}, {"text": CRASH, "metal": "cheese"}, {"text": CRASH, "block": [1, 2]}, {"text": CRASH, "power": "much"}):
            with self.assertRaises(ValueError):
                machining.do(self.policy, body)

    def test_the_terminal_says_the_same_and_fails_a_build(self):
        for text, code in ((machining.SAMPLE.read_text(), 0), (CRASH, 1)):
            done = subprocess.run([sys.executable, str(PROJECT / "rattleos"), "cut", "/dev/stdin", "--json", "--block", "0", "0", "120", "80", "25"], input=text, capture_output=True, text=True, timeout=60)
            self.assertEqual((done.returncode, json.loads(done.stdout)["kernel"]["said"]), (code, 1 - code), done.stderr)


if __name__ == "__main__":
    unittest.main()
