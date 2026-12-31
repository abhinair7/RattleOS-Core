"""The pace of a talk: it answers a whole sentence at once, waits in the middle of one, and begins to speak with the first sentence."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

PAGE = Path(__file__).resolve().parents[1] / "launcher/page/pace.js"


@unittest.skipUnless(shutil.which("node"), "needs node")
class Pace(unittest.TestCase):
    def run_js(self, call, cases):
        code = PAGE.read_text() + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(c => {call})));"
        return json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=True, timeout=20).stdout)

    def test_a_whole_sentence_is_answered_at_once(self):
        whole = ["What should I do first?", "Has Brandt paid", "Book the fitter for Wednesday", "Stop.", "The press is loud."]
        self.assertTrue(all(ms <= 500 for ms in self.run_js("patience(c)", whole)))
        self.assertEqual(self.run_js("patience(c, true)", ["Yes, please.", "No", "Go ahead"]), [250] * 3)

    def test_nobody_is_cut_off_in_the_middle(self):
        going = ["Should we order more hubs and", "Send forty hubs to", "We have a problem with the order,", "Show me the invoice", "Um", ""]
        self.assertTrue(all(ms >= 1300 for ms in self.run_js("patience(c)", going)))

    def test_it_speaks_whole_sentences_only(self):
        cases = {"I think so. The reas": "I think so. ", "It costs 8.40 today and": "", "Dr. Lee called. She": "Dr. Lee called. ", "1. Order hubs. 2. Wri": "1. Order hubs. ", "None yet": ""}
        self.assertEqual(self.run_js("c.slice(0, sayable(c))", list(cases)), list(cases.values()))


if __name__ == "__main__":
    unittest.main()
