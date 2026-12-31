"""The office: who works where, whom a question is for, what HR works out, and that nobody else gets to read it. No model runs here."""

from datetime import date, datetime, timedelta
import json
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from apps import business, store
from apps.staff import Staff, federal
from launcher import architect, colleagues, desk, front, known, office, ontology, voice
from launcher.meter import here
from launcher.policy import Policy

ASKED = json.loads((Path(__file__).parent / "office.json").read_text())


def money(cents):
    return f"${cents / 100:,.2f}"


class Office(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.desk = desk.Desk(Path(cls.folder.name).resolve(), Policy(True), lambda: [], lambda model, consent: None)
        cls.desk.start({"name": "Orion", "sample": True})

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        self.models = []
        self.desk.agents.models = lambda: self.models

    def do(self, what, **more):
        return office.do(self.desk, {"do": what, **more})

    def test_every_department_has_somebody_who_says_what_waits(self):
        rooms = office.view(self.desk)["rooms"]
        self.assertEqual([r["name"] for r in rooms], ["Sales", "Stock", "Production", "Purchasing", "Finance", "HR", "Data", "Software", "Security"])
        self.assertEqual([r["who"] for r in rooms], [r["name"] for r in rooms])  # people talk to Mello, so no inner name shows
        for r in rooms:
            self.assertTrue(r["hello"] and r["good"] and r["never"], r["name"])
        overdue = sum(i["total"] for i in business.run(self.desk.file, "invoices", {}) if i["status"] in ("late", "overdue"))
        self.assertIn(office.money(self.desk)(overdue), next(r["hello"] for r in rooms if r["id"] == "finance"))

    def test_every_first_question_is_answered_where_it_is_offered(self):
        text = (Path(__file__).parent.parent / "launcher/page/office.js").read_text()
        asks = re.findall(r"'?([\w:]+)'?: '([^']+)'", re.search(r"const ASKS = \{(.*?)\};", text)[1])
        home = {d: r["id"] for r in office.rooms(self.desk) for d in r["drawers"]}
        self.assertGreater(len(asks), 12)
        for drawer, ask in asks:
            self.assertIn(drawer, home)
            if self.do("plan", text=ask)["plan"] or self.do("ask", text=ask)["say"]:
                continue
            self.assertIn(self.desk.say({"text": ask})["kind"], ("answer", "open"), ask)

    def sent(self, name):
        good = 0
        for text, who in ASKED[name]:
            plan = self.do("plan", text=text)
            good += (plan["room"] if plan["plan"] else self.do("where", text=text)["room"]) == who
        return good

    def test_a_question_finds_the_right_colleague_without_a_model(self):
        # Not a goal but what was measured. The third set was never fitted, so it is the one that says how good this is.
        for name, least in (("first", 63), ("second", 39), ("third", 23)):
            self.assertGreaterEqual(self.sent(name), least, name)

    def test_a_model_helps_only_where_the_words_dont_and_reads_only_the_question(self):
        seen = []

        def ask(app, model, request, *more):
            seen.append(request)
            return '{"who": "production"}'
        with patch.object(self.desk.meter, "ask", ask):
            self.assertIsNone(self.do("where", text="What is standing still?")["room"])  # No model is here.
            self.models = [{**here("far"), "place": "server", "remote": True}]
            self.assertIsNone(self.do("where", text="What is standing still?")["room"])
            self.assertEqual(seen, [])  # A question can name people, so it isn't sent anywhere.
            self.models = [here("small")]
            self.assertEqual(self.do("where", text="Who owes us money?")["room"], "finance")
            self.assertEqual(seen, [])
            self.assertEqual(self.do("where", text="What is standing still?")["room"], "production")
        told = json.dumps(seen)
        for name in [c["name"] for c in business.run(self.desk.file, "customers", {})] + ["Ana Ruiz"]:
            self.assertNotIn(name, told)
        for wrong in ('{"who": "the boss"}', "not json", '{"who": "nobody"}', "[]"):
            with patch.object(self.desk.meter, "ask", lambda *a, wrong=wrong: wrong):
                self.assertIsNone(self.do("where", text="What is standing still?")["room"], wrong)

    def test_only_hr_is_told_about_people(self):
        ask = "What does Ben earn, and who is off?"
        told = {r["id"]: office.reads(self.desk, r["id"], ask) for r in office.rooms(self.desk)}
        self.assertIn("$31.50", told["people"][3])
        for room, (reads, _, brief, private) in told.items():
            self.assertTrue(brief.startswith(f"You are {colleagues.NAME}") and "asked your specialist for" in brief and colleagues.TEAM[room].name not in brief, room)
            if room != "people":
                self.assertEqual(private, "")
                self.assertNotIn("Okafor", brief)
        self.assertEqual(told["people"][0], set())  # And HR reads nothing of the company's records.
        self.assertNotIn("31.50", office.reads(self.desk, "people", "When is the next holiday?")[3])  # Pay is told only if it was asked for.

    def test_what_hr_knows_never_leaves_this_computer(self):
        self.models = [{"id": "far", "label": "Far", "place": "server", "remote": True}]
        with self.assertRaisesRegex(ValueError, "stays on this computer"):
            front.spawn(self.desk, {"text": "How is the team doing with sick days?", "room": "people", "model": "far"})

    def test_no_record_or_query_of_the_company_holds_a_person(self):
        self.do("files", drawer="payroll")
        self.assertNotIn(b"Okafor", self.desk.file.read_bytes())
        self.assertEqual(self.desk.staff.file.stat().st_mode & 0o77, 0)
        self.assertFalse(set(office.STAFF) & set(business.OPERATIONS))
        for name in office.STAFF:
            self.assertEqual(ontology.THINGS[name].reads, ())

    def test_hr_answers_without_a_model(self):
        self.assertIn("$31.50 an hour", self.do("ask", text="What does Ben earn?")["say"])
        self.assertIn("payday", self.do("ask", text="When is payday?")["say"])
        self.assertIsNone(self.do("ask", text="Who owes us money?")["say"])
        self.assertIsNone(self.do("ask", text="Tell me a joke", room="people")["say"])

    def test_what_is_asked_most_is_answered_from_the_records(self):
        read = lambda name: business.run(self.desk.file, name, {})  # noqa: E731
        ready = next(n["orders"] for n in read("summary")["needs"] if n["kind"] == "ship")
        said = self.do("ask", text="What can ship today?")
        self.assertEqual((said["room"], len(said["rows"])), ("sales", len(ready)))
        stops = self.do("ask", text="Which machine stops most?")
        self.assertEqual(stops["room"], "production")
        self.assertIn(stops["rows"][0][0], stops["say"])
        late = [p for p in read("purchases") if p["status"] == "open" and p["late"]]
        self.assertEqual(len(self.do("ask", text="Which supplier is late?")["rows"]), len(late))
        soon = (date.today() + timedelta(7)).isoformat()  # By the buying plan, which knows what is on its way and how late it usually comes.
        names = {m["id"]: m["name"] for m in read("materials")}
        need = [m for m in self.desk.supply.view()["materials"] if m["plan"] and (m["plan"].get("by") or "9") <= soon]
        self.assertEqual({r[0] for r in self.do("ask", text="What should we order next?")["rows"]}, {names[m["id"]] for m in need[:8]})
        for other in ("What should we order for the party?", "Ship order 47", "Which machine is newest?"):
            self.assertIsNone(self.do("ask", text=other)["say"], other)

    def test_what_a_boss_asks_first_needs_no_model(self):
        read = lambda name: business.run(self.desk.file, name, {})  # noqa: E731
        today = self.do("ask", text="What should I do today?")
        self.assertEqual(len(today["rows"]), len(read("summary")["needs"]) - 1 - sum(n["kind"] not in known.NEEDS for n in read("summary")["needs"]))
        why = self.do("ask", text="Why does Mill 2 keep stopping?")
        since = f"{datetime.now() - timedelta(90):%Y-%m-%d}"
        mine = [s["reason"] for s in read("stops") if s["machine"] == "Mill 2" and s["began"] >= since]
        first = max(set(mine), key=mine.count)
        self.assertIn(f"“{first}” stopped Mill 2 most: {mine.count(first)} of {len(mine)} times", why["say"])
        self.assertEqual(why["room"], "production")
        month = f"{datetime.now():%Y-%m}"
        made = self.do("ask", text="Are we profitable?")
        self.assertEqual(made["rows"][1][1], office.money(self.desk)(sum(b["total"] for b in read("invoices") if b["day"].startswith(month))))
        self.assertIn("these records can’t say", made["how"])
        late = [b for b in read("invoices") if b["status"] in ("late", "overdue")] + [j for j in read("work_orders") if j["status"] == "late"] + [p for p in read("purchases") if p["status"] == "open" and p["late"]]
        self.assertTrue(self.do("ask", text="What is late?")["say"].startswith(f"{len(late)} "))
        self.assertIsNone(self.do("ask", text="Why are sales down?")["say"])  # That isn't about a machine.
        self.assertIn("Mello", voice.chat("Who are you?"))

    def test_the_file_of_hr_gets_copies_of_its_own(self):
        office.staff(self.desk)
        self.desk.copies()
        copies = store.backups(self.desk.staff.file)
        self.assertEqual(len(copies), 1)
        self.assertNotEqual(store.folder(self.desk.staff.file), store.folder(self.desk.file))
        self.assertIn("staff", {s[0] for s in self.desk.care.stores()})

    def test_departments_can_be_changed(self):
        self.addCleanup((self.desk.home / "office.json").unlink, missing_ok=True)
        rooms = {r["name"]: r for r in self.do("add", name="Quality")["rooms"]}
        new = rooms["Quality"]["id"]
        self.assertEqual(rooms["Quality"]["who"], "Quality")
        self.do("move", drawer="machine", room=new)
        self.assertEqual(self.do("where", text="Which machine stops most?")["room"], new)
        self.do("who", room=new, name="Ada")
        self.do("brief", room=new, text="We measure every tenth piece.")
        reads, _, brief, _ = office.reads(self.desk, new)
        self.assertIn("machines", reads)
        self.assertTrue("asked Ada" in brief and "every tenth piece" in brief)
        with self.assertRaises(ValueError):
            self.do("remove", room=new)  # It still has a drawer.

    def test_an_agent_is_explained_before_anything_is_built(self):
        plan = self.do("plan", text="Build an agent for a dental office")
        self.assertEqual(plan["room"], "software")
        p = plan["plan"]
        self.assertEqual([s["who"] for s in p["steps"]][-3:], ["gate", "person", "records"])
        self.assertTrue(p["hurts"] and p["why"] and p["fails"] and p["needs"] and p["build"])
        self.assertLess(p["worth"]["low"], p["worth"]["high"])
        self.assertIsNone(p["model"]["get"])  # A fixed rule does this one, and it says so.
        mail = self.do("plan", text="I want a bot that sorts our emails")["plan"]
        self.assertEqual((mail["way"], bool(mail["model"]["get"])), ("model", True))
        self.models = [here("qwen3.5:4b")]
        self.assertIsNone(self.do("plan", text="I want a bot that sorts our emails")["plan"]["model"]["get"])
        self.assertIn("ways", self.do("plan", text="I need an agent")["plan"])
        for other in ("Who owes us money?", "How do agents work?", "Restart Mill 2"):
            self.assertIsNone(self.do("plan", text=other)["plan"], other)
        self.assertIsNone(self.do("plan", text="sort our emails")["plan"])
        self.assertEqual(self.do("plan", text="sort our emails", room="software")["plan"]["name"], "Sorting what comes in")

    def test_every_trade_gets_a_plan(self):
        for trade in ("a law firm", "a trucking company", "a bakery", "a hospital", "a school", "HVAC", "a hotel", "a bank", "construction"):
            p = architect.plan(self.desk, f"Build an agent for {trade}")
            self.assertTrue(p.get("steps"), trade)
            self.assertIn(p["way"], architect.WAYS)

    def test_what_is_written_on_a_page_is_found_in_the_records(self):
        customer = business.run(self.desk.file, "customers", {})[0]["name"]
        found = self.do("look", text=f"Hi, this is {customer} about invoice 30 and order #47.")["things"]
        self.assertEqual({(t["kind"]) for t in found}, {"customer", "invoice", "order"})
        self.assertEqual(self.do("look", text="Nothing of ours is in here.")["things"], [])
        with self.assertRaises(ValueError):
            self.do("look", text="x" * 20001)


class People(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.day = date(2026, 12, 30)
        self.staff = Staff(Path(self.folder.name) / "staff.sqlite", lambda: self.day)

    def hire(self, name="Ana", paid="hourly", pay="20", started="2025-01-01", days=10, team="Shop"):
        self.staff.do({"what": "person", "name": name, "team": team, "paid": paid, "pay": pay, "started": started, "days": days})
        with self.staff.open() as db:
            return db.execute("SELECT id FROM people WHERE name=?", (name,)).fetchone()[0]

    def pay(self, name="Ana"):
        with self.staff.open() as db:
            r = self.staff.payroll(db)
        return next(x for x in r["rows"] if x["name"] == name), r

    def test_federal_holidays_as_the_government_lists_them(self):
        # https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/
        self.assertEqual([str(d)[5:] for d, _ in federal(2026)], ["01-01", "01-19", "02-16", "05-25", "06-19", "07-03", "09-07", "10-12", "11-11", "11-26", "12-25"])
        self.assertEqual([str(d)[5:] for d, _ in federal(2027)], ["01-01", "01-18", "02-15", "05-31", "06-18", "07-05", "09-06", "10-11", "11-11", "11-25", "12-24"])
        self.assertEqual(str(federal(2028)[0][0]), "2027-12-31")

    def test_overtime_counts_by_the_week(self):
        who = self.hire()
        with self.staff.open() as db:
            first, last, pay = self.staff.period(db)
        self.assertEqual((first.weekday(), last.weekday(), (last - first).days), (0, 6, 13))  # Whole weeks, or overtime would be cut in two.
        self.assertGreaterEqual((pay - last).days, 4)
        for week, hours in ((0, 10), (7, 6)):  # 50 hours and then 30 are 10 hours of overtime, although they are 80 together.
            for n in range(5):
                self.staff.do({"what": "hours", "id": who, "day": str(first + timedelta(week + n)), "hours": hours})
        row, _ = self.pay()
        off = row["off"] // 60
        self.assertEqual((row["minutes"], row["over"]), (80 * 60, 10 * 60))
        self.assertEqual(row["gross"], (80 + off) * 2000 + 10 * 1000)

    def test_a_salary_is_split_into_equal_parts_and_a_late_start_gets_its_share(self):
        self.hire("Bo", "yearly", "52,000")
        with self.staff.open() as db:
            first, last, _ = self.staff.period(db)
        self.hire("Cy", "yearly", "52,000", started=str(first + timedelta(7)))
        self.assertEqual(self.pay("Bo")[0]["gross"], 200000)
        self.assertEqual(self.pay("Cy")[0]["gross"], 100000)

    def test_leave_counts_working_days_and_only_once_a_person_approved_it(self):
        who = self.hire()
        self.staff.do({"what": "leave", "id": who, "first": "2026-12-21", "last": "2026-12-27"})  # Christmas and the weekend don't count.
        ask = lambda: self.staff.answer("How many vacation days does Ana have left?", money)["say"]  # noqa: E731
        self.assertIn("10 days", ask())
        self.staff.do({"what": "approved", "id": 1})
        self.assertIn("6 days", ask())
        with self.assertRaisesRegex(ValueError, "already has leave"):
            self.staff.do({"what": "leave", "id": who, "first": "2026-12-24"})
        self.staff.do({"what": "asked", "id": 1})
        self.assertIn("10 days", ask())

    def test_two_of_one_team_away_together_are_pointed_out(self):
        for n, name in enumerate(("Ana", "Bo")):
            self.staff.do({"what": "leave", "id": self.hire(name), "first": "2027-01-11", "last": "2027-01-12"})
        said = self.staff.answer("Any leave requests?", money)
        self.assertIn("2 requests wait", said["say"])
        self.assertIn("Bo of the same team is away too", said["rows"][0][1])

    def test_questions_in_plain_words(self):
        self.hire()
        for text, part in (("When is the next holiday?", "New Year’s Day"), ("Are we closed on Presidents’ Day?", "February 15, 2027"), ("Who is off today?", "Nobody is away"), ("How many people work here?", "1 person works here"),
                           ("Did Ana work overtime?", "Ana didn’t work over 40 hours"), ("What does Ana make?", "$20.00 an hour"), ("When is payday?", "January 8, 2027")):
            self.assertIn(part, self.staff.answer(text, money)["say"], text)
        both = self.staff.answer("When is payday, and who owes us money?", money)["say"]
        self.assertIn("The next payday is", both)
        self.assertIn("“who owes us money” isn’t in my file", both)
        for text in ("Who owes us money?", "Build an agent", "What is running low?", ""):
            self.assertIsNone(self.staff.answer(text, money), text)

    def test_a_company_can_have_its_own_holidays(self):
        self.staff.do({"what": "holiday", "day": "2026-12-31", "name": "Inventory day"})
        self.assertIn("The next one is Inventory day", self.staff.answer("When is the next holiday?", money)["say"])
        self.staff.do({"what": "holiday", "day": "2027-01-01", "name": "New Year’s Day", "open": True})
        with self.staff.open() as db:
            self.assertEqual(list(self.staff.closed(db, date(2026, 12, 30), date(2027, 1, 5)).values()), ["Inventory day"])

    def test_what_makes_no_sense_is_refused(self):
        who = self.hire()
        for body in ({"what": "person", "name": "Ana", "team": "Shop", "paid": "hourly", "pay": "5"}, {"what": "person", "name": "Di", "team": "Shop", "paid": "hourly", "pay": "-5"}, {"what": "person", "name": "Di", "team": "Shop", "paid": "weekly", "pay": "5"},
                     {"what": "person", "name": "Di", "team": "Shop", "paid": "hourly", "pay": "nan"}, {"what": "hours", "id": who, "day": "2026-12-01", "hours": 25}, {"what": "hours", "id": who, "day": "soon", "hours": 5}, {"what": "leave", "id": who, "first": "2027-02-02", "last": "2027-01-01"},
                     {"what": "leave", "id": 99, "first": "2027-02-02"}, {"what": "approved", "id": 99}, {"what": "drop"}, {}):
            with self.assertRaises(ValueError, msg=body):
                self.staff.do(body)


if __name__ == "__main__":
    unittest.main()
