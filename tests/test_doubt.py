import datetime
import json
import re
import sys
import unittest
from unittest.mock import patch

from ci import doubt as measure
from launcher import doubt
from tests.test_documents import Case


class Number(unittest.TestCase):
    def test_only_a_short_answer_with_one_new_number_is_checked(self):
        self.assertEqual(doubt.given("What is the atomic number of iron?", "The atomic number of iron is 26."), 26)
        self.assertEqual(doubt.given("How many parts are 12 boxes of 30?", "12 boxes of 30 are 360 parts."), 360)
        self.assertIsNone(doubt.given("How do I add a product?", "Press 1, then 2."))
        self.assertIsNone(doubt.given("What is a kilogram?", "A unit of mass."))
        self.assertIsNone(doubt.given("What came first?", "x" * 200 + " 7"))

    def test_it_stops_as_soon_as_the_outcome_is_certain(self):
        for says, held, turns in (("26", True, 8), ("28", False, 1)):
            asked = []
            self.assertEqual((doubt.kept(lambda text, turn: asked.append(turn) or says, "?", 26), len(asked)), (held, turns))


class Questions(unittest.TestCase):
    """The questions behind what is said of the check. A right number that can be worked out is worked out again."""

    held = json.loads(measure.QUESTIONS.read_text())

    def test_the_right_numbers_that_can_be_worked_out_are_right(self):
        symbols = ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr "
                   "Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og").split()
        day = lambda text: datetime.datetime.strptime(text, "%B %d, %Y")

        def total(count, price, off):
            return round(count * price * (100 - off) / 100 + 1e-9)

        worked = {"element": (r"symbol (\w+)\?", lambda s: symbols.index(s) + 1), "code point": (r"“(.)”", ord),
                  "product": (r"in (\d+) boxes of (\d+)", lambda a, b: int(a) * int(b)),
                  "discount": (r"do (\d+) pieces at (\d+) dollars each cost after (\d+) percent", lambda *n: total(*map(int, n))),
                  "days": (r"after (\w+ \d+, \d+) is (\w+ \d+, \d+)\?", lambda a, b: (day(b) - day(a)).days)}
        for kind, (asks, works) in worked.items():
            for question, right in self.held["wider"][kind]:
                self.assertEqual(works(*re.search(asks, question).groups()), right, question)

    def test_each_wider_question_is_one_that_would_be_checked(self):
        for rows in self.held["wider"].values():
            for question, right in rows:
                self.assertEqual(doubt.given(question, str(right)), right, question)


class Measured(unittest.TestCase):
    def test_what_is_said_of_the_check_is_what_the_kept_replies_give(self):
        sets = measure.rows(json.loads(measure.KEPT.read_text()))
        self.assertEqual(measure.picked(sets["pick"]), doubt.NEED, "the cutoff in use is the one that the picking half picks")
        caught, wrong, doubted, right = measure.at(sets["score"], doubt.NEED)
        said = " ".join(doubt.__doc__.split())
        self.assertIn(f"Fewer than {doubt.NEED} of {doubt.MANY} agreeing caught {caught} of {wrong} wrong answers and doubted {doubted} of {right} right ones.", said)
        skipped = sum(u["half"] == "score" for u in sets["unchecked"])
        picking = len(sets["pick"]) + len(sets["unchecked"]) - skipped
        self.assertIn(f"picked on {picking} of them and scored on the other {wrong + right + skipped}, of which {skipped} gave no single number", said)

    def test_the_first_eighty_give_what_was_said_of_them_then(self):
        first = measure.rows(json.loads(measure.KEPT.read_text()))["first"]
        self.assertEqual(measure.at(first, 7), (21, 26, 2, 54))


class Answering(Case):
    def answered(self, again, reply="It is 118.", looked=None):
        model = {"id": "here", "label": "Here", "remote": False, "place": "here", "cloud": False}
        message = {"who": "assistant", "text": "", "steps": [], "app": "assistant", "private": False}
        self.desk.chat = [{"who": "person", "text": "What is the atomic number of oganesson?", "private": False}, message]
        events = [] if looked is None else [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "mcp__business__products", "input": {}}]}},
                                            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": [{"type": "text", "text": looked}]}]}}]
        lines = "\n".join(map(json.dumps, [*events, {"type": "result", "result": reply}]))
        run = lambda *_, **__: ([sys.executable, "-c", f"print({lines!r})"], "", None, iter)
        asked = self.asked = []
        with patch.object(self.desk, "asks", run), patch.object(self.desk.meter, "ask", lambda app, model, request, *_, **__: asked.append(request["messages"][0]["content"]) or again), patch.object(self.desk, "ready", lambda: {"name": "Orion", "currency": "USD"}):
            self.desk.answer(model, message, "assistant")
        self.assertNotIn("failed", message, message["text"])
        return message["text"]

    def test_a_number_that_does_not_come_back_is_said_to_be_unsure(self):
        self.assertEqual(self.answered("118"), "It is 118.")
        self.assertEqual(self.answered("116"), f"It is 118.\n\n{doubt.SAID}")

    def test_it_is_asked_again_with_what_was_looked_up(self):
        self.assertEqual(self.answered("118", looked="Nothing is called oganesson. 40 products."), "It is 118.")
        self.assertIn("Nothing is called oganesson", self.asked[0])
        self.answered("118", looked="[]")
        self.assertEqual(self.asked[0], "What is the atomic number of oganesson?\n\nAnswer with the number only.", "asked as it was measured")
        self.assertEqual((self.answered("116", looked="7 " * 10000), self.asked), ("It is 118.", []), "too long to be given again, so nothing is said of it")


if __name__ == "__main__":
    unittest.main()
