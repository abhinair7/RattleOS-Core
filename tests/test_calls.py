"""Call cards: what is heard on a call brings up that customer's record, and ordinary talk brings up nothing."""

from pathlib import Path
import tempfile
import unittest

from apps import business
from launcher import calls
from launcher.desk import Desk
from launcher.policy import Policy


class Cards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.desk = Desk(Path(cls.folder.name).resolve() / "company", Policy(True), list, None)
        cls.desk.start({"name": "Sample", "sample": True})

    @classmethod
    def tearDownClass(cls):
        cls.desk.close()
        cls.folder.cleanup()

    def person(self, name, role):
        return self.desk.door.people.give({"name": name, "role": role})["id"]

    def heard(self, text):  # A rep whom IT lets see the invoices as well.
        ident = self.desk.door.people.give({"name": "Ana Ruiz", "role": "Customer service", "may": ["customer", "order", "invoice"], "does": []})["id"]
        return self.desk.door.people.call(ident, text)["card"]

    def test_only_the_teams_that_take_calls_get_the_cards(self):
        for role in ("Customer service", "Sales", "Customer support representative", "Account manager"):
            with self.subTest(role):
                ident = self.person("Nia Cole", role)
                self.assertIn("Calls", [t["name"] for t in self.desk.door.people.start(ident)["tiles"]])
        for role in ("Finance director", "IT support", "Mechanical engineer", "Production operator"):
            with self.subTest(role):
                ident = self.person("Omar Said", role)
                self.assertNotIn("Calls", [t["name"] for t in self.desk.door.people.start(ident)["tiles"]])
                with self.assertRaisesRegex(ValueError, "take customer calls"):
                    self.desk.door.people.call(ident, "this is Polar Ground Stations")

    def test_it_hands_them_to_somebody_else_by_saying_so(self):
        ident = self.person("Grace Lin", "Finance director")
        boss = self.person("Ben Ito", "IT manager")
        self.desk.door.people.ask(boss, "Give Grace the Calls app")
        self.desk.door.people.ask(boss, "yes")
        self.assertEqual(self.desk.door.people.call(ident, "this is Polar Ground Stations")["card"]["who"], "Polar Ground Stations")

    def test_who_is_named_or_numbered_comes_up(self):
        for text, who in (("Hi, this is Lena calling from Polar Ground Stations", "Polar Ground Stations"), ("I'm with Meridian, about our parts", "Meridian Satellites"),
                          ("it's cobolt space labs here", "Cobalt Space Labs"), ("I'm calling about order forty nine", "Polar Ground Stations"),
                          ("you sent us invoice thirty one", "Polar Ground Stations"), ("it is Cobalt Space Labs about order 50", "Cobalt Space Labs")):
            with self.subTest(text):
                self.assertEqual((self.heard(text) or {}).get("who"), who)

    def test_what_was_heard_a_little_wrong(self):
        """As speech recognition wrote these lines."""
        self.assertEqual(self.heard("This is North Star launch. Can you help me?")["who"], "Northstar Launch")
        self.assertEqual(self.heard("We are calling from Cobold Space Labs today.")["who"], "Cobalt Space Labs")

    def test_fifteen_and_fifty_are_not_guessed_between(self):
        """They sound alike on a phone. Without a name, both are shown, and the caller is asked."""
        card = self.heard("Where is my order number 15?")
        self.assertEqual(card["who"], "Order 15 or 50?")
        self.assertEqual([row[0] for row in card["rows"]], ["Order 15", "Order 50"])
        named = self.heard("this is Cobalt Space Labs, where is order number 15")
        self.assertEqual((named["who"], named["rows"][0][0]), ("Cobalt Space Labs", "Order 50"))

    def test_ordinary_talk_brings_up_nothing(self):
        for text in ("thanks for calling, how can I help you today", "that is the polar opposite of what I said", "we would like to order 50 more of those",
                     "can you hold for a minute", "my order number is 99999", ""):
            with self.subTest(text):
                self.assertIsNone(self.heard(text))

    def test_the_card_says_what_is_open_and_owed(self):
        card = self.heard("this is Polar Ground Stations, where is order 49")
        lines = " | ".join(f"{a} {b}" for a, b in card["rows"])
        self.assertTrue(card["rows"][0][0].startswith("Order 49"))
        self.assertIn("overdue", lines)
        self.assertIn("$", lines)

    def test_a_card_shows_only_what_the_person_may_see(self):
        read, money = lambda name: business.run(self.desk.file, name, {}), lambda cents: f"${cents / 100:,.0f}"
        text = "this is Polar Ground Stations"
        self.assertIsNone(calls.card(read, text, money, {"order", "invoice"}))  # No right to customers: no names.
        support = calls.card(read, text, money, {"customer", "order"})
        self.assertNotIn("overdue", str(support["rows"]))  # No right to invoices: nothing about money owed.
        self.assertNotIn("Invoice", str(support["rows"]))

    def test_the_screen_is_opened_by_saying_so(self):
        ident = self.person("Ana Ruiz", "Sales")
        for text in ("Listen to my call", "I'm on a call"):
            self.assertTrue(self.desk.door.people.ask(ident, text).get("call"))
        self.assertFalse(self.desk.door.people.ask(self.person("Omar Said", "Mechanical engineer"), "Listen to my call").get("call"))

    def test_nothing_of_a_call_is_kept(self):
        self.heard("zebra quartz this is Polar Ground Stations")
        kept = [p for p in Path(self.folder.name).rglob("*") if p.is_file() and b"zebra quartz" in p.read_bytes()]
        self.assertEqual(kept, [])


if __name__ == "__main__":
    unittest.main()
