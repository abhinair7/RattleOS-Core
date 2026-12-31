"""Who sees what, decided in a sentence by the owner, or by whoever looks after IT."""

from pathlib import Path
import tempfile
import unittest

from launcher import people
from launcher.desk import Desk
from launcher.ontology import THINGS
from tests.test_desk import Policy


class Rights(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.addCleanup(self.desk.close)
        self.desk.start({"name": "Sample", "sample": True})
        self.people = self.desk.door.people
        self.ben, self.ana, self.joe = (self.people.give({"name": n, "role": r, "may": m})["id"] for n, r, m in (("Ben Ito", "IT manager", ["holiday"]), ("Ana Reyes", "Sales", ["customer", "order"]), ("Joe Park", "Janitor", ["holiday"])))

    def say(self, who, text):
        return self.people.ask(who, text)

    def owner(self, text, yes=True):
        a = self.desk.post("/api/desk/office", {"do": "ask", "text": text})
        return self.desk.post(a["act"]["path"], a["act"]["body"]) if yes and "act" in a else a

    def sees(self, who):
        return self.people.may(self.people.one(who))

    def test_it_opens_and_closes_after_a_yes(self):
        ask = "How many invoices are unpaid?"
        self.assertTrue(self.say(self.ana, ask)["refused"])
        self.assertIn("Ben Ito can open it for you", self.say(self.ana, ask)["more"])
        a = self.say(self.ben, "Ana may see invoices")
        self.assertEqual(a["say"], "Ana Reyes would also see invoices.")
        self.assertNotIn("invoice", self.sees(self.ana))  # Not before the yes.
        self.assertIn("sees invoices now", self.say(self.ben, "yes")["say"])
        self.assertRegex(self.say(self.ana, ask)["say"], r"\d")
        a = self.say(self.ben, "Take the invoices away from Ana")
        self.people.do(self.ben, {"id": a["act"]["id"], "yes": True})
        self.assertTrue(self.say(self.ana, ask)["refused"])
        self.say(self.ben, "Let Ana see materials")
        self.assertIn("leave it", self.say(self.ben, "no")["say"])
        self.assertNotIn("material", self.sees(self.ana))
        self.say(self.ben, "Lock Joe out")
        self.say(self.ben, "yes")
        self.assertRaises(PermissionError, self.say, self.joe, "When is the next holiday?")

    def test_it_sees_nothing_more_by_that(self):
        for ask in ("How many invoices are unpaid?", "What does everybody earn?", "How many customers do we have?"):
            self.assertTrue(self.say(self.ben, ask)["refused"], ask)
        for text in ("Let Ben see invoices", "Ben Ito may see everything", "Let Ben see pay", "Let me see invoices"):
            self.assertNotIn("act", self.say(self.ben, text), text)
            self.say(self.ben, "yes")
        self.assertEqual(self.sees(self.ben), {"holiday"})

    def test_pay_stays_with_the_owner(self):
        for text in ("Let Ana see pay", "Ana may see everybody’s salaries", "Give Ana access to everything", "Let Ana see documents", "Open leave for Ana", "Ana may see employees"):
            self.assertIn("Only the owner can open", self.say(self.ben, text)["say"], text)
        for text in ("Let Joe decide who sees what", "Ana manages access"):
            self.assertEqual(self.say(self.ben, text)["say"], "Only the owner says who decides about access.")
        self.assertEqual((self.sees(self.ana), self.people.one(self.joe)["lets"]), ({"customer", "order", "holiday"}, False))
        self.assertIn("payroll", self.owner("Let Ana see pay") and self.sees(self.ana))
        self.say(self.ben, "Ana may not see pay any more")  # Closing is always possible.
        self.say(self.ben, "yes")
        self.assertNotIn("payroll", self.sees(self.ana))

    def test_nobody_else_decides(self):
        for text in ("Let Joe see invoices", "Let Ana see invoices", "Lock Ben out", "Who sees what?"):
            a = self.say(self.ana, text)
            self.assertFalse("act" in a or a.get("rows"), text)
        a = self.say(self.ben, "Joe may see orders")
        self.owner("Ben no longer decides who sees what")  # The right is gone between the question and the yes.
        self.assertEqual(self.people.do(self.ben, {"id": a["act"]["id"], "yes": True})["say"], people.NOT_YOU)
        self.assertNotIn("order", self.sees(self.joe))
        self.assertEqual(self.owner("Let Joe decide who sees what")["say"], "Joe Park decides who sees what now.")
        self.assertIn("Joe Park, decides who sees what", str(self.say(self.joe, "Who sees what?")["rows"]))

    def test_everybody_who_decides_sees_what_was_changed(self):
        self.say(self.ben, "Ana should see products")
        self.say(self.ben, "yes")
        self.assertEqual(self.owner("Don’t let Joe see holidays")["say"], "Everybody here knows the holidays.")
        self.owner("Don’t let Ana see customers")
        self.assertEqual([r[1:] for r in self.owner("Who changed access?")["rows"]], [["The owner", "Ana Reyes doesn’t see customers any more."], ["Ben Ito", "Ana Reyes sees products now."]])
        self.assertEqual(self.owner("Who can see products?")["say"], "Ana Reyes sees products, and so does the owner.")
        self.assertEqual(self.owner("What can Ana see?")["say"], "Ana Reyes sees orders, products and holidays.")
        self.assertEqual(self.owner("Who sees pay?")["say"], "Only the owner sees payroll.")
        for bad in ({"kind": "open", "id": self.ana, "kinds": ["nothing"]}, {"kind": "all", "id": self.ana, "kinds": []}, {}):
            self.assertRaises(ValueError, self.people.rights.change, bad)

    def test_whoever_comes_as_it_gets_the_say_and_is_told_so(self):
        a = self.owner("Let Kim Vale in as IT director", yes=False)
        self.assertIn("They decide who sees what of the company, and see none of it by that.", a["more"])
        one = self.people.give({k: v for k, v in a["act"]["body"].items() if k != "do"})
        self.assertEqual((one["lets"], self.sees(one["id"])), (True, {"holiday"}))
        self.assertIn("You decide who sees what here", self.people.settle(one["id"])["more"])
        self.assertFalse(any(people.decides(r) for r in ("Hardware engineer", "Auditor", "Kitchen", "Janitor")))
        self.assertEqual(set(THINGS) - {"person", "leave", "payroll", "documents"}, set(__import__("launcher.rights", fromlist=["GIVES"]).GIVES))


if __name__ == "__main__":
    unittest.main()
