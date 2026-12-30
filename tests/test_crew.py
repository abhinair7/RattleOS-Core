"""The back and forth before something large is built, what nobody asked about, and a track record that luck can't fake."""

from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from random import Random
import tempfile
import unittest

from launcher import crew, experts, finds, office
from launcher.desk import Desk
from launcher.policy import Policy

BIG = "Build a Bloomberg style terminal"


class Crew(unittest.TestCase):
    def talked(self, text, *answers):
        given, out = {}, crew.talk(text)
        for a in answers:
            given[out["ask"]["id"]] = a
            out = crew.talk(text, given)
        return out

    def test_a_large_thing_is_talked_through_and_a_small_one_is_not(self):
        for text in (BIG, "Make a dashboard for our machines", "Create an app for dog walkers", "I want to design a rocket"):
            self.assertTrue(crew.wanted(text), text)
        for text in ("Build an agent for a dental office", "Make me a coffee", "Open the orders", "Who owes us money?", "Set up a workflow for the app store"):
            self.assertFalse(crew.wanted(text), text)

    def test_whoever_knows_the_field_sets_the_foundation(self):
        self.assertEqual(crew.lead(BIG), "quant")
        self.assertEqual(crew.lead("Design a rocket for small satellites"), "space")
        for text in (BIG, "Design a rocket for small satellites", "Create an app for dog walkers"):
            plan = crew.talk(text, {}, True)
            self.assertEqual(plan["steps"][0]["after"], [])
            done = set()
            for s in plan["steps"]:  # Nobody begins before those that they wait for, and each part says when it is done.
                self.assertLessEqual(set(s["after"]), done)
                self.assertTrue(s["done"], s["part"])
                done.add(s["who"])

    def test_every_answer_changes_something_or_says_that_it_does_not(self):
        fast = self.talked(BIG, "They pay for something worse", "All day", "40 desks at $900 a month", "Within a second")
        slow = self.talked(BIG, "They pay for something worse", "All day", "40 desks at $900 a month", "Once a day")
        say = lambda t: " ".join(r["says"] for r in t["rounds"])  # noqa: E731
        self.assertIn("One second from the source", say(fast))
        self.assertIn("no live connection at all", say(slow))
        for a in crew.asks(BIG):
            for way in a.ways:
                out = crew.talk(BIG, {a.id: way})
                self.assertTrue(out["rounds"] or "nothing" in out["say"], way)

    def test_the_money_is_worked_out_from_what_was_said(self):
        self.assertEqual(crew.money("40 desks at $900 a month", 100)["month"], 36000)
        self.assertEqual(crew.money("$1,200 a year from 30 customers", 100)["month"], 3000)
        self.assertAlmostEqual(crew.money("it saves 6 people 5 hours a week", 100)["month"], 6 * 5 * 45 * 52 / 12)
        self.assertIsNone(crew.money("I don’t know yet", 100))
        self.assertAlmostEqual(crew.money("40 desks at $900 a month", 100)["back"], 100 * crew.RATE / 36000)

    def test_the_critic_may_say_no(self):
        no = crew.talk(BIG, {"need": "Nobody does anything about it", "pays": "I don’t know yet"}, True)["verdict"]
        yes = crew.talk(BIG, {"need": "They pay for something worse", "pays": "40 desks at $900 a month"}, True)["verdict"]
        self.assertFalse(no["go"])
        self.assertTrue(yes["go"])
        self.assertIn("wouldn’t build", no["say"])

    def test_the_plan_names_what_was_assumed_and_every_test(self):
        plan = crew.talk(BIG, {"often": "All day"}, True)
        self.assertEqual(len(plan["assumed"]), len(crew.asks(BIG)) - 1)
        for p in crew.points(BIG, plan["given"]):
            self.assertIn(p.says, plan["brief"])
        self.assertEqual(plan["brief"].count("(assumed)"), len(plan["assumed"]))
        self.assertLessEqual({p.who for p in crew.POINTS} - {"field"}, set(experts.all_()))


class Finds(unittest.TestCase):
    def test_a_hunch_is_asked_for_in_plain_words(self):
        got = office.do(self.desk, {"do": "ask", "text": "What am I missing?", "room": None})
        self.assertIn("I guessed", got["how"])
        self.assertTrue(all(len(r) == 2 for r in got["rows"]))
        self.assertIsNone(office.do(self.desk, {"do": "ask", "text": "What am I missing?", "room": "expert:law"})["say"])  # Whoever knows the law sees no records.

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.desk = Desk(Path(cls.temp.name).resolve(), Policy(True), lambda: [], lambda model, consent: None)
        cls.desk.start({"name": "Orion", "sample": True})

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def beside(self, text, said="", room=None, **more):
        return office.do(self.desk, {"do": "beside", "text": text, "said": said, "room": room, **more})["finds"]

    def test_what_is_found_stands_in_the_records(self):
        read, money = office.reader(self.desk), office.money(self.desk)
        orders, owed = {o["id"]: o for o in read("orders")}, defaultdict(int)
        for i in read("invoices"):
            if i["status"] in ("late", "overdue"):
                owed[i["customer"]] += i["total"]
        found = finds.finds(self.desk, read, money)
        self.assertGreater(len(found), 3)
        for f in found:
            if f["id"].startswith("owes:"):
                o = orders[int(f["id"][5:])]
                self.assertIn(money(owed[o["customer"]]), f["say"])
                self.assertIn(money(o["total"]), f["say"])

    def test_two_at_most_and_only_what_touches_the_question(self):
        got = self.beside("Which supplier is late?", "Calder Titanium is late.")
        self.assertTrue(1 <= len(got) <= 2)
        self.assertIn("Calder Titanium", got[0]["say"])
        self.assertEqual(self.beside("When is the next holiday?", room="people"), [])
        self.assertEqual(self.beside("Who owes us money?", room="expert:law"), [])

    def test_what_is_sent_away_stays_away(self):
        first = self.beside("Who owes us money?")[0]
        self.assertNotIn(first["id"], [f["id"] for f in self.beside("Who owes us money?", drop=first["id"])])
        (self.desk.home / "ways.json").unlink()


def invoices(rule, days=700, each=9, seed=2):
    """Made-up invoices of six customers. `rule` says how likely each pays late."""
    pick, out, start = Random(seed), [], date(2024, 1, 1)
    for n, d in enumerate(range(0, days, each), 1):
        who = pick.choice("ABCDEF")
        due = start + timedelta(d + 30)
        paid = due + timedelta(pick.randint(3, 20) if pick.random() < rule[who] else -pick.randint(1, 10))
        out.append({"id": n, "customer": who, "day": str(start + timedelta(d)), "due": str(due), "paid": str(paid), "total": 100, "status": "paid"})
    return lambda name: out if name == "invoices" else []


class Record(unittest.TestCase):
    TODAY = date(2027, 1, 1)

    def test_who_really_knows_earns_it_and_luck_does_not(self):
        knows = finds.replay(invoices(dict(zip("ABCDEF", (.95, .95, .95, .05, .05, .05)))), self.TODAY)["invoice"]
        self.assertGreaterEqual(knows["odds"], finds.ENOUGH)
        self.assertGreater(knows["right"] / knows["of"], .85)
        fooled = sum(finds.replay(invoices(dict.fromkeys("ABCDEF", .4), seed=s), self.TODAY)["invoice"]["odds"] >= finds.ENOUGH for s in range(200))
        self.assertLessEqual(fooled / 200, .05)

    def test_a_prediction_uses_nothing_that_was_known_later(self):
        read = invoices(dict(zip("ABCDEF", (.9, .8, .7, .2, .1, .1))))
        whole = finds.replay(read, self.TODAY)["invoice"]["said"]
        for cut in (30, 50):  # Take away everything after a day, and what was said until then stays the same.
            some = [i for i in read("invoices")][:cut]
            part = finds.replay(lambda n: some if n == "invoices" else [], self.TODAY)["invoice"]["said"]  # noqa: B023
            self.assertEqual(part, [s for s in whole if s["id"] <= cut])

    def test_nobody_gets_what_is_not_on_the_list(self):
        with tempfile.TemporaryDirectory() as folder:
            desk = type("D", (), {"home": Path(folder)})()
            read = invoices(dict.fromkeys("ABCDEF", .4))
            for change in ("rules", "gate", "first:sales", "first:finance"):  # The last one is on the list, but isn't earned.
                with self.assertRaises(ValueError):
                    finds.decide(desk, change, True, read)
            good = invoices(dict(zip("ABCDEF", (.95, .95, .95, .05, .05, .05))))
            self.assertEqual(finds.offer(desk, good)["id"], "first:finance")
            finds.decide(desk, "first:finance", True, good)
            self.assertEqual(finds.held(desk)["on"], ["first:finance"])
            finds.decide(desk, "first:finance", False, good)
            self.assertEqual((finds.held(desk)["on"], finds.offer(desk, good)), ([], None))


if __name__ == "__main__":
    unittest.main()
