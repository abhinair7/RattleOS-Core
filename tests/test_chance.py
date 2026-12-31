"""The exact answers against a second way to get them: counting every case, or solving for the same thing from the other side."""
from fractions import Fraction as Q
from itertools import product
import re
import unittest

from launcher import chance


def said(text):
    return chance.answer(text)["say"]


class Chance(unittest.TestCase):
    def test_dice_and_coins_against_every_single_case(self):
        rolls = list(product(range(1, 7), repeat=5))
        self.assertIn(str(Q(sum(r.count(6) >= 2 for r in rolls), len(rolls))), said("What is the probability of at least two sixes in five dice?"))
        three = list(product(range(1, 7), repeat=3))
        self.assertIn(str(Q(sum(map(max, three)), len(three))), said("What is the expected maximum of three dice?"))
        self.assertIn(str(Q(sum(sum(r) == 11 for r in three), len(three))), said("What is the probability that three dice sum to 11?"))
        flips = list(product("ht", repeat=7))
        self.assertIn(str(Q(sum(f.count("h") == 3 for f in flips), len(flips))), said("What is the probability of exactly 3 heads in 7 flips?"))
        balls = [(a, b) for a in range(8) for b in range(8) if a != b]
        self.assertIn(str(Q(sum(a < 5 and b < 5 for a, b in balls), len(balls))), said("An urn has 5 red and 3 blue balls. You draw 2 without replacement. What is the probability that both are red?"))

    def test_waiting_for_a_pattern_against_the_flips_themselves(self):
        for pattern in ("hth", "hh", "thh", "htht"):
            alive, wait = {"": 1.0}, 0.0  # The chance of each beginning that is still open, flip by flip.
            for _ in range(3000):
                wait, after = wait + sum(alive.values()), {}
                for s, p in alive.items():
                    for c in "ht":
                        now = (s + c)[-len(pattern):]
                        if now != pattern:
                            after[now] = after.get(now, 0) + p / 2
                alive = after
            self.assertAlmostEqual(float(chance.run(pattern, Q(1, 2))), wait, places=6)
        self.assertEqual(chance.race("hh", "th", Q(1, 2)), Q(1, 4))
        for one, two in (("hth", "hht"), ("thh", "hhh"), ("ht", "tt")):
            self.assertEqual(chance.race(one, two, Q(1, 3)) + chance.race(two, one, Q(1, 3)), 1)

    def test_an_option_agrees_with_parity_and_with_its_own_slope(self):
        call, put = (chance.option(100, 105, .5, .03, .2, p) for p in (False, True))
        self.assertAlmostEqual(call["price"] - put["price"], 100 - 105 * 2.718281828459045 ** (-.03 * .5), places=9)
        slope = (chance.option(100.01, 105, .5, .03, .2)["price"] - chance.option(99.99, 105, .5, .03, .2)["price"]) / .02
        self.assertAlmostEqual(call["delta"], slope, places=6)
        self.assertAlmostEqual(chance.implied(call["price"], 100, 105, .5, .03), .2, places=6)

    def test_a_number_that_it_did_not_read_is_never_passed_over(self):
        self.assertIn("not sure what the 13", said("What is the probability of 2 heads in 4 flips with 13 friends?"))
        for text in ("How many orders came in this week?", "Which machine stopped?", "What did order 47 cost?", "Ship order 47"):
            self.assertIsNone(chance.answer(text), text)
        self.assertTrue(re.match(r"10 flips", said("What is the expected number of flips to get HTH?")))


if __name__ == "__main__":
    unittest.main()
