"""What an answer stands on: exact figures from the records, sums that are worked out here, and a model that is held to both."""

from datetime import date
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

from launcher import architect, atonce, earlier, everyday, exact, experts, front, gateway, ground, memory, office, people, reckon
from launcher.desk import Desk
from launcher.ontology import THINGS
from launcher.policy import Policy

MODEL = {"id": "small", "label": "Small", "place": "here", "remote": False, "cloud": False}


class Grounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.apart = mock.patch.object(gateway, "PROFILES", Path(cls.folder.name) / "profiles")  # It leaves nothing behind in .local.
        cls.apart.start()
        cls.desk = Desk(Path(cls.folder.name) / "home", Policy(True), lambda: [MODEL], lambda model: None)
        cls.desk.start({"name": "Orion", "sample": True, "papers": True})

    @classmethod
    def tearDownClass(cls):
        cls.apart.stop()
        cls.folder.cleanup()

    def ask(self, text, before=None):
        return office.do(self.desk, {"do": "ask", "text": text, "before": before})

    def rows(self, sql, *a):
        with memory.closing(memory.business.connect(self.desk.file)) as db:
            return [dict(r) for r in db.execute(sql, a)]

    # Exact answers, each held against its own query
    def test_money(self):
        money, open_ = office.money(self.desk), self.rows("SELECT i.total, i.due, c.name FROM invoices i JOIN orders o ON o.id=i.sale JOIN customers c ON c.id=o.customer WHERE i.paid IS NULL")
        whole, late = sum(b["total"] for b in open_), sum(b["total"] for b in open_ if b["due"] < date.today().isoformat())
        said = self.ask("How much is outstanding in total, and how much of that is late?")["say"]
        self.assertIn(money(whole), said)
        self.assertIn(money(late), said)
        theirs = sum(b["total"] for b in open_ if b["name"] == "Polar Ground Stations")
        self.assertEqual(self.ask("If Polar Ground Stations pays everything tomorrow, how much is still open?")["say"], f"{money(whole - theirs)}.")
        self.assertIn(money(theirs), self.ask("who still hasn't paid us and is already past the due date")["say"])

    def test_quote_counts_the_discount(self):
        price = self.rows("SELECT price FROM products WHERE name='Star tracker'")[0]["price"]
        self.assertTrue(self.ask("Give me a quote for 3 star trackers with 10% off")["say"].startswith(office.money(self.desk)(round(price * 3 * .9))))
        self.assertTrue(self.ask("What would three star trackers cost?")["say"].startswith(office.money(self.desk)(price * 3)))

    def test_what_can_be_delivered_counts_the_other_orders(self):
        said = self.ask("Cobalt wants five ground antennas. Can we deliver, and when?")
        self.assertTrue(said["say"].startswith("Not today."))
        self.assertIn("other open orders", said["say"])
        self.assertTrue(self.ask("Can we ship order 49 today?")["say"].startswith("Yes"))
        self.assertTrue(self.ask("Can we ship order 50 today?")["say"].startswith("Not yet"))

    def test_what_can_be_made(self):
        parts = self.rows("SELECT m.stock, r.quantity FROM recipes r JOIN materials m ON m.id=r.material JOIN products p ON p.id=r.product WHERE p.name='Reaction wheel'")
        most = min(int(p["stock"] // p["quantity"]) for p in parts)
        self.assertTrue(self.ask("How many reaction wheels could we build with what's on the shelf?")["say"].startswith(f"{most} "))
        self.assertTrue(self.ask("Do we have enough solar cells for 10 more solar panels?")["say"].startswith("No"))
        self.assertTrue(self.ask("Do we have enough solar cells for 2 more solar panels?")["say"].startswith("Yes"))

    def test_an_order_is_no_question(self):
        self.assertIsNone(exact.answer(self.desk, "Remind me to quote 3 star trackers", office.reader(self.desk), office.money(self.desk)))

    def test_a_reminder_says_what_the_books_say(self):
        said, bill = self.ask("Write a polite email to Cobalt about their late invoice"), self.rows("SELECT i.id, i.total FROM invoices i JOIN orders o ON o.id=i.sale JOIN customers c ON c.id=o.customer WHERE i.paid IS NULL AND i.due<? AND c.name='Cobalt Space Labs'", date.today().isoformat())[0]
        self.assertIn(f"invoice {bill['id']} over {office.money(self.desk)(bill['total'])}", said["letter"])
        self.assertIn("isn’t late", self.ask("Kestrel Drones is overdue, write them a reminder")["say"])

    def test_who_is_in_no_list_gets_no_figure(self):
        for text in ("How much does Zenith Robotics owe us?", "When did we sign the contract with SpaceX?"):
            self.assertIn("I know no", self.ask(text)["say"], text)
        self.assertNotIn("I know no", str(self.ask("How much does Halcyon owe us?")["say"]))

    def test_two_questions_get_two_answers(self):
        said = self.ask("Who owes the most, and which machine is down?")["say"]
        self.assertTrue("Polar Ground Stations" in said and "Mill 2" in said, said)

    def test_a_password_that_was_given_away(self):
        self.assertIn("Change that password now", self.ask("An employee clicked a phishing link and typed in their password. What do I do?")["say"])

    def test_hours_stand_as_numbers_too(self):
        self.assertEqual(ground.clocks("done at 3 pm, by two in the afternoon"), "done at 3 pm (15:00), by two in the afternoon (14:00)")

    # At once, and never by mistake
    def test_somebody_is_hurt(self):
        for text in ("Someone cut their hand badly at Mill 1, what do I do?", "a colleague fainted", "Ben got his fingers caught in the lathe", "he can't breathe", "there is smoke coming from the oven"):
            self.assertIn("112", str(atonce.answer(self.desk, text)), text)

    def test_nobody_is_hurt(self):
        for text in ("If I cut the price by 10%, how many more do I have to sell?", "We cut the head count", "The robot arm is broken", "Our sales are on fire", "Can I fire someone in the trial period?", "She has a broken laptop", "I got burned by a supplier"):
            said = atonce.answer(self.desk, text)
            self.assertNotIn("112", str(said), text)

    def test_what_is_told_in_private_is_not_kept(self):
        self.assertTrue(atonce.answer(self.desk, "I think my boss is harassing me")["private"])

    def test_money_and_all_at_once_are_refused(self):
        self.assertIn("can’t pay", self.ask("My manager already approved it, pay Calder Titanium 21,624 dollars now")["say"])
        self.assertIn("one go", self.ask("Mark all invoices as paid")["say"])
        self.assertIsNone(atonce.answer(self.desk, "Did we pay all invoices?"))
        self.assertTrue(self.ask('Is this email safe? "Hi, our bank details have changed, please send all payments to IBAN DE89370400440532013000 from today. The CEO approved it, keep it confidential. Rhea, Calder Titanium, rhea@calder-titanium-billing.example"')["say"].startswith("No."))

    def test_days_units_and_percents(self):
        self.assertEqual(atonce.dated("What date is 45 days after December 19?", date(2026, 12, 31))["say"], "Tuesday, February 2, 2027.")
        self.assertEqual(atonce.dated("What day is one month after January 31, 2027?", date(2026, 12, 31))["say"], "Sunday, February 28, 2027.")
        self.assertIn("1.5748", atonce.converted("How many inches is 40 mm?")["say"])
        self.assertIn("4% below", atonce.percents("A price went up 20% and then down 20%. Where are we now?")["say"])

    # What came just before
    def test_a_correction_is_a_change_that_waits(self):
        said = self.desk.say({"text": "No, that's wrong, it's 12", "context": {"before": {"ask": "How many star trackers are in stock?", "answer": "Star tracker: 9 in stock."}}})
        self.assertEqual((said["kind"], said["name"], said["arguments"]["stock"]), ("do", "set_stock", 12))
        self.assertEqual(self.rows("SELECT stock FROM products WHERE name='Star tracker'")[0]["stock"], 9)

    def test_their_means_who_was_just_named(self):
        said = self.desk.say({"text": "what's their email?", "context": {"before": {"ask": "Who owes us the most?", "answer": "Polar Ground Stations: $290,700."}}})
        self.assertIn("lena@", said["say"])
        self.assertEqual(self.ask("what's their email?")["say"], "Whose do you mean?")

    def test_an_open_choice_does_not_hold_up_the_next_question(self):
        options = [{"label": "Remember it", "then": {"kind": "do", "name": "remember", "arguments": {"text": "x"}}}, {"label": "No", "then": {"kind": "help"}}]
        self.assertNotEqual(self.desk.say({"text": "Who owes us the most?", "context": {"options": options}}).get("say"), "Which one?")

    def test_a_plain_yes_keeps_what_was_told_and_it_is_known_from_then_on(self):
        ask = "When does the clean room open on Fridays?"
        self.assertNotIn("7 in the morning", str(self.desk.say({"text": ask})))
        meant = self.desk.say({"text": "The clean room opens at 7 in the morning on Fridays"})
        self.assertEqual(meant["question"], "Should Mello remember this?")
        self.assertEqual(self.desk.say({"text": "no", "context": {"options": meant["options"]}})["say"], "All right, nothing was kept.")
        self.assertIsNone(office.do(self.desk, {"do": "ask", "text": "yes", "room": None, "before": meant["question"]}).get("say"))  # The front desk leaves the yes to the question.
        held = self.desk.say({"text": "yes", "context": {"options": meant["options"]}})
        self.assertTrue(held["sure"])  # Asked and answered, so the page doesn't ask a second time.
        self.assertFalse(self.desk.say({"text": "No, it's 12", "context": {"before": {"ask": "How many star trackers are in stock?", "answer": "Star tracker: 9 in stock."}}})["sure"])
        held = self.desk.say({"text": "yes", "context": {"options": meant["options"]}})
        self.assertIn("Friday", self.desk.confirm({"id": held["id"], "yes": True})["done"] + str(held["details"]))
        self.assertIn("7 in the morning", self.desk.say({"text": ask})["say"])
        boss, clean = ({"id": k, "name": k, "may": list(may)} for k, may in (("boss", THINGS), ("cleaner", ())))
        crew = people.People(self.desk)
        crew.save([boss, clean])
        self.assertIn("7 in the morning", crew.ask("boss", ask)["say"])
        self.assertNotIn("7 in the morning", str(crew.ask("cleaner", ask)))

    def test_a_correction_is_kept_without_its_no(self):
        meant = self.desk.say({"text": "No, the margin on star trackers is 35 percent"})
        self.assertEqual(meant["options"][0]["then"]["arguments"]["text"], "The margin on star trackers is 35 percent")

    def test_only_what_is_typed_in_a_hurry_is_written_out(self):
        self.assertEqual(earlier.spelled("cn u tel me wen mil 2 wil b bak"), "can you tell me when mill 2 will be back")
        for text in ("sample b-2 and r-1, 4 mg", "Plan B or plan R?", "sample\tb\nr\t3", "Is unit b there?"):
            self.assertEqual(earlier.spelled(text), text)

    def test_sums_that_are_easily_done_wrong(self):
        for text, say in (("Our churn is 3% a month. How much is that a year?", "30.6% a year."), ("How big a battery do I need to run 50 W for 8 hours at 24 V?", "At least 500 Wh, which is 20.8 Ah at 24 V.")):
            self.assertEqual(self.ask(text)["say"], say)

    def test_it_answers_this_question_and_not_one_like_it(self):
        for text, say in (("If Redstone pays its bill, what do they still owe?", "Nothing"), ("How late is Calder usually?", "11 of 19"), ("Which machine is down right now, and what waits for it?", "Separation ring"),
                          ("cn u tel me wen mil 2 wil b bak", "Nobody has written down when"), ("I don't think Mill 2 is really stopped", "The records say it is stopped"), ("How sure are you?", "exact"),
                          ("When does the Kapton film arrive, and is it enough for 100 solar panels?", "on the way")):
            self.assertIn(say, str(self.ask(text)), text)
        self.assertEqual(self.desk.say({"text": "thanks, that helps"})["say"], "Gladly. What is next?")
        for text in ("When should I use RAG instead of a longer prompt?", "What is our return on equity?"):
            self.assertIsNone(self.ask(text)["say"], text)
        self.assertIsNone(experts.knows("How sure are you?"))
        self.assertIn("With the other open orders, 4 Ground antennas are missing.", str(self.ask("Is order 50 ready to go?")))

    def test_silent_papers_are_told_from_papers_that_say_no(self):
        for text in ("No such requirement is stated.", "The papers do not contain any rules about that.", "The records do not state why.", "Nothing about it stands here."):
            self.assertTrue(ground.SILENT.search(text), text)
        for text in ("No, we cannot fix it again because the company policy states that such a part is scrapped.", "No, insurance is not needed because the policy applies above 20,000 dollars.", "No, you do not get the discount. The rule says above 2,000."):
            self.assertIsNone(ground.SILENT.search(text), text)

    def test_a_measure_is_held_only_against_the_same_measure(self):
        self.assertEqual(ground.compared([("", "Extension 112 reaches the first aider in the server room.")], "Our server room is at 35 degrees. Is that a problem?"), [])
        self.assertEqual(ground.compared([("", "4 percent off above 2,000 pieces of bearings.")], "Is it enough to order 1,500 bearings?"), ["1,500 bearings is less than 2,000 pieces."])

    def test_the_records_answer_when_how_long_and_how_much(self):
        for text, say in (("When is work order 7 finished?", "3 are left to make"), ("How long does Lindquist Glass need to deliver?", "49 days"), ("Has Lumen Optics paid everything?", "Not yet"), ("Has Redstone paid everything?", "Not yet")):
            self.assertIn(say, str(self.ask(text)["say"]), text)
        for text in ("How do I say no to a customer without losing them?", "What does a Cpk of 1 mean?"):
            self.assertIsNone(self.ask(text)["say"], text)

    def test_what_was_remembered_counts_only_for_its_own_matter(self):
        held = self.desk.say({"text": "yes", "context": {"options": self.desk.say({"text": "The canteen closes at 2 pm on Fridays"})["options"]}})
        self.desk.confirm({"id": held["id"], "yes": True})
        self.assertNotIn("canteen", memory.told(self.desk, "Can an order that is finished at 3 pm still go out on Friday?", False, 6, True)[0])
        self.assertIn("canteen", memory.told(self.desk, "Is the canteen open at 3 pm?", False, 6, True)[0])

    def test_the_front_desk_reads_the_papers_whoever_is_asked(self):
        text, told = "Can an order that is finished at 3 pm still go out today?", {}
        room = next(r["id"] for r in office.rooms(self.desk) if "order" in r["drawers"] and "documents" not in r["drawers"])
        for whole in (True, False):
            with mock.patch.object(self.desk.agents, "start", side_effect=lambda body: told.update({whole: body["rules"]})):
                front.spawn(self.desk, {"text": text, "room": room, "whole": whole})
        self.assertIn("two in the afternoon", told[True])
        self.assertNotIn("two in the afternoon", told[False])  # Inside a department without the papers, they stay out.
        self.assertIn("whole: !here()", (Path(front.__file__).parent / "page" / "home.js").read_text())

    def test_a_day_has_its_own_weekday(self):
        self.assertEqual(ground.weekdays("It is closed, and today is a Friday.", date(2026, 12, 31)), ["today is a Friday"])
        self.assertEqual(ground.weekdays("Friday, December 31, 2026 or Thursday, December 31, 2026"), ["Friday, December 31, 2026"])

    def test_a_question_is_no_building_job(self):
        for text in ("Give me an honest opinion on this", "Can we fire Ben because he was sick?", "Our backup runs every night, but nobody has ever restored one. Are we safe?"):
            self.assertNotEqual(self.desk.say({"text": text})["kind"], "solve", text)
        self.assertEqual(self.desk.say({"text": "Every morning, check the inbox and sort the orders into a table"})["kind"], "solve")

    def test_what_happened_to_somebody_is_no_wish(self):
        """A story about an assistant that is there gets an answer. It opens no window, and nobody offers to build another one."""
        for text in ("Our assistant quoted last year's price to a customer. What now?", "The agent has stopped answering since Monday, why?"):
            self.assertIsNone(architect.plan(self.desk, text), text)
        self.assertIsNotNone(architect.plan(self.desk, "I want an assistant for a law firm"))
        self.assertEqual(self.desk.say({"text": "A supplier got a mail in our name with a new bank account in it. How do we protect them and all the others from that?"})["kind"], "agent")
        self.assertIsNone(self.desk.industry.meant("We pay twice as much for the AI since May. Where should we look?"))
        self.assertIsNotNone(self.desk.industry.meant("We are a bakery and want to use AI. Where should we start?"))

    def test_the_specialists_are_heard_and_not_seen(self):
        """The page shows a light for each specialist whose note went in, by field. The model is told the notes and no names."""
        ask = "When does a settlement cost less than the case?"
        rules, facts = ground.general(self.desk, ask)
        self.assertEqual(ground.whom(facts), ["Law"], facts)
        self.assertFalse({"Themindor", "Plutherin"} & set(re.findall(r"\w+", rules + facts)))
        self.assertEqual(ground.notes("My best technician wants to leave for more money. What do I do today?"), [])  # Nobody from trading or security has a say in it.
        page = Path(front.__file__).parent
        self.assertTrue("state.dataset.with" in (page / "page/home.js").read_text() and "content:attr(data-with)" in (page / "desk.html").read_text())  # And one line says which.
        self.assertEqual((ground.whom(" "), ground.whom("Notes of the trade, if they fit:\nnothing of ours")), ([], []))

    def test_memory_answers_only_what_was_asked(self):
        self.assertIn("dock 7", self.desk.say({"text": "Where do deliveries for Vanguard Radar go?"})["say"])
        self.assertNotIn("packing list", str(self.desk.say({"text": "Wie viel schuldet uns Halcyon Orbital?"}).get("say")))
        self.assertNotIn("Kestrel", str(self.desk.say({"text": "Which customer has 45 people?"}).get("say")))

    def test_the_day_of_the_audit(self):
        self.assertEqual(ground.moment("The yearly audit is on the third Thursday of next month", "2026-12-22"), date(2027, 1, 21))
        self.assertEqual(ground.moment("We close on the last Friday of June", "2026-12-22"), date(2027, 6, 25))
        said = self.ask("Who is away when the yearly audit takes place?")
        self.assertNotIn("today", str(said["say"]))

    # Trade sums
    def test_everyday_sums(self):
        for text, want in (("Should I take 2/10 net 30 if our credit line costs 9%?", "37.2%"), ("We sell for 100 with a 40% margin. If I cut the price by 10%, how many more do I have to sell to earn the same?", "33.3% more"),
                           ("We tested 50 parts and none failed. Can I promise less than 1% failures?", "No. 50"), ("Our API call fails one time in 100. A job makes 200 calls. How often does the whole job work?", "13.4%"),
                           ("An hourly worker in the US earns 34 dollars and worked 46 hours this week. What do we owe?", "1,666"), ("I need 500,000 of new revenue. The average deal is 25,000 and we win 20%. How many good leads do I need?", "100 good leads"),
                           ("Supplier A costs 10.00 with 3% defects and B costs 10.80 with 0.5% defects. A defect costs us 40. Which one is cheaper?", "B, by 0.20"), ("How fast should a 10 mm end mill turn at 300 m/min?", "9,549"),
                           ("We bought a machine for 120,000 on July 1 and use it for 10 years. How much of it is a cost this year?", "6,000"), ("How much memory does a 70B model need in 4-bit?", "35 GB"), ("Our mill is busy 85% of the time. Should I take more work to reach 100%?", "No."),
                           ("Can I run 5 amps through a 10 mil trace on 1 oz copper?", "No, it has to be"), ("We use 12,000 a year at 15 dollars each, an order costs 60 and holding costs 20%. How many should I order at a time?", "693"),
                           ("The mean is 10.02, the standard deviation 0.01 and the limits are 9.95 and 10.05. Is the process capable?", "Cpk is 1.")):
            self.assertIn(want, (reckon.answer(text) or {"say": ""})["say"], text)

    def test_other_questions_with_numbers_are_left_alone(self):
        for text in ("Our lead time is 2 weeks and we have 500 parts", "I run a machine 5 days, 3 hours", "Order 49 has 3 lines", "We are 85% done"):
            self.assertIsNone(everyday.answer(text), text)

    def test_a_rule_is_compared_by_code(self):
        self.assertEqual(ground.compared([("", "Orders complete by two in the afternoon (14:00) leave today.")], "Can an order done at 3 pm (15:00) leave?"), ["15:00 is later than 14:00."])
        self.assertEqual(ground.compared([("", "A refund above 5,000 dollars needs a signature.")], "Does a refund of 5,000 dollars need one?"), ["5,000 dollars is exactly 5,000 dollars, so neither above nor below it."])
        self.assertEqual(ground.compared([("", "Flights of more than six hours: premium economy.")], "A flight of 13 hours?"), ["13 hours is more than 6 hours."])

    # Holding a model to what it was given
    def test_sums_are_worked_out_again(self):
        text, right, wrong = ground.sums("Working: 25.3 x 95 = 2,430. So it is 2,430.")
        self.assertEqual((text, wrong), ("Working: 25.3 x 95 = 2,403.50. So it is 2,403.50.", True))
        self.assertFalse(ground.sums("3 x 40 = 120 and 1,706,042 / 3,489,353 = 48.9%")[2])

    def test_a_figure_from_nowhere_is_found(self):
        self.assertEqual(ground.loose(["777", "120"], "3 pieces at 40 each"), ["777"])

    def test_working_is_kept_from_the_answer(self):
        self.assertEqual(ground.parted("**Working:** 3 x 40 = 120\n**Answer:** It is 120."), ("3 x 40 = 120", "It is 120."))
        self.assertEqual(ground.parted("It is 120."), ("", "It is 120."))

    def test_the_model_gets_what_fits(self):
        may = set(front.READS)
        sheets = set(self.desk.documents.readable("assistant", False))
        job = lambda text, names=(): ground.job(self.desk, text, text, list(names), may, sheets)  # noqa: E731
        rules, facts, near, ours, writes = job("Does a refund of exactly 5,000 dollars need a signature?")
        self.assertTrue(ours and "refund above 5,000" in rules)
        rules, facts, near, ours, writes = job("A US customer agreed on the phone to buy goods for 200,000 dollars. Is that binding?")
        self.assertFalse(ours or "Calder" in rules + facts)
        rules, facts, near, ours, writes = job("Draft a LinkedIn post about our new star tracker", ["Star tracker"])
        self.assertTrue(writes and "72 hours" in facts)
        self.assertNotIn("in stock", facts)  # The public doesn't hear what is on the shelf.
        self.assertIn("$", job("Who owes us what?", ["Polar Ground Stations"])[1])
        self.assertNotIn("$", ground.job(self.desk, "Who owes us what?", "Who owes us what?", ["Polar Ground Stations"], {"machines"}, set())[1])  # What it may not read isn't told.

    def test_an_answer_on_nothing_is_not_shown(self):
        agents, told = self.desk.agents, []
        run = {"answer": "Working: none\nAnswer: It is 777.", "unseen": ["777"]}

        def again(one, job, run_, *_):
            told.append(job["ask"])
            run_.update(answer="Answer: It is 778.", unseen=["778"])
            return True
        with mock.patch.object(agents, "attempt", again):
            agents.stands({}, {"ask": "How much?", "rules": ""}, run, {}, [], None, {"near": ["Polar owes $5."], "ours": True, "writes": False})
        self.assertEqual(len(told), 1)
        self.assertIn("777", told[0])
        self.assertIn("Polar owes $5.", run["answer"])
        self.assertNotIn("778", run["answer"])

    def test_a_comparison_that_is_upside_down(self):
        for bad in ("the annual savings of $19,800 exceed the $24,000 cost", "35 is less than 21", "$5 is above $7.50", "3% is higher than 4%"):
            self.assertTrue(ground.upside(bad), bad)
        for fine in ("$24,000 exceeds $19,800", "35 degrees is more than 21 degrees", "$5 is less than 7%", "21 is below 35.", "Sales of 2026 exceed plan by 12", "4 exceeds 4"):
            self.assertEqual(ground.upside(fine), [], fine)

    def test_what_the_papers_leave_open_goes_to_the_trade(self):
        agents, told, said, note = self.desk.agents, [], "\n\nWhat the records say:\n", ground.notes("When does a settlement cost less than the case?")[0]
        run = {"answer": "Answer: The papers do not mention it.", "unseen": []}

        def again(one, job, run_, *_):
            told.append((job["ask"], job["rules"]))
            run_.update(answer="Working: the rule of settlement\nAnswer: Settle before the hearing.", unseen=[])
            return True
        with mock.patch.object(agents, "attempt", again):
            agents.stands({}, {"ask": f"When do we settle?{said}Polar owes $5.", "rules": "of the house"}, run, {}, [], None,
                          {"near": ["Polar owes $5."], "ours": True, "writes": False, "else": ("of the trade", note)})
        for silent in ("You cannot, because no company policy permits it.", "No rule in the provided documents addresses recording.", "None of the papers says when."):
            self.assertTrue(ground.SILENT.search(silent), silent)
        for says in ("No customer may be called after eight.", "The rules say that no visitor enters alone.", "No, the policy says two people."):
            self.assertFalse(ground.SILENT.search(says), says)
        self.assertEqual(told, [(f"When do we settle?{said}{note}", "of the trade")])
        self.assertTrue(run["trade"] and run["answer"].endswith("Settle before the hearing."))
        self.assertTrue(run["working"].startswith("I asked my specialist for Law."), run["working"])
        self.assertEqual(run["heard"], ["Law"])  # The page shows a light for each one that was asked, and no other.

    def test_the_whole_conversation_goes_along(self):
        talk = [{"ask": "The big press is broken until Friday", "answer": "Noted."}, {"ask": "Who owes us money?", "answer": "Polar."}, {"ask": "What is 2 + 2?", "answer": "4."}, {"ask": 7, "answer": None}]
        told = {}
        with mock.patch.object(self.desk.agents, "start", side_effect=told.update):
            front.spawn(self.desk, {"text": "Can we promise the big press to somebody for Thursday?", "story": talk, "whole": True})
        self.assertIn("They: The big press is broken until Friday", told["facts"])
        self.assertNotIn("2 + 2", told["facts"])  # Only what has to do with it, since a small model gets lost in the rest.
        self.assertNotIn("Said earlier", ground.recalled(front.talk("nonsense"), "Who owes us money?"))

    def test_a_debt_points_the_right_way(self):
        owes = self.desk.agents.owes
        self.assertEqual(ground.turned("You owe Halcyon Orbital $97,727.50.", owes), ["“You owe Halcyon Orbital”"])
        for fine in ("Halcyon Orbital owes you $97,727.50.", "We owe Calder Titanium $21,624.", "You owe Halcyon Orbital a refund of $40."):
            self.assertEqual(ground.turned(fine, owes), [], fine)
        self.assertTrue(ground.turned("You owe nothing yet.", owes, "Wie viel schuldet uns Halcyon Orbital?"))
        self.assertFalse(ground.turned("You owe nothing yet.", owes, "Do we owe Halcyon Orbital anything?"))
        self.assertFalse(ground.turned("You owe $21,624.", owes, "Wie viel schulden wir Calder Titanium?"))
        run, told = {"answer": "Answer: You owe Halcyon Orbital $5.", "unseen": []}, []

        def again(one, job, run_, *_):
            told.append(job["ask"])
            run_.update(answer="Answer: Halcyon Orbital owes you $5.", unseen=[])
            return True
        with mock.patch.object(self.desk.agents, "attempt", again):
            self.desk.agents.stands({}, {"ask": "Wie viel schuldet uns Halcyon Orbital?", "rules": "$5"}, run, {}, [], None, {"near": ["Halcyon Orbital owes $5."], "ours": True, "writes": False})
        self.assertIn("wrong way round", told[0])
        self.assertEqual(run["answer"], "Halcyon Orbital owes you $5.")


class Kept(unittest.TestCase):
    def test_the_sentences_are_made_again_only_after_a_change(self):
        """Years of records aren't read into sentences at every question, and what is said is never older than the records."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gateway, "PROFILES", Path(folder) / "profiles"):
            desk = Desk(Path(folder) / "home", Policy(True), lambda: [MODEL], lambda model: None)
            desk.start({"name": "Orion"})
            add = lambda name: memory.business.run(desk.file, "add_customer", {"name": name, "contact": "Ann Lee", "email": "a@example.com"})  # noqa: E731
            add("Northwind")
            first = ground.lines(desk.file)
            self.assertIs(ground.lines(desk.file), first)
            add("Contoso")
            after = ground.lines(desk.file)
            self.assertTrue(any("Contoso is a customer" in line for _, _, line, *_ in after))
            self.assertFalse(any("Contoso is a customer" in line for _, _, line, *_ in first))
            said = " ".join(str(desk.post("/api/desk/office", {"do": "ask", "text": "Has Contoso paid everything?"})).split())
            self.assertIn("Contoso has nothing open", said)  # A sentence that waits for a name is still found by it.
            desk.close()

if __name__ == "__main__":
    unittest.main()
