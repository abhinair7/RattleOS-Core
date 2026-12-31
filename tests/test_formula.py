"""Formulas of its own: the search has to find laws that nobody told it, and must not be fooled by chance."""
import random
import unittest

from launcher import formula

PLANETS = [("Mercury", .055, .387, .241), ("Venus", .815, .723, .615), ("Earth", 1, 1, 1), ("Mars", .107, 1.524, 1.881),
           ("Jupiter", 317.8, 5.203, 11.862), ("Saturn", 95.2, 9.537, 29.457), ("Uranus", 14.5, 19.19, 84.02), ("Neptune", 17.1, 30.07, 164.8)]


def pasted(ask, head, rows):
    return "\n".join([ask, "\t".join(head), *("\t".join(map(str, r)) for r in rows)])


class Formula(unittest.TestCase):
    def test_finds_the_law_of_the_planets_in_five_of_them(self):
        said = formula.answer(pasted("Find the formula for years", ("planet", "mass", "distance", "years"), PLANETS))
        self.assertEqual(said["say"], "years = distance^1.5.")
        self.assertIn("5 rows", said["more"])

    def test_finds_a_law_through_noise(self):
        dice = random.Random(3)
        length, mass = [dice.uniform(.1, 3) for _ in range(40)], [dice.uniform(1, 9) for _ in range(40)]
        got = formula.find({"length": length, "mass": mass}, [2.006 * x ** .5 * dice.gauss(1, .02) for x in length])
        self.assertTrue(got["held"])
        self.assertEqual(got["formula"][2], (("length", .5),))
        many, each = [dice.randint(1, 200) for _ in range(40)], [dice.uniform(1, 5) for _ in range(40)]
        got = formula.find({"many": many, "each": each, "mass": mass}, [(25 + .8 * a * b) * dice.gauss(1, .05) for a, b in zip(many, each)])
        self.assertTrue(got["held"])
        self.assertEqual(dict(got["formula"][2]), {"many": 1, "each": 1})

    def test_chance_gets_through_at_most_once_in_twenty(self):
        fooled = 0
        for seed in range(80):
            dice = random.Random(500 + seed)
            row = lambda: [dice.uniform(1, 9) for _ in range(24)]  # noqa: E731
            got = formula.find({c: row() for c in "abc"}, row())
            fooled += bool(got and got["held"])
        self.assertLessEqual(fooled, 4)

    def test_says_so_when_nothing_holds(self):
        dice = random.Random(7)
        rows = [[f"{dice.uniform(1, 9):.2f}" for _ in range(3)] for _ in range(30)]
        said = formula.answer(pasted("Is there a formula behind scrap?", ("heat", "speed", "scrap"), rows))
        self.assertTrue(said["say"].startswith("No formula here holds up"))

    def test_leaves_other_talk_alone(self):
        for text in ("What is the formula for success?", "Who pays late?", pasted("Sort this", ("a", "b"), [(i, i) for i in range(20)])):
            self.assertIsNone(formula.answer(text))
        self.assertIn("too little", formula.answer(pasted("Find the formula for b", ("a", "b"), [(1, 2)] * 12))["say"])


if __name__ == "__main__":
    unittest.main()
