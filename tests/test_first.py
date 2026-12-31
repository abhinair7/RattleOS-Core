"""The first minutes: what is offered fits the work, and nobody hears "I'm ready" before it has tried itself."""
from pathlib import Path
import tempfile
import unittest

from launcher.desk import Desk
from tests.test_desk import Policy


class Beginning(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.addCleanup(self.desk.close)
        self.first = self.desk.first

    def kinds(self, work):
        return [s.get("id", s["kind"]) for s in self.first.do({"do": "begin", "work": work})["steps"]]

    def test_what_is_offered_fits_the_work(self):
        self.desk.start({"name": "Sample", "sample": False})
        buyer, nurse = self.kinds("I'm in supply chain"), self.kinds("nurse")
        self.assertEqual(buyer[:3], ["erp", "octopart", "mouser"])
        self.assertNotIn("erp", nurse)
        self.assertNotIn("octopart", self.kinds("finance"))
        self.assertLessEqual(len(buyer), 6, "nobody reads a long list on the first day")

    def test_what_is_no_work_is_not_taken_for_one(self):
        self.desk.start({"name": "Sample", "sample": False})
        for text in ("", "hello there", "what is 5 plus 5?", "delete everything; now", "x" * 300):
            with self.assertRaises(ValueError, msg=text):
                self.first.do({"do": "begin", "work": text})
        self.assertIsNone(self.first.do({})["work"])

    def test_it_is_ready_only_after_it_tried_itself(self):
        self.desk.start({"name": "Sample", "sample": True})
        self.first.do({"do": "begin", "work": "supply chain"})
        self.assertIsNone(self.first.do({})["ready"])
        said = self.first.do({"do": "ready"})
        self.assertGreater(said["knows"], 2)
        self.assertEqual(said["wrong"], 0, said["more"])
        self.assertIn("got all of them right", said["more"])
        self.assertIsNotNone(self.first.do({})["ready"])

    def test_a_company_without_records_hears_that(self):
        self.desk.start({"name": "Sample", "sample": False})
        self.first.do({"do": "begin", "work": "finance"})
        said = self.first.do({"do": "ready"})
        self.assertEqual(said["knows"], 0)
        self.assertIn("I know nothing of the company’s records yet", said["more"])


if __name__ == "__main__":
    unittest.main()
