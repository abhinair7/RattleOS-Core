"""The company's own rules come before every plan: found in its papers at that moment, compared by amount, and open to a good argument."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from launcher import limits, office
from launcher.desk import Desk
from tests.test_desk import Policy

PAPER = b"""Any purchase above $5,000 requires three written offers and the approval of the managing director.

In an emergency that stops production, one offer is enough.

Customer data must never be sent to anybody outside the company.

Gifts from suppliers must not exceed $50.

New software must be approved by IT before anybody buys it."""


class Limits(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.addCleanup(self.desk.close)
        self.desk.start({"name": "Sample", "sample": True})
        self.desk.documents.add("Rules.txt", BytesIO(PAPER), len(PAPER))

    def say(self, text, before=None):
        return (limits.answer(self.desk, text, before) or {"say": None})["say"]

    def test_yes_no_and_not_yet(self):
        for text, start in (("Should we buy the press for $8,400?", "Not yet"), ("Should we buy the press for $900?", None), ("Should we buy a new press?", "That depends on what it costs"), ("Can I send the customer data to our agency?", "I wouldn’t"),
                            ("Can I accept a gift of $80 from a supplier?", "I wouldn’t"), ("Can I accept a gift of $20 from a supplier?", None), ("Should we buy new software for $300?", "Not yet"), ("Who pays late?", None), ("Should we hire a second welder?", None)):
            said = self.say(text)
            self.assertTrue(said is None if start is None else said and said.startswith(start), (text, said))

    def test_it_quotes_the_paper_and_says_what_it_assumed(self):
        said = limits.answer(self.desk, "Should we buy the press for $8,400?")
        self.assertIn("Rules.txt, page 1: “Any purchase above $5,000", said["more"])
        self.assertIn("At 8,400 you are above the limit of 5,000", said["more"])
        self.assertEqual([r[0] for r in said["rows"][:2]], ["I assume", "I assume"])

    def test_a_good_reason_changes_its_mind_and_a_wish_does_not(self):
        said = self.say("Should we buy the press for $8,400?")
        self.assertTrue(self.say("But the line stands still, it is an emergency", said).startswith("You’re right"))
        said = self.say("Can I send the customer data to our agency?")
        self.assertEqual(self.say("But they need it urgently", said), "I still wouldn’t.")
        self.assertIsNone(self.say("But they need it urgently", "Something else was said."))

    def test_a_rule_counts_as_it_is_today(self):
        self.assertIsNone(self.say("Should we buy the press for $900?"))
        rule = b"Any purchase above $500 must be approved by the managing director."
        self.desk.documents.add("Newer rules.txt", BytesIO(rule), len(rule))
        self.assertTrue(self.say("Should we buy the press for $900?").startswith("Not yet"))

    def test_the_office_asks_the_rules_first(self):
        self.assertTrue(office.do(self.desk, {"do": "ask", "text": "Should we buy the press for $8,400?"})["say"].startswith("Not yet"))


if __name__ == "__main__":
    unittest.main()
