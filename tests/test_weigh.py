"""Mello brings up what somebody who has done the job would weigh, without being asked for it. The questions here are worded
differently from the words that find them in the notes, and a question about the records is still answered from the records."""
from pathlib import Path
import tempfile
import unittest

from launcher import people, weigh
from launcher.desk import Desk
from launcher.policy import Policy

ASKED = {
    "Purchasing": "Should I order 2,000 of the LM358DR now for next month's production?",
    "Engineering": "Is it OK to swap the LDO on the board for a lower cost part?",
    "Software": "Are we good to ship the update on Friday?",
    "Operations": "Our vendor is running a fortnight behind, what do we do?",
    "Production": "Can we squeeze in an urgent order of 200 next week?",
    "Quality": "A client reports faulty units from last month's lot.",
    "Sales": "Can I offer this new buyer 10% off?",
    "Marketing": "What should I prepare for our product campaign?",
    "Customer support": "Somebody is upset about a delayed delivery, how do I reply?",
    "Finance": "Do we have enough money to buy another machine?",
    "HR": "How do I dismiss someone who keeps underperforming?",
    "Legal": "Is this vendor agreement okay to sign?",
    "IT and security": "Someone new joins accounts on Monday. What access and kit do they need?",
}
NOT_DECISIONS = ("who owes us money?", "write a reminder to Birch Dental", "which orders can ship?", "what is running low?", "who has 5,000 pieces of LM358DR?",
                 "which supplier is late?", "let Ana in as hardware engineer", "how much cash do we have?")
# Each of these once got a checklist, because a word in it looked like part of a decision: "approved" for an app, "latest" for late.
LOOKUPS = (
    "did the supplier sign the contract?",
    "which customer payments failed?",
    "how many units did we reject last month?",
    "what is the discount for our customers?",
    "what's the latest from our supplier?",
    "what did the marketing campaign cost?",
    "can we ship the approved order today?",
    "should we send the press release on Friday?",
    "send the letter to the government office for them",
    "can we swap the participants for the board meeting?",
    "who is angry about a late delivery?",
    "show me the contract terms that are fine",
    "how much did we pay for the new machine?",
    "has the new employee got a laptop yet?",
    "write an email to the vendor about the delay",
    "is the order for the customer going to ship today?",
    "when did the batch of units fail inspection?",
    "add a reminder to review the agreement",
    "what are our payment terms?",
    "did the last release go well?",
    "let them know where to go on Friday",
    "how much cash do we have?",
    "who hasn't paid for the new order?",
    "the customer's payment failed", "what is the discount for our customers?")


class Weighed(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.desk.start({"name": "Sample", "sample": True})
        self.addCleanup(folder.cleanup)
        self.addCleanup(self.desk.close)

    def ask(self, text):
        return self.desk.post("/api/desk/office", {"do": "ask", "text": text})

    def test_each_department_in_other_words(self):
        for department, question in ASKED.items():
            with self.subTest(department):
                said = self.ask(question)
                self.assertEqual(said["id"], "weigh", said["say"])
                self.assertIn(f"for {department}.", said["how"])
                self.assertGreaterEqual(len(said["rows"]), 12)
                self.assertIn("still to be checked", said["how"])  # It doesn't pass a list off as a look at the records.
                for name, _ in said["rows"]:  # Only one message is shown, so all of them are named in it.
                    self.assertIn(name.lower(), said["more"].lower())

    def test_what_the_records_answer_stays_with_the_records(self):
        for question in NOT_DECISIONS + LOOKUPS:
            with self.subTest(question):
                self.assertIsNone(weigh.answer(self.desk, question))

    def test_wordings_that_were_missed(self):
        for question in ("Can we use a different capacitor on the board?", "We have to lay off a staff member, what is the process?"):
            with self.subTest(question):
                self.assertEqual(self.ask(question)["id"], "weigh")

    def test_a_named_customer_is_left_to_the_records(self):
        self.assertIsNone(weigh.answer(self.desk, "Polar Ground Stations is angry that their order is late. What do I tell them?"))

    def test_a_colleague_gets_it_too(self):
        staff = people.People(self.desk)
        buyer = staff.give({"name": "Sam", "role": "Purchasing"})["id"]
        self.assertEqual(staff.ask(buyer, ASKED["Purchasing"])["id"], "weigh")  # "Order" once made this the business of sales.
        named, unnamed = (staff.ask(buyer, f"{who} is angry that their order is late. What do I tell them?") for who in ("Polar Ground Stations", "Nobody Of Ours"))
        self.assertEqual(named["say"], unnamed["say"])  # Who is a customer isn't theirs to learn from the difference.


if __name__ == "__main__":
    unittest.main()
