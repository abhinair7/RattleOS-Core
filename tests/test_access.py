from contextlib import closing
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

from launcher import access, gateway, office
from launcher.desk import Desk
from launcher.policy import Policy

NAMES = ["Dev Shah", "Grace Lin", "Noor Haddad", "Tom Becker"]


class Words(unittest.TestCase):
    def test_what_is_asked_of_whom(self):
        for text, want in (("Give Tom Becker access to accounting so he can check invoices", ("give", "Tom Becker", "Accounting")),
                           ("can you get Tom out of the CRM by taking away his access?", ("take", "Tom Becker", "CRM")),
                           ("Dev Shah is leaving the company", ("take", "Dev Shah", None)),
                           ("set up the accounts Dev needs for his job", ("join", "Dev Shah", None)),
                           ("who can get into payroll?", ("who", None, "Payroll")),
                           ("what does Grace have access to", ("what", "Grace Lin", None)),
                           ("which access requests are still pending?", ("waiting", None, None)),
                           ("does Tom Becker have CRM access?", ("what", "Tom Becker", None)),
                           ("hi Noor has full access to the finance system currently", ("what", "Noor Haddad", None)),
                           ("Tom Becker should lose all access to accounting", ("take", "Tom Becker", "Accounting")),
                           ("give Tom Becker the CRM so he can call customers", ("give", "Tom Becker", "CRM"))):
            self.assertEqual(access.read(text, NAMES)[:3], want, text)

    def test_what_is_not_about_access_is_left_alone(self):
        for text in ("add a customer called Blue Fern", "email the people who owe us", "how many drive shafts are in stock", "what can Priya Raman use", "ship order 47", "let Grace in as accountant",
                     "does Tom Becker need to sign the purchasing order?", "Dev Shah is on the shop floor today, let him know", "add Grace Lin to the accounting meeting",
                     "set up a meeting with Noor about payroll", "is Dev Shah leaving early today?", "call Tom before he quits for lunch", "Noor is leaving at 3 for the dentist",
                     "did Tom Becker close the purchasing order?", "email Grace Lin about the accounting close",
                     "what can Tom see?", "don't let Grace see payroll", "who sees payroll?", "let Tom in as accounting lead", "what can Dev Ortiz use"):
            self.assertIsNone(access.read(text, NAMES), text)


class Flow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        apart = mock.patch.object(gateway, "PROFILES", Path(folder.name) / "profiles")
        apart.start()
        self.addCleanup(apart.stop)
        self.desk = Desk(Path(folder.name) / "home", Policy(True), lambda: [], lambda model: None)
        self.desk.start({"name": "Orion", "sample": True})

    def say(self, text):
        a = office.do(self.desk, {"do": "ask", "text": text})
        return f"{a['say']} {a.get('more', '')}".strip()

    def yes(self, told):
        return self.say(re.search(r"approve \d+", told)[0])

    def test_nothing_is_given_before_the_yes_and_a_reason_is_asked_for(self):
        self.assertIn("What is it for", self.say("give Tom Becker access to the CRM"))
        told = self.say("for the supplier follow-ups")
        self.assertIn("when you say so", told)
        self.assertNotIn("Tom Becker", self.say("who has the CRM?"))
        self.assertIn("Done. Tom Becker has CRM.", self.yes(told))
        self.assertIn("Tom Becker", self.say("who has the CRM?"))
        self.assertIn("already has", self.say("give Tom Becker the CRM because he asked"))

    def test_nobody_says_yes_to_their_own_access(self):
        told = self.say("give Grace Lin purchasing because she covers for the buyer")  # Purchasing is hers to say yes to.
        self.assertIn("when you say so", told)
        self.assertIn("own access", told)

    def test_somebody_who_leaves_loses_everything(self):
        told = self.say("Dev Shah is leaving")
        self.assertIn("Shared drive", told)
        self.assertIn("no longer has", self.yes(told))
        self.assertIn("no access", self.say("what does Dev Shah have access to?"))
        with office.staff(self.desk).open() as db:
            db.execute("UPDATE people SET ended='2020-01-01' WHERE name='Dev Shah'")
            db.commit()
        self.assertIn("has left", self.say("give Dev Shah the CRM because of the handover"))

    def test_other_numbers_and_later_talk_are_not_taken_over(self):
        self.say("give Tom Becker access to the CRM")
        self.assertNotIn("CRM", self.say("so how many orders are late?"))
        self.assertNotIn("No request", self.say("approve 999"))

    def test_a_request_that_waits_can_be_seen_and_declined(self):
        told = self.say("Mina Park needs payroll for the commission run")
        self.assertIn("once Noor Haddad says yes", told)
        self.assertIn("1 waiting", self.say("which access requests are pending?"))
        self.assertIn("Declined", self.say("decline " + re.search(r"\d+", told.split("approve ")[1])[0]))
        self.assertIn("Nothing is waiting", self.say("which access requests are pending?"))


if __name__ == "__main__":
    unittest.main()
