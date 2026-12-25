"""Versions of a prompt on a person's own cases. The model here is a function, so that what is right and wrong is known."""

from contextlib import closing
import re
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from launcher.bases import ENGINE
from launcher.prompts import Prompts, messages, table

HERE = {"id": "small", "label": "Small", "place": "ollama", "remote": False, "cloud": False}
AWAY = {"id": "server", "label": "Server", "place": "server", "remote": True, "cloud": False}
SORT = [("My lamp came broken", "complaint"), ("Do you ship to Oslo?", "question"), ("The wrong size arrived", "complaint"), ("When do you open?", "question"), ("Two bolts are missing", "complaint"), ("Can I pay by card?", "question"),
        ("The box was crushed", "complaint"), ("Is the red one in stock?", "question"), ("Nobody answers the phone", "complaint"), ("What does express cost?", "question"), ("It stopped after a day", "complaint"), ("Do you repair these?", "question")]


class Meter:
    """The model: says "complaint" to everything, unless the prompt tells it what a question is."""
    def __init__(self):
        self.asked, self.wait, self.fail = [], 0, None

    def ask(self, app, model, request, seconds, what, wait, errand, whole, background):
        self.asked.append((app, model["id"], request, what))
        end = time.monotonic() + self.wait
        while time.monotonic() < end and "left" not in errand:
            time.sleep(.01)
        if "left" in errand:
            raise ValueError("Model request cancelled.")
        if self.fail:
            raise ValueError(self.fail)
        prompt, given = "\n".join(m["content"] for m in request["messages"][:-1]), request["messages"][-1]["content"]
        said = "question" if "question mark" in prompt and given.endswith("?") else "complaint"
        return {"text": said, "read": 20, "wrote": 2, "seconds": .5}

    def leave(self, errand):
        errand["left"] = True

    def price(self, model):
        return [1, 2, 0]


class FakeDesk:
    def __init__(self):
        self.meter, self.stopped, self.stays = Meter(), False, []

    def chosen(self, app, model=None, consent=False):
        found = next(m for m in (HERE, AWAY) if m["id"] == (model or "small"))
        if found["remote"] and not consent:
            raise ValueError("Agree to send this to Server first.")
        return found

    def choices(self):
        return [HERE, AWAY]

    def halted(self):
        return self.stopped

    def names(self, *texts):
        return [n for n in self.stays if any(n in t for t in texts)]


@unittest.skipUnless(ENGINE.is_file(), "needs make engine")
class Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.desk = Path(folder.name), FakeDesk()
        self.prompts = Prompts(self.home, self.desk)
        self.one = self.do(do="create", text="Sort this message. Say complaint or question.")
        self.ident = self.one["id"]

    def do(self, **body):
        return self.prompts.do(body)

    def fill(self, many=SORT):
        return self.do(do="cases", id=self.ident, rows=[{"input": i, "answers": [a]} for i, a in many])

    def run_(self, *sides, **more):
        self.do(do="start", id=self.ident, sides=[{"version": v, "model": m} for v, m in sides], **more)
        end = time.monotonic() + 20
        while self.prompts.now and time.monotonic() < end:
            time.sleep(.01)
        self.assertIsNone(self.prompts.now)
        return self.do(do="look", id=self.ident)

    def test_a_better_version_is_told_from_an_equal_one(self):
        first = self.fill()["versions"][0]["id"]
        self.do(do="write", id=self.ident, text="Sort this message. A question mark means question, all else is complaint.")
        better = self.do(do="write", id=self.ident, text="Sort this message, please. Say complaint or question.")
        same, good = better["versions"][0]["id"], better["versions"][1]["id"]
        self.assertEqual(better["way"], "label")
        said = self.run_((first, "small"), (good, "small"), (same, "small"))["result"]
        self.assertEqual([s["right"] for s in said["sides"]], [6, 12, 6])
        self.assertEqual([(a["side"], a["won"], a["lost"], a["says"]) for a in said["against"]], [(1, 6, 0, "unclear"), (2, 0, 0, "unclear")])  # Six of six, for two that are compared, is just not enough.
        self.assertEqual([(a["side"], a["says"]) for a in self.run_((first, "small"), (good, "small"))["result"]["against"]], [(1, "better")])

    def test_what_went_wrong_in_a_case_that_is_kept_back_is_not_shown(self):
        first = self.fill()["versions"][0]["id"]
        got = self.run_((first, "small"))
        kept = {c["id"] for c in got["cases"] if c["kept"]}
        self.assertTrue(0 < len(kept) < 12)
        self.assertEqual({r["id"] for r in got["result"]["rows"] if r["sides"][0] is None}, kept)
        # Whoever saw the misses and then writes a version is judged only by the cases that nobody looked at.
        good = self.do(do="write", id=self.ident, text="A question mark means question, all else is complaint.")["versions"][0]["id"]
        after = self.run_((first, "small"), (good, "small"))["result"]
        self.assertEqual((after["done"], after["fresh"]), (12, len(kept)))
        self.assertEqual({r["id"] for r in after["rows"] if r["counts"]}, kept)
        # Once they are shown, they are used up for the versions to come.
        self.do(do="reveal", id=self.ident)
        third = self.do(do="write", id=self.ident, text="A question mark means question.")["versions"][0]["id"]
        self.assertEqual(self.run_((first, "small"), (third, "small"))["result"]["fresh"], 0)

    def test_a_person_can_correct_a_mark(self):
        first = self.fill(SORT[:2])["versions"][0]["id"]
        self.do(do="judge", id=self.ident, way="label")
        got = self.run_((first, "small"))
        self.do(do="reveal", id=self.ident)
        row = next(r for r in self.do(do="look", id=self.ident)["result"]["rows"] if r["input"] == "Do you ship to Oslo?")
        self.assertEqual((row["sides"][0][0]["right"], row["sides"][0][0]["why"]), (False, "It says “complaint”."))
        fixed = self.do(do="correct", id=self.ident, case=row["id"], text="complaint", right=True)["result"]
        self.assertEqual((got["result"]["sides"][0]["right"], fixed["sides"][0]["right"]), (1, 2))

    def test_two_texts_are_compared_by_a_person(self):
        self.do(do="cases", id=self.ident, rows=[{"input": f"Mail {n}"} for n in range(8)])
        self.assertEqual(self.do(do="look", id=self.ident)["way"], "none")
        second = self.do(do="write", id=self.ident, text="Write a short reply.")["versions"][0]["id"]
        got = self.run_((self.one["versions"][0]["id"], "small"), (second, "small"))["result"]
        self.assertEqual((got["blind"], got["done"], len(got["open"])), (True, 0, 8))
        for case in got["open"]:
            got = self.do(do="pick", id=self.ident, run=got["run"], case=case, side=1)["result"]
        self.assertEqual((got["against"][0]["won"], got["against"][0]["says"], got["open"]), (8, "better", []))

    def test_every_time_has_to_be_right(self):
        first = self.fill(SORT[:3])["versions"][0]["id"]
        turns = iter(range(100))
        self.desk.meter.ask = lambda *a, **_: {"text": "complaint" if next(turns) < 3 else "question", "read": 1, "wrote": 1, "seconds": .1}
        got = self.run_((first, "small"), turns=2)["result"]
        self.assertEqual((got["sides"][0]["right"], got["sides"][0]["wavers"]), (0, 3))

    def test_nothing_leaves_without_a_yes_or_with_a_name_that_stays_here(self):
        first = self.fill()["versions"][0]["id"]
        with self.assertRaisesRegex(ValueError, "Agree"):
            self.run_((first, "server"))
        self.desk.stays = ["Oslo"]
        with self.assertRaisesRegex(ValueError, "Oslo, which stays"):
            self.run_((first, "server"), consent=True)
        self.assertEqual(self.desk.meter.asked, [])
        self.desk.stays = []
        got = self.run_((first, "server"), consent=True)["result"]
        self.assertAlmostEqual(got["sides"][0]["cost"], (20 + 2 * 2) / 1e6)

    def test_it_can_be_stopped_and_says_so(self):
        first = self.fill()["versions"][0]["id"]
        self.desk.meter.wait = 5
        self.do(do="start", id=self.ident, sides=[{"version": first, "model": "small"}])
        self.assertEqual(self.prompts.under_way()[0]["now"], "0 of 12 replies")
        with self.assertRaisesRegex(ValueError, "already"):
            self.do(do="start", id=self.ident, sides=[{"version": first, "model": "small"}])
        self.do(do="stop")
        end = time.monotonic() + 5
        while self.prompts.now and time.monotonic() < end:
            time.sleep(.01)
        self.assertEqual(self.do(do="look", id=self.ident)["runs"][0]["failed"], "You stopped it.")

    def test_three_failures_in_a_row_end_it(self):
        first = self.fill()["versions"][0]["id"]
        self.desk.meter.fail = "The model didn't start."
        got = self.run_((first, "small"))
        self.assertRegex(got["runs"][0]["failed"], "Three in a row failed. The model didn't start.")
        self.assertEqual(got["result"]["sides"][0]["failed"], 3)

    def test_what_is_deleted_is_gone_from_the_file(self):
        self.fill([("The Zanzibar order never came", "complaint")])
        self.run_((self.one["versions"][0]["id"], "small"))
        self.assertIn(b"Zanzibar", self.prompts.file.read_bytes())
        self.assertEqual(self.do(do="remove", id=self.ident)["prompts"], [])
        self.assertNotIn(b"Zanzibar", self.prompts.file.read_bytes())
        with closing(sqlite3.connect(self.prompts.file)) as db:
            self.assertEqual([db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("versions", "cases", "runs", "replies")], [0, 0, 0, 0])

    def test_cases_come_from_a_table(self):
        self.assertEqual(table("Message,Kind\nHello,question|other\n,x\nBye,\n"), [{"input": "Hello", "answers": ["question", "other"]}, {"input": "Bye", "answers": []}])
        self.assertEqual(table("Text,name,total,paid\nInvoice of Ada,Ada,12.50,yes\n"), [{"input": "Invoice of Ada", "answers": [{"name": "Ada", "total": 12.5, "paid": True}]}])
        with self.assertRaisesRegex(ValueError, "no cases"):
            table("Message,Kind\n")
        got = self.do(do="cases", id=self.ident, csv="Text,name\nInvoice of Ada,Ada\n")
        self.assertEqual((got["added"], got["cases"][0]["answers"]), (1, ["Ada"]))
        # The same case again only changes its answer.
        self.assertEqual(len(self.do(do="cases", id=self.ident, csv="Text,name\nInvoice of Ada,Ada L\n")["cases"]), 1)

    def test_the_case_goes_where_the_prompt_wants_it(self):
        self.assertEqual(messages("Sort {{input}} now", r"a\1b"), [{"role": "user", "content": r"Sort a\1b now"}])
        self.assertEqual([m["role"] for m in messages("Sort it.", "a")], ["system", "user"])

    def test_nonsense_is_refused(self):
        first = self.one["versions"][0]["id"]
        for body, why in (({"do": "write", "id": self.ident, "text": self.one["versions"][0]["text"]}, "version 1 already"), ({"do": "create", "text": " "}, "Write the prompt"), ({"do": "nothing"}, "Unknown"), ({"do": "look", "id": 99}, "isn't here"),
                          ({"do": "start", "id": self.ident, "sides": [{"version": first}]}, "few cases"), ({"do": "start", "id": self.ident, "sides": [{"version": first}] * 2}, "no two"), ({"do": "judge", "id": self.ident, "way": "guess"}, "how a reply")):
            with self.assertRaisesRegex(ValueError, re.escape(why) if why != "isn't here" else why):
                self.do(**body)
        self.desk.stopped = True
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.do(do="start", id=self.ident, sides=[{"version": first}])


if __name__ == "__main__":
    unittest.main()
