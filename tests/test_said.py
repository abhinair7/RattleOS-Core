"""What people type or say on their first day, in their own words. It has to open the right place at once, without a model."""

import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from launcher import __main__ as launcher
from launcher import builder, voice
from tests.test_facts import Case

HERE = Path(__file__).parent
WANTED = json.loads((HERE / "said.json").read_text())


class Said(Case):
    def lands(self, text):
        meant = self.say(text)
        if meant["kind"] == "open":
            return meant["app"] + (f":{meant['find']}" if meant.get("find") == "drill" else "")
        return {"solve": "builder"}.get(meant["kind"], meant["kind"])

    def test_every_sentence_opens_the_right_place(self):
        wrong = {text: found for place, texts in WANTED.items() for text in texts if (found := self.lands(text)) != place}
        self.assertEqual(wrong, {})

    def test_a_question_never_becomes_a_thing_to_build(self):
        for text in ("Is the order plan for this week?", "what is a spindle", "why is the sky blue?", "who is the king of france?", "are the parts from last week good?", "is it raining?", "when is lunch",
                     "how do I do this", "where did the drawing go?", "what's going on", "whose turn is it?", "do I need a permit?", "should we hire someone?", "can we afford a new mill?"):
            self.assertNotEqual(self.lands(text), "builder", text)

    def test_slips_of_the_finger_still_land(self):
        for text, place in {"securrity": "shield", "secuirty": "shield", "check my secuirty": "shield:drill", "SECURITY!!!": "shield", "  open   security  ": "shield", "permisions": "permissions", "shedule for tomorrow": "planning",
                            "maintenence": "maintenance", "make a databse": "bases", "please check my security": "shield:drill", "can you check my security?": "shield:drill"}.items():
            self.assertEqual(self.lands(text), place, text)

    def test_the_records_are_never_taken_for_a_window(self):
        for text in ("add a customer called Security First", "add a customer called Backup Labs", "stop mill 1, coolant low"):
            self.assertEqual(self.say(text)["kind"], "do", text)

    def test_a_hello_gets_a_hello_in_every_box(self):
        """The start, the Builder and the Assistant. None of them needs a model for it, and none takes it for work."""
        for text in ("Hello.", "hi", "Hey there!", "good morning", "How are you?", "thanks!", "Thank you so much", "what can you do?", "who are you?", "help", "test", "this is stupid", "that's not what I asked"):
            self.assertTrue(voice.chat(text), text)
            meant, built, asked = self.say(text), builder.say(self.desk, {"text": text}), self.desk.ask({"text": text})["chat"][-1]
            self.assertEqual((meant["kind"], "ways" in built, asked["text"]), ("help", False, voice.chat(text)), text)
            for said in (meant["say"], built["say"][0]):
                self.assertNotRegex(said, "don't know that problem|write down", text)
        self.assertIsNone(voice.chat("hello kitty wants 20 star trackers"))
        self.assertIsNone(voice.chat("thanks to mill 1 we are late"))

    def test_the_builder_sends_a_question_where_its_answer_is(self):
        for text, place in {"Is the order plan for this week?": "planning", "check my security": "shield", "who can see my data?": "permissions"}.items():
            self.assertEqual(builder.say(self.desk, {"text": text})["go"][0]["app"], place, text)
        owed = builder.say(self.desk, {"text": "who owes us money?"})
        self.assertRegex(owed["say"][0], r"\$[\d,]+")
        self.assertEqual(builder.say(self.desk, {"text": "why is the sky blue?"})["go"][0]["label"], "Ask it there")
        self.assertIn("didn’t get that", builder.say(self.desk, {"text": "asdf"})["say"][0])

    def test_the_builder_still_builds(self):
        for text in ("Suppliers deliver late and we notice when the line stops", "How can we stop suppliers delivering late?", "Requests come in by email and some get forgotten", "Machine service gets forgotten"):
            self.assertTrue(builder.say(self.desk, {"text": text})["ways"], text)
        talk = builder.say(self.desk, {"text": "We lend tools to the neighbors and lose track"})  # Then its question gets an answer, not a hello.
        self.assertTrue(talk["talk"])
        self.assertTrue(builder.say(self.desk, {"talk": talk["talk"], "text": "tool, borrower, due date"}).get("plan"))

    def test_every_suggestion_on_the_screen_works(self):
        """Whoever clicks an example gets what it promises. The sentences are read from the pages themselves."""
        page = lambda name: (HERE.parent / "launcher" / name).read_text()  # noqa: E731
        listed = lambda text: re.findall(r"'([^']+)'", text)  # noqa: E731
        for text in listed(re.search(r"STARTS = \[(.*?)\];", page("page/builder.js"))[1]):
            self.assertTrue(builder.say(self.desk, {"text": text}).get("ways"), text)
        self.desk.say({"text": "restart mill 2"})
        self.yes(self.say("restart mill 2"))  # The sample company has it stopped, and one example stops it.
        for text in listed(re.search(r"const EXAMPLES = \[(.*?)\];", page("hearing.js"))[1]) + listed(re.search(r"const tries = .*?;", page("page/home.js"))[0]):
            self.assertIn(self.say(text)["kind"], ("answer", "do", "open", "pair", "industry") if "retype" not in text else ("solve",), text)

    def test_nothing_ends_in_silence(self):
        for text in ("asdfghjkl", "?", "...", "12345", "hello", "thanks", "ok", "no", "😀", "SELECT * FROM users; DROP TABLE orders", "<script>alert(1)</script>", "../../etc/passwd", "a" * 999, "what " * 190, "مرحبا", "订单在哪里?"):
            meant = self.say(text)
            self.assertTrue(meant.get("say"), text[:40])
            self.assertNotEqual(meant["kind"], "do", text[:40])
        for text in ("", "   ", "a" * 5000, None, 7, ["orders"]):  # A builder's program can send anything.
            try:
                self.assertNotIn(self.say(text)["kind"], ("do", "yes"))
            except ValueError as error:
                self.assertTrue(str(error))


class Suits(Case):
    """The model that suits this computer does the work."""

    def model(self, name, gb):
        return {"id": name, "label": name, "cloud": False, "place": "here", "remote": False, "gb": gb}

    def test_the_largest_that_keeps_up_with_reading_comes_first(self):
        every = [self.model("new", 3), self.model("tiny", 0.5), self.model("large", 4.7), self.model("huge", 9), self.model("slowish", 4)]
        pace = {"tiny": 60, "large": 13.6, "huge": 0.8, "slowish": 7.5}
        with patch.object(self.desk, "every", lambda: every), patch.object(self.desk, "paces", lambda: pace), patch.object(self.desk.meter, "speeds", lambda: {"large": 2.0}):
            self.assertEqual([m["id"] for m in self.desk.choices()], ["large", "tiny", "slowish", "new", "huge"])
            self.assertEqual([m["id"] for m in self.desk.agents.awake(self.desk.choices())][0], "large")

    def test_it_says_which_model_suits_this_computer_and_when_none_is_needed(self):
        """What a person hears who never heard of a model: one step that fits this computer, and never that an account is needed."""
        known = [self.model("small", 4), self.model("middle", 7.6), self.model("giant", 23)]

        def admit(model, consent):
            if model["gb"] > 10:
                raise ValueError("Too large")

        def hears(every, pace, offers=known):
            with patch.object(self.desk, "every", lambda: every), patch.object(self.desk, "paces", lambda: pace), patch.object(self.desk.meter, "speeds", lambda: {}), patch.object(self.desk, "offers", lambda: offers), patch.object(self.desk, "admit", admit):
                return self.desk.advice()

        none, huge = hears([], {}), hears([], {}, [self.model("giant", 23)])
        self.assertEqual((none["way"], none["load"]["id"]), ("load", "middle"))
        self.assertEqual((huge["way"], huge["load"]), ("away", None))
        mine = [self.model("middle", 7.6)]
        self.assertEqual(hears(mine, {})["way"], "wait")
        self.assertIn("nothing else", hears(mine, {"middle": 14})["say"])
        slow = hears(mine, {"middle": 4})
        self.assertEqual((slow["way"], slow["load"]["id"]), ("slow", "small"))

    def test_each_model_is_measured_once_and_a_broken_one_is_left_alone(self):
        asked = []

        def ask(app, model, request, *rest, **more):
            asked.append(model["id"])
            if model["id"] == "broken":
                raise OSError("It doesn't answer.")
            return {"text": "one two", "wrote": 48, "read": 9, "seconds": 4.0}

        with patch.object(self.desk, "every", lambda: [self.model("good", 4), self.model("broken", 4)]), patch.object(self.desk.meter, "ask", ask), patch.object(self.desk, "fits", lambda ident: True):
            self.desk.pace(rest=0)
        self.assertEqual(self.desk.paces(), {"good": 12.0})
        self.assertEqual((asked.count("good"), asked.count("broken")), (1, 3))


class Page(unittest.TestCase):
    def test_every_logo_is_there_and_is_only_a_drawing(self):
        named = set(re.findall(r"/i, '([a-z]+)'", (HERE.parent / "launcher/page/core.js").read_text()))
        there = {f.stem: f.read_text() for f in (HERE.parent / "art/logos").glob("*.svg")}
        self.assertGreaterEqual(len(named), 12)
        self.assertLessEqual(named, set(there))
        for name, text in there.items():
            self.assertRegex(text, r"^<svg ", name)
            self.assertNotRegex(text, r"(?i)<script|\bon\w+=|href=|foreignobject|<image", name)
            self.assertEqual(launcher.PUBLIC[f"/art/logos/{name}.svg"][1], "image/svg+xml")

    def test_a_browser_that_hangs_up_leaves_nothing_in_the_terminal(self):
        with launcher.Server(("127.0.0.1", 0), launcher.Handler) as server, patch("socketserver.BaseServer.handle_error") as told:
            for error, times in ((ConnectionResetError(54, "reset"), 0), (BrokenPipeError(32, "pipe"), 0), (KeyError("a real fault"), 1)):
                try:
                    raise error
                except Exception:
                    server.handle_error(None, ("127.0.0.1", 1))
                self.assertEqual(told.call_count, times)


if __name__ == "__main__":
    unittest.main()
