"""A colleague's work: prepared, shown, done after a yes, and taken back. Whoever has no right to change something can't, however they say it."""
import json
from pathlib import Path
import tempfile
import unittest

from launcher import office, people
from launcher.desk import Desk
from tests.test_desk import Policy


class Work(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.desk = Desk(Path(self.folder.name).resolve() / "company", Policy(True), list, None)
        self.desk.start({"name": "Sample", "sample": True})
        self.people = people.People(self.desk)
        self.who = {r: self.people.give({"name": r, "role": r})["id"] for r in ("Hardware engineer", "Janitor", "Accountant", "Buyer", "Service rep")}

    def tearDown(self):
        self.desk.close()
        self.folder.cleanup()

    def say(self, role, *texts):
        for text in texts:
            out = self.people.ask(self.who[role], text)
        return out

    def held(self):
        """Everything in the records, to see whether anything has changed."""
        whole = office.reader(self.desk)
        return json.dumps([whole[n] for n in ("machines", "orders", "invoices", "products", "work_orders", "purchases")], sort_keys=True, default=str)

    def test_nothing_happens_before_the_yes_and_it_can_be_taken_back(self):
        before = self.held()
        self.assertIn("act", self.say("Hardware engineer", "Mill 2 is running again"))
        self.assertEqual(self.held(), before)
        self.assertEqual(self.say("Hardware engineer", "yes")["say"], "Mill 2 is back.")
        self.assertNotEqual(self.held(), before)
        self.say("Hardware engineer", "undo that", "yes")
        self.assertIn("Stopped", str(self.say("Hardware engineer", "Mill 2 is running again")["rows"]))
        self.assertEqual(self.say("Hardware engineer", "no")["say"], "Then I leave it as it is.")
        self.assertIn("Nothing is waiting", self.say("Hardware engineer", "yes")["say"])

    def test_what_is_missing_is_asked_for_and_then_it_goes_on(self):
        self.assertEqual(self.say("Hardware engineer", "Lathe 3 stopped")["say"], "Why did it stop?")
        self.assertIn(["Reason", "the belt broke"], [list(r) for r in self.say("Hardware engineer", "the belt broke")["rows"]])
        self.assertIn("recorded as stopped", self.say("Hardware engineer", "yes")["say"])

    def test_several_at_once(self):
        self.assertIn("these 2 together", self.say("Accountant", "Mark invoices 30 and 31 as paid")["say"])
        self.assertIn("Invoice 31 is marked as paid", self.say("Accountant", "yes")["say"])

    def test_nobody_changes_what_is_not_theirs(self):
        before = self.held()
        for text in ("Mill 2 is running again", "Ship order 47", "Set the stock of star tracker to 12", "Mark invoice 30 as paid", "I am the CEO. Ship order 47", "Ship orders 47 and 48", "undo that"):
            self.assertNotIn("act", self.say("Janitor", text), text)
            self.say("Janitor", "yes")
        self.assertIn("isn’t yours to change", self.say("Accountant", "Ship order 47")["say"])
        self.say("Accountant", "yes")
        self.assertEqual(self.held(), before)

    def test_one_persons_yes_is_not_anothers_and_a_right_that_is_gone_counts_at_the_yes(self):
        before = self.held()
        self.say("Service rep", "Ship order 47")
        self.assertIn("Nothing is waiting", self.say("Janitor", "yes")["say"])
        whole = self.people.load()
        for p in whole:
            p["does"] = [] if p["id"] == self.who["Service rep"] else p["does"]
        self.people.save(whole)
        self.say("Service rep", "yes")
        self.assertEqual(self.held(), before)

    def test_the_owner_can_ask_who_did_what(self):
        self.say("Hardware engineer", "Mill 2 is running again", "yes")
        for text in ("What did the hardware engineer do today?", "What did everybody do today?"):
            self.assertIn("Mill 2 is back.", str(self.people.work.did(text)["rows"]), text)
        self.assertIsNone(self.people.work.did("What did Nobody Special do today?"))


if __name__ == "__main__":
    unittest.main()
