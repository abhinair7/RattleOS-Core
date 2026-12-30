"""A guess is only worth something if it breaks when it is wrong. So it is tried on made-up companies where the truth is known."""

from datetime import date, datetime, timedelta
from fractions import Fraction
from itertools import combinations
from random import Random
import unittest

from launcher import instinct

START = datetime(2026, 1, 5, 6)


def company(rule, runs=240, seed=1):
    """Runs of three machines and four products. `rule` says how likely each makes scrap. Everything else is noise."""
    pick, out = Random(seed), []
    for i in range(runs):
        began = START + timedelta(hours=7 * i + pick.random())
        r = {"id": i, "work_order": i // 6, "product": pick.choice("ABCD"), "machine": pick.choice(["Mill 1", "Mill 2", "Oven 3"]), "step": pick.choice(["Cut", "Cure"]), "began": began.isoformat(timespec="minutes"),
             "ended": (began + timedelta(hours=5)).isoformat(timespec="minutes"), "setup": 0, "good": 9, "rework": 0, "scrap": 0}
        r["scrap"] = int(pick.random() < rule(r, began))
        out.append(r)
    return lambda name: out if name == "runs" else []


class Instinct(unittest.TestCase):
    def test_chance_is_counted_exactly(self):
        for a, n, b, m in ((3, 4, 1, 5), (2, 3, 2, 4), (0, 3, 2, 3), (4, 4, 0, 4)):
            all_ = list(combinations(range(n + m), a + b))  # Every way in which those that went wrong could lie.
            self.assertAlmostEqual(instinct.tail(a, n, b, m), float(Fraction(sum(sum(i < n for i in w) >= a for w in all_), len(all_))))

    def test_what_is_there_is_found_and_said_with_what_to_do(self):
        for runs, least in ((240, 20), (600, 28)):  # A month of runs holds about 20 such cases. It then misses one time in three, and says nothing rather than something wrong.
            found = 0
            for seed in range(30):
                got = instinct.answer(company(lambda r, at: .6 if r["machine"] == "Mill 2" and r["product"] == "B" else .06, runs=runs, seed=seed), "Why do we have so much scrap?")
                found += got["held"] > 0 and "Mill 2" in got["say"] and "for B" in got["say"]
                if got["held"]:
                    self.assertIn("Check the first piece", got["more"])
                    self.assertIn("wrong", got["more"])
            self.assertGreaterEqual(found, least, runs)

    def test_where_nothing_is_nothing_is_claimed(self):
        fooled = sum(instinct.answer(company(lambda r, at: .25, runs=160, seed=s), "")["held"] > 0 for s in range(200))
        self.assertLessEqual(fooled / 200, .05)

    def test_the_wrong_culprit_is_let_go(self):
        # Mill 2 cures almost everything, and curing is what makes scrap. Whoever only counts by machine blames the mill.
        def shop(seed):
            read = company(lambda r, at: 0, seed=seed)
            pick = Random(seed + 1000)
            for r in read("runs"):
                r["step"] = "Cure" if pick.random() < (.8 if r["machine"] == "Mill 2" else .15) else "Cut"
                r["scrap"] = int(pick.random() < (.5 if r["step"] == "Cure" else .05))
            return read
        blamed = right = 0
        for seed in range(30):
            held = [x for x in instinct.look(shop(seed))["tried"] if x["held"]]
            blamed += any({k for k, _ in x["claim"]} == {"machine"} for x in held)
            right += any("step" in {k for k, _ in x["claim"]} for x in held)
        self.assertEqual(blamed, 0)
        self.assertGreaterEqual(right, 24)

    def test_it_says_when_it_would_be_wrong(self):
        self.assertEqual([instinct.fails(p) for p in (.9, .5, .2)], [6, 1, -1])

    def test_it_is_asked_in_plain_words_and_only_then(self):
        for text in ("What am I missing?", "Surprise me", "Why do we have so much scrap?", "What causes late payments?", "Do you see any patterns?", "What's your gut feeling?"):
            self.assertTrue(instinct.wanted(text), text)
        for text in ("Who owes us money?", "Which supplier is late?", "Why does Mill 2 keep stopping?", "What should we order next?"):
            self.assertFalse(instinct.wanted(text), text)


if __name__ == "__main__":
    unittest.main()
