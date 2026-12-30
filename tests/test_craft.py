"""The words an expert would say: the right ones for what is made, in an order that somebody can work through, each with a check."""

import unittest

from launcher import craft, crew


class Craft(unittest.TestCase):
    def test_what_is_made_decides_which_words_come(self):
        for text, first in (("a dashboard for five machines", "numbers"), ("a landing page for a bakery", "page"), ("a flight over a city in 3D", "scene"), ("a backtest of a trading idea", "market"),
                            ("a rocket for small satellites", "thing"), ("predict which customers leave", "forecast"), ("a chatbot for our manuals", "model"), ("import our spreadsheet every night", "data"), ("software for bookings", "service")):
            self.assertEqual(craft.kinds(text)[0], first, text)
        self.assertNotIn("thing", craft.kinds("a dashboard for five machines"))
        self.assertEqual(craft.layers("who owes us money"), [])

    def test_every_layer_has_a_weakness_terms_and_a_check(self):
        seen = set()
        for kind, (_, all_) in craft.LAYERS.items():
            self.assertGreaterEqual(len(all_), 4, kind)
            for weak, terms, done in all_:
                self.assertTrue(weak and terms and done.endswith("."), weak)
                self.assertFalse(weak.endswith("."), weak)
                self.assertNotIn(weak, seen)
                seen.add(weak)

    def test_it_is_asked_in_plain_words(self):
        for text in ("What are the right words for a landing page?", "How would an expert ask for a 3D flight?", "Write me a better prompt: a dashboard", "What should I tell my AI to get a good online store?"):
            self.assertTrue(craft.wanted(text), text)
            got = craft.answer(text)
            self.assertLessEqual(len(got["rows"]), craft.MOST)
            self.assertTrue(all(terms in got["copy"] for _, terms in got["rows"]))
        self.assertTrue(craft.answer("What should I tell my AI to get a good online store?")["copy"].startswith("Build a good online store."))
        for text in ("What should we order next?", "Who should I call today?", "Build a dashboard for our machines", "What do we say to late customers?"):
            self.assertFalse(craft.wanted(text), text)

    def test_a_plan_carries_them_one_layer_at_a_time(self):
        brief = crew.talk("Build a Bloomberg style terminal", {}, True)["brief"]
        for weak, terms, done in craft.layers("Build a Bloomberg style terminal"):
            self.assertIn(terms, brief)
            self.assertIn(done, brief)
        self.assertIn("one weakness at a time", brief)


if __name__ == "__main__":
    unittest.main()
