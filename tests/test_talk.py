"""Ordinary talk: a hello, why it takes so long, and a reminder to a late customer. No model may be asked for any of it, in any window."""

import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from apps import business
from launcher import desk, given, talk
from tests.test_facts import Case

WINDOW = {"window": "customers", "name": "Customers", "text": "Polar Ground Stations | Lena Fischer\nCobalt Space Labs | Ruth Cole", "picked": ""}
ABOUT_IT = ("why so long waiting?", "I meant you waiting as a model to reply?", "why are you so slow", "What took you so long?", "is it always this slow?", "how long do you take to answer?", "can you be faster? why so slow")
WORK = ("why is Cobalt Space Labs waiting so long?", "how long does it take to ship an order", "why is order 34 so late", "wait", "take it", "which customers wait longest?", "why is mill 2 so slow?", "how fast is the lathe?",
        "what model should I use?", "not bad", "the bad parts from last week", "is this a good price?", "make it so", "why did sales get so bad?", "what is a long lead time?", "which model is on this computer?",
        "How fast does an AI answer have to be?", "how long does a model take to answer?")


class Talk(Case):
    def setUp(self):
        super().setUp()
        self.name = business.run(self.desk.file, "company", {})["name"] if "company" in business.OPERATIONS else self.desk.ready()["name"]
        self.late = {}
        for b in business.run(self.desk.file, "invoices", {"status": "overdue"}):
            self.late.setdefault(b["customer"], []).append(b)

    def ask(self, text, **more):
        """From inside the window of customers, with a model that must not be asked."""
        with patch.object(self.desk, "chosen", side_effect=AssertionError("A model was asked")):
            return self.desk.ask({"text": text, "app": "customers", "window": "customers", "screen": WINDOW, **more})

    def test_the_talk_that_went_wrong(self):
        """What a person wrote in the window of customers on December 30, 2026. A small model answered with other people's debts."""
        self.assertEqual(self.ask("hi")["chat"][-1]["text"], "Hello. What do you need?")
        for text in ("why so long waiting?", "I meant you waiting as a model to reply?"):
            self.assertIn("model", self.ask(text)["chat"][-1]["text"], text)
        letter = self.ask("Write a reminder.")["chat"][-1]
        self.assertIn("Please pay", letter["letter"])
        self.assertTrue(letter["private"])  # It names a customer, so no model elsewhere hears of it later.
        self.assertIn("got that wrong", self.ask("i just interacted with this it's so stupid")["chat"][-1]["text"])
        self.assertTrue(all(t["window"] == "customers" and not t.get("model") for t in self.desk.chat))
        self.assertRegex(self.ask("who owes us money?")["chat"][-1]["text"], r"\$[\d,]+")  # The records know this, so no model has to read a window.

    def test_the_start_says_the_same(self):
        for text in (*ABOUT_IT, "which model are you using?", "are you stupid?"):
            said = given.do(self.desk, {"do": "ask", "text": text})
            self.assertEqual((said["kind"], self.desk.say({"text": text})["say"]), ("help", said["say"]), text)

    def test_work_is_never_taken_for_talk(self):
        for text in WORK:
            self.assertIsNone(talk.back(self.desk, text), text)

    def test_it_says_how_long_it_took_from_what_was_measured(self):
        self.assertNotRegex(talk.paced(self.desk), r"\d")  # Nothing was measured yet, so it names no number.
        row = {f: "" for f in ("question", "answer", "documents")} | {"id": "a", "at": int(time.time() * 1000), "app": "customers", "model": "Small", "place": "here", "state": "done", "total": 20917, "first": None, "input": 1, "cached": None, "output": 1, "cost": None, "spans": "[]", "good": None}
        self.desk.traces.add({**row, "documents": "[]"})
        self.assertRegex(talk.paced(self.desk), "^My last answer took 21 seconds. I asked Small on this computer")

    def test_a_reminder_holds_what_the_records_hold(self):
        most = max(self.late, key=lambda c: sum(b["total"] for b in self.late[c]))
        said = talk.back(self.desk, "Write a reminder.")
        self.assertIn(most, said["say"])
        for b in self.late[most]:
            self.assertIn(f"Invoice {b['id']} of {talk.day(b['day'])}: ${b['total'] / 100:,.2f}".replace(".00", ""), said["letter"])
        self.assertIn(talk.day(date.today() + timedelta(7)), said["letter"])
        self.assertIn(self.desk.ready()["name"], said["letter"])
        self.assertEqual(said["copy"], said["letter"])
        for ask in said["asks"]:  # Each button writes the letter that it names.
            self.assertIn(ask.removeprefix("Write a reminder to "), talk.back(self.desk, ask)["say"])

    def test_whoever_is_named_gets_it(self):
        for who in self.late:
            for text in (f"write a reminder to {who}", f"remind {who}", f"please send a friendly reminder to {who.split()[0]}", f"can you draft a payment reminder for {who}?"):
                self.assertIn(f"reminder to {who}.", (talk.back(self.desk, text) or {"say": ""})["say"], text)
        fine = next(c["name"] for c in business.run(self.desk.file, "customers", {}) if c["name"] not in self.late)
        said = talk.back(self.desk, f"write a reminder to {fine}")
        self.assertIn("isn’t late", said["say"])
        self.assertNotIn("letter", said)

    def test_yes_means_the_reminder_only_if_it_was_offered(self):
        who = list(self.late)[-1]
        self.assertIn(who, talk.back(self.desk, "yes please", f"{who} is late. Would you like me to write a reminder?")["letter" if len(self.late) > 1 else "say"] + talk.back(self.desk, "yes", f"{who} is late. Shall I write a reminder?")["say"])
        self.assertIsNone(talk.back(self.desk, "yes", "Shall I look at the orders?"))  # The model that asked goes on.
        self.assertNotIn("letter", talk.back(self.desk, "yes", ""))
        self.assertIn("Nothing was written", talk.back(self.desk, "no", "Shall I write a reminder?")["say"])

    def test_other_reminders_are_no_letters(self):
        for text in ("write a reminder to call the dentist", "remind me to call Ana on Friday", "remind us about the audit", "make a reminder for the audit"):
            self.assertNotIn("letter", talk.back(self.desk, text) or {}, text)

    def test_nobody_is_late(self):
        for bills in self.late.values():
            for b in bills:
                business.run(self.desk.file, "mark_paid", {"invoice": b["id"]})
        self.assertIn("Nobody is late", talk.back(self.desk, "write a reminder")["say"])

    def test_a_change_said_in_a_window_waits_for_a_yes(self):
        bill = next(iter(self.late.values()))[0]
        said = self.ask(f"mark invoice {bill['id']} as paid")
        self.assertEqual((said["now"]["kind"], said["now"]["name"]), ("do", "mark_paid"))
        self.assertIsNone(next(b["paid"] for b in business.run(self.desk.file, "invoices", {}) if b["id"] == bill["id"]))

    def test_nobody_picked_a_model_so_the_one_on_this_computer_answers(self):
        away, here = {"id": "c", "label": "Claude", "cloud": True, "maker": "Anthropic"}, {"id": "s", "label": "Small", "cloud": False, "gb": 4}
        self.desk.models = lambda: [away, here]
        self.desk.bounds.change({"model": "c", "on": True}, self.desk.every())
        self.assertEqual(self.desk.chosen("orders")["id"], "s")
        self.desk.models = lambda: [away]
        with self.assertRaisesRegex(ValueError, "Tick the box"):  # Nothing leaves without a yes.
            self.desk.chosen("orders")

    def test_a_model_that_was_tried_here_goes_before_a_larger_unknown_one(self):
        tried, other = {"id": "small:4b", "label": "Small 4B", "cloud": False, "gb": 4.0}, {"id": "old:7b", "label": "old:7b", "cloud": False, "gb": 4.7}
        self.desk.models = lambda: [other, tried]
        for paces in ({}, {"small:4b": 30, "old:7b": 25}):
            with patch.object(self.desk, "paces", return_value=paces):
                self.assertEqual([m["id"] for m in self.desk.choices()], ["small:4b", "old:7b"])
        with patch.object(self.desk, "paces", return_value={"small:4b": 1, "old:7b": 25}):  # Speed that nobody can work with still counts first.
            self.assertEqual(self.desk.choices()[0]["id"], "old:7b")

    def test_a_question_that_points_at_the_window_is_about_the_window(self):
        for text, more in (("who owes us money?", {"screen": {**WINDOW, "picked": "Cobalt Space Labs"}}), ("who is that?", {}), ("First?", {}), ("who are these customers?", {})):
            with self.assertRaisesRegex(AssertionError, "A model was asked", msg=text):
                self.ask(text, **more)


class Itself(unittest.TestCase):
    def test_what_it_cannot_do_is_said_plainly(self):
        """These once opened the Builder, which asked what you write down."""
        import tempfile
        from pathlib import Path
        from launcher import talk
        from launcher.desk import Desk
        from launcher.policy import Policy
        with tempfile.TemporaryDirectory() as folder:
            desk = Desk(Path(folder).resolve() / "company", Policy(True), list, None)
            desk.start({"name": "Sample", "sample": True})
            for text in ("Migrate our app to AWS", "Fix the bug in our login page", "Can you write me a script that renames files?", "Build us a website", "Set up a CI pipeline for our repo"):
                with self.subTest(text):
                    self.assertIn("can’t do that", desk.post("/api/desk/office", {"do": "ask", "text": text})["say"])
            for text in ("Move our database to AWS", "How do we migrate to AWS?", "Write a code of conduct", "Make a training program", "Build an app", "Is my data safe?"):
                with self.subTest(text):
                    self.assertNotIn("can’t do that", str(talk.back(desk, text)))
            self.assertIn("Order", desk.post("/api/desk/office", {"do": "ask", "text": "What needs my attention today?"})["say"].title())
            desk.close()


if __name__ == "__main__":
    unittest.main()
