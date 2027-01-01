import json
import sys
import unittest
from unittest.mock import patch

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
        for says, held, turns in (("26", True, 7), ("28", False, 2)):
            asked = []
            self.assertEqual((doubt.kept(lambda text, turn: asked.append(turn) or says, "?", 26), len(asked)), (held, turns))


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
