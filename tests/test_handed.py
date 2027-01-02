"""The tiles on a person's screen: whoever looks after IT chooses them, and a tile opens nothing."""

from pathlib import Path
import re
import tempfile
import unittest

from launcher import handed, people
from launcher.desk import Desk
from launcher.ontology import THINGS
from tests.test_desk import Policy


PAGE = Path(__file__).resolve().parents[1] / "launcher/page"


class Tiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.addCleanup(self.desk.close)
        self.desk.start({"name": "Sample", "sample": True})
        self.people = self.desk.door.people
        self.ben, self.ana = (self.people.give({"name": n, "role": r, "may": m})["id"] for n, r, m in (("Ben Ito", "IT manager", ["holiday"]), ("Ana Reyes", "Sales", ["customer", "order"])))

    def say(self, who, text):
        return self.people.ask(who, text)

    def names(self, who):
        return [t["name"] for t in self.people.start(who)["tiles"]]

    def test_the_first_apps_follow_what_somebody_sees(self):
        self.assertEqual((self.names(self.ana), self.names(self.ben)), (["Sales", "Calls"], ["IT"]))
        self.assertEqual([r["name"] for r in self.people.start(self.ana)["tiles"][0]["rows"]], ["Open orders", "Best customers"])

    def test_every_row_is_answered_with_exactly_what_it_names(self):
        """Somebody who sees only what a row names gets the answer that somebody who sees everything gets. Less would be half an answer."""
        everything = self.people.give({"name": "Everything", "role": "x", "may": [k for k in THINGS if k != "documents"], "does": []})["id"]
        for i, (app, *_, rows) in enumerate(handed.APPS):
            for j, (says, ask, needs) in enumerate(rows):
                who = self.ben if needs == "lets" else self.people.give({"name": f"Row {i} {j}", "role": "x", "may": needs.split(), "does": []})["id"]
                got = self.say(who, ask)
                self.assertFalse(got.get("refused"), (app, says))
                self.assertNotIn(got["say"], ("I don’t know that.", "I don’t know this yet."), (app, says))
                if needs != "lets":
                    self.assertEqual(got["say"], self.say(everything, ask)["say"], (app, says))

    def test_half_the_records_is_no_answer(self):
        """Who sees the invoices and not the orders can't be told what each customer owes, and isn't told that nobody owes anything."""
        half = self.people.give({"name": "Half", "role": "x", "may": ["invoice", "customer"], "does": []})["id"]
        self.assertTrue(self.say(half, "Who owes us money?").get("refused"))
        self.assertFalse(self.say(half, "How many invoices are unpaid?").get("refused"))

    def test_pay_is_not_told_with_a_question_about_leave(self):
        hr = self.people.give({"name": "Hana", "role": "x", "may": ["person", "leave"], "does": []})["id"]
        team = self.say(hr, "Who works here?")["rows"]
        for ask in (f"What does {team[0][0]} earn?", f"Who is off next week and what does {team[0][0]} earn?", "When is the next payday?"):
            self.assertNotIn("$", str(self.say(hr, ask)), ask)

    def test_no_row_that_a_job_is_shown_is_refused(self):
        for i, (_, may, _) in enumerate(people.ROLES):
            one = self.people.give({"name": f"Person {i}", "role": "Colleague", "may": list(may), "does": []})["id"]
            for tile in self.people.start(one)["tiles"]:
                for row in tile["rows"]:
                    self.assertFalse(self.say(one, row["ask"]).get("refused"), (sorted(may), tile["name"], row["name"]))

    def test_it_chooses_them_after_a_yes(self):
        a = self.say(self.ben, "Give Ana a tile called Morning that asks how many open orders are there, then who are our best customers")
        self.assertEqual(a["say"], "Ana Reyes would get a tile called Morning.")
        self.assertEqual(self.names(self.ana), ["Sales", "Calls"])  # Not before the yes.
        self.assertIn("has the Morning tile now", self.say(self.ben, "yes")["say"])
        tile = self.people.start(self.ana)["tiles"][-1]
        self.assertEqual((tile["name"], tile["asks"], tile["path"]), ("Morning", ["How many open orders are there", "Who are our best customers"], handed.FLOW[2]))
        for step in tile["asks"]:
            self.assertFalse(self.say(self.ana, step).get("refused"), step)
        self.assertEqual(self.say(self.ben, "Give Ana the Supply chain app")["say"], "Ana Reyes would get the Supply chain app.")
        self.say(self.ben, "yes")
        self.assertEqual(self.names(self.ana), ["Sales", "Calls", "Morning"])  # Nothing in it is hers to see yet, so it isn't drawn.
        self.say(self.ben, "Ana may see products")
        self.say(self.ben, "yes")
        self.say(self.ben, "Ana may see materials")
        self.say(self.ben, "yes")
        self.assertEqual(self.names(self.ana), ["Sales", "Calls", "Morning", "Supply chain"])
        self.say(self.ben, "Take the Sales app from Ana")
        self.say(self.ben, "yes")
        self.assertEqual(self.names(self.ana), ["Calls", "Morning", "Supply chain"])
        self.assertIn("Morning", str(self.say(self.ben, "What tiles does Ana have?")["rows"]))

    def test_a_tile_opens_nothing(self):
        a = self.say(self.ben, "Give Ana a tile called Cash that asks who owes us money")
        self.assertIn("can’t see invoices", a["more"])
        self.say(self.ben, "yes")
        self.assertTrue(self.say(self.ana, self.people.start(self.ana)["tiles"][-1]["asks"][0])["refused"])

    def test_no_function_stands_twice_on_their_page(self):
        """Its scripts share one room, so a second function of the same name takes the place of the first without a word."""
        scripts = (PAGE / "light.js", PAGE / "reply.js", PAGE / "pace.js", PAGE.parent / "person/person.js")
        names = [n for f in scripts for n in re.findall(r"(?m)^(?:async )?function\*? +([A-Za-z_$][\w$]*)", f.read_text())]
        self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [])

    def test_nobody_else_chooses(self):
        a = self.say(self.ana, "Give Ana the Finance app")
        self.assertNotIn("act", a)
        self.assertEqual(self.names(self.ana), ["Sales", "Calls"])

    def test_it_sets_up_somebody_new_who_gets_only_the_usual(self):
        a = self.say(self.ben, "Set up Kim Lee as accountant")
        self.assertEqual(a["say"], "Kim Lee would get their own Mello as accountant.")
        self.assertIsNone(next((p for p in self.people.load() if p["name"] == "Kim Lee"), None))
        done = self.say(self.ben, "yes")
        self.assertEqual(done["say"], "Kim Lee is set up.")
        self.assertNotIn("http", str(done))  # Whoever set them up gets no way in.
        door = self.desk.door
        self.assertEqual((door.links, door.passes()), ({}, {}))
        kim = next(p for p in self.people.load() if p["name"] == "Kim Lee")
        self.assertFalse(set(kim["may"]) & {"payroll", "person", "leave", "documents"})
        self.assertFalse(kim["lets"])
        self.assertIn("Kim Lee is set up.", (self.desk.home / "rights.jsonl").read_text())
        at = door.knock({"name": "Kim Lee"})  # They come in like anyone: the owner sees the number and says yes.
        self.assertEqual(door.let({"id": door.outside()[0]["id"], "yes": True, "number": at["number"]}), {"name": "Kim Lee"})
        self.assertEqual(door.who(door.knock({"wait": at["wait"]})["key"]), kim["id"])

    def test_a_tap_on_a_tile_never_says_yes(self):
        """IT writes the steps of a tile. A step that reads "yes" must not confirm what this person hasn't answered."""
        key = self.desk.door.key(self.ben)
        self.say(self.ben, "Ana may see products")
        self.desk.door.answer("/ask", {"text": "yes", "tile": True}, key)
        self.assertNotIn("product", self.people.may(self.people.one(self.ana)))
        self.say(self.ben, "Ana may see products")
        self.desk.door.answer("/ask", {"text": "yes"}, key)  # Their own word does.
        self.assertIn("product", self.people.may(self.people.one(self.ana)))

    def test_it_makes_nobody_who_decides_and_nobody_else_sets_up(self):
        self.assertEqual(self.say(self.ben, "Set up Kim as IT manager")["say"], "Only the owner says who decides about access.")
        self.assertNotIn("act", self.say(self.ana, "Set up Kim as accountant"))
        self.assertIn("has their own Mello already", self.say(self.ben, "Set up Ana Reyes as accountant")["say"])


if __name__ == "__main__":
    unittest.main()
