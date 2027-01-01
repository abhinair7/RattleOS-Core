"""Mello does the job itself: a complaint worked out from the records, a briefing that comes by itself, a check that tells once, and a page to hand on."""

import base64
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock
import zlib

from apps import business
from launcher import complaint, contacts, front, gateway, messenger, office, paper, reply, standing, talk
from launcher.desk import Desk
from launcher.policy import Policy

PAGE = Path(front.__file__).parent / "page"


class Doing(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        apart = mock.patch.object(gateway, "PROFILES", Path(self.folder.name) / "profiles")
        apart.start()
        self.addCleanup(apart.stop)
        self.desk = Desk(Path(self.folder.name) / "home", Policy(True), lambda: [], lambda model: None)
        self.desk.start({"name": "Orion", "sample": True, "papers": True})

    def ask(self, text, before=None):
        return office.do(self.desk, {"do": "ask", "text": text, "before": before})

    def rows(self, sql, *a):
        with closing(business.connect(self.desk.file)) as db:
            return [dict(r) for r in db.execute(sql, a)]

    def do(self, name, /, **given):
        held = business.propose_all(self.desk.file, [(name, given)])[0]
        return self.desk.confirm({"id": self.desk.hold([(held[0], held[1], held[3])], 60), "yes": True})

    # Said the way somebody would say it
    def test_plain_words(self):
        who = self.rows("SELECT name, contact FROM customers WHERE contact<>'' ORDER BY id")[0]
        first = who["contact"].split()[0].lower()
        changed = self.desk.say({"text": f"change {first}'s email to {first}@new.example"})
        self.assertEqual((changed["kind"], changed["arguments"]), ("do", {"customer": who["name"], "email": f"{first}@new.example"}))
        bill = self.rows("SELECT id FROM invoices WHERE paid IS NULL ORDER BY id")[0]["id"]
        self.assertEqual(self.desk.say({"text": f"mark invoice {bill} as paid"})["kind"], "do")
        self.assertIsNone(self.ask(f"mark invoice {bill} as paid").get("say"), "a change, and no month that begins with “mar”")
        self.assertIn("invoiced in", self.ask("sales last month")["say"])
        self.assertTrue(talk.owing("email the people who owe us"))
        self.assertEqual(self.ask(f"summarize {who['name']}")["say"], self.ask(f"get me ready for a call with {who['name']}")["say"])
        self.assertEqual(self.ask("is there anything I should worry about")["say"], self.ask("what should I do first today")["say"])
        theirs = self.desk.say({"text": f"show me orders for {who['name']}"})
        self.assertEqual(theirs["kind"], "answer")
        self.assertIn(who["name"], theirs["say"])

    # A customer isn't happy
    def test_a_broken_part(self):
        last = self.rows("SELECT o.id, c.name FROM orders o JOIN customers c ON c.id=o.customer JOIN lines l ON l.sale=o.id JOIN products p ON p.id=l.product WHERE p.name='Star tracker' AND o.status='shipped' ORDER BY o.day DESC, o.id DESC LIMIT 1")[0]
        a, stock = self.ask("A customer is angry: the star tracker they got last week doesn't work"), self.rows("SELECT stock FROM products WHERE name='Star tracker'")[0]["stock"]
        self.assertIn(last["name"], a["say"])
        self.assertIn("I take it that", a["more"])  # A guess is said as one.
        self.assertIn(f"order {last['id']}", a["post"]["text"])
        faults = len(self.rows("SELECT id FROM faults"))
        self.assertEqual(self.rows("SELECT stock FROM products WHERE name='Star tracker'")[0]["stock"], stock)  # Nothing happens before the yes.
        self.desk.confirm({"id": a["change"]["id"], "yes": True})
        self.assertEqual(self.rows("SELECT stock FROM products WHERE name='Star tracker'")[0]["stock"], stock - 1)
        self.assertEqual(len(self.rows("SELECT id FROM faults")), faults + 1)

    def test_none_in_stock_is_not_promised(self):
        self.do("set_stock", product="Star tracker", stock=0)
        a = self.ask("A customer says the star tracker is broken")
        self.assertIn("none in stock", a["say"])
        self.assertNotIn("goes out today", a["post"]["text"])
        self.assertNotIn("take 1", a["change"]["label"])

    def test_which_part_is_asked_once(self):
        a = self.ask("Halcyon says one piece is missing in their delivery")
        self.assertRegex(a["say"], r"^Which part of order \d+ is it\?$")
        self.assertIn("missing Solar panel", self.ask("the solar panel", a["say"])["say"])
        self.assertIsNone(complaint.answer(self.desk, "Who owes us money?", a["say"]))  # Another question is no answer to it.

    def test_where_it_is(self):
        self.assertIn("all of order 49 is in stock", self.ask("Polar Ground Stations asks where their order is")["say"])
        waits = self.ask("Cobalt Space Labs is still waiting for order 50")
        self.assertIn("It waits for", waits["say"])
        self.assertNotIn("change", waits)
        self.assertIn("can’t have it yet", self.ask("Meridian says the thermal blanket is broken")["say"])

    def test_charged_twice(self):
        self.assertIn("each invoice is for another order", self.ask("Cobalt Space Labs says they were charged twice")["say"])
        for _ in range(2):
            order = int(re.search(r"\d+", self.do("create_order", customer="Kestrel Drones", lines=[{"product": "Star tracker", "quantity": 3}])["done"])[0])
            self.do("create_invoice", order=order)
        self.assertIn("They may be right", self.ask("Kestrel Drones says they were billed twice")["say"])

    def test_money_goes_nowhere(self):
        paid = self.ask("Vanguard Radar wants a refund")
        self.assertIn("I never move money", paid["more"])
        self.assertNotIn("change", paid)

    def test_what_is_no_complaint(self):
        for text in ("Which customers complain most?", "How many star trackers were broken last month?", "Mill 2 is broken", "What do we do when a customer wants a refund?", "Halcyon wants paper invoices", "Is anything missing for order 50?"):
            self.assertIsNone(complaint.answer(self.desk, text), text)

    # What goes on by itself
    def test_a_briefing(self):
        now = datetime.now().replace(hour=9, minute=0)
        a = standing.answer(self.desk, "Give me a briefing every morning at 8", now=now)
        self.assertRegex(a["say"], r"^Every day at 8 am")
        self.assertIn("Send out", a["more"])  # What it would be today, at once.
        self.assertEqual(standing.due(self.desk), [])
        morning = (datetime.now() + timedelta(1)).replace(hour=8, minute=0, second=30)
        told = standing.due(self.desk, morning)
        self.assertEqual(len(told), 1)
        self.assertIn("Good morning.", told[0]["say"])
        self.assertEqual(standing.due(self.desk, morning + timedelta(hours=3)), [])
        self.assertEqual(len(standing.due(self.desk, morning + timedelta(4))), 1)  # After days off there is one, and not four.
        self.assertIn("Tell you what needs you", self.ask("What do you check on your own?")["rows"][0][0])
        self.assertIn("any more", self.ask("Stop the morning briefing")["say"])
        self.assertEqual(standing.due(self.desk, morning + timedelta(9)), [])

    def test_when_it_is(self):
        for text, days, at in (("every friday at 5", [4], "17:00"), ("each weekday at 7:30 am", [0, 1, 2, 3, 4], "07:30"), ("daily", list(range(7)), "08:00"), ("every monday", [0], "08:00"), ("every evening", list(range(7)), "17:00"), ("every week on thursday at noon", [3], "12:00")):
            self.assertEqual(standing.when(text)[:2], (days, at), text)
        self.assertEqual(standing.when("every month"), "month")
        self.assertIsNone(standing.when("tomorrow"))

    def test_a_check_tells_once(self):
        a = self.ask("Tell me when Polar Ground Stations pays")
        self.assertIn("Polar Ground Stations pays", a["say"])
        self.ask("Tell me when an order over 5k comes in")
        self.assertEqual(standing.due(self.desk), [])  # What was there before is no news.
        self.do("mark_paid", invoice=31)
        self.do("create_order", customer="Kestrel Drones", lines=[{"product": "Thermal blanket", "quantity": 1}])
        self.do("create_order", customer="Kestrel Drones", lines=[{"product": "Star tracker", "quantity": 2}])
        told = standing.due(self.desk)
        self.assertEqual(len(told), 2)
        self.assertIn("Invoice 31", told[0]["say"])
        self.assertIn("You asked me", told[0]["how"])  # Why it speaks up.
        self.assertIn("Kestrel Drones", told[1]["say"])
        self.assertNotIn("more like it", told[1]["say"])  # The small order is none of them.
        self.assertEqual(standing.due(self.desk), [])

    def test_a_reminder(self):
        now = datetime(2027, 1, 6, 10, 0)  # A Wednesday.
        for text, at in (("Remind me on Tuesday to call Halcyon", "2027-01-12T08:00"), ("Remind me tomorrow at 3 to call the bank", "2027-01-07T15:00"), ("remind me in 2 hours to check Mill 2", "2027-01-06T12:00"), ("Remind me on March 3 about my taxes", "2027-03-03T08:00"), ("remind me at 9 to eat", "2027-01-07T09:00")):
            standing.answer(self.desk, text, now=now)
            one = standing.held(self.desk)["all"][-1]
            self.assertEqual(f"{one['on']}T{one['at']}", at, text)
        self.assertIn("555-0102", standing.answer(self.desk, "Remind me on Friday to call Halcyon", now=now)["more"])
        self.assertIn("When shall I", self.ask("Remind me to call the bank")["say"])
        self.assertEqual(len(standing.due(self.desk, datetime(2027, 1, 6, 12, 1))), 1)
        self.assertIsNone(standing.answer(self.desk, "Write a reminder to Polar Ground Stations"))

    def test_what_is_no_standing_order(self):
        for text in ("How many orders do we get every week?", "Tell me if we can ship order 48", "Stop Mill 2", "Stop the line, somebody is hurt", "What does a part cost us?", "Tell me about Halcyon", "Do we ship every day?", "Who can see what the salaries are?"):
            self.assertIsNone(standing.answer(self.desk, text), text)
            self.assertIsNone(paper.answer(self.desk, text), text)

    def test_what_it_says_about_itself(self):
        self.do("mark_paid", invoice=31)
        did = self.ask("What did you do today?")
        self.assertTrue(any("Invoice 31" in r[1] for r in did["rows"]))
        self.assertIn("no credits", self.ask("What does it cost me when I use you a lot?")["more"])
        self.assertIn("stays on this computer", self.ask("Who can see what I tell you?")["say"])
        with mock.patch.object(self.desk, "choices", lambda: [{"id": "far", "label": "Far", "place": "cloud", "remote": True}]):  # Not when a model elsewhere is in use.
            self.assertIn("Far", self.ask("Who can see what I tell you?")["more"])
            self.assertIn("Far", self.ask("What does it cost me when I use you a lot?")["more"])
        self.ask("Keep your answers short from now on")
        self.assertTrue(standing.held(self.desk)["short"])
        self.ask("Longer answers again please")
        self.assertFalse(standing.held(self.desk)["short"])

    # A page to hand on
    def test_a_report(self):
        a = self.ask("Make me a PDF report of this month's sales")
        raw = base64.b64decode(a["paper"]["file"])
        self.assertEqual(a["paper"]["name"], f"Sales, {date.today():%Y-%m-%d}.pdf")
        self.assertTrue(raw.startswith(b"%PDF-1.4") and raw.endswith(b"%%EOF\n"))
        table = int(raw[raw.rindex(b"startxref") + 9:].split()[0])
        self.assertTrue(raw[table:].startswith(b"xref"))
        for n, at in enumerate(re.findall(rb"(\d{10}) 00000 n", raw[table:]), 1):  # Each part begins where the table says.
            self.assertTrue(raw[int(at):].startswith(b"%d 0 obj" % n))
        text = b"".join(zlib.decompress(m) for m in re.findall(rb"stream\n(.*?)\nendstream", raw, re.S)).decode("cp1252")
        top = self.rows("SELECT c.name, sum(l.quantity*l.price) s FROM orders o JOIN lines l ON l.sale=o.id JOIN customers c ON c.id=o.customer WHERE o.status!='cancelled' AND substr(o.day,1,7)=? GROUP BY 1 ORDER BY 2 DESC LIMIT 1", f"{date.today():%Y-%m}")
        if top:
            self.assertIn(top[0]["name"], text)
            self.assertIn(office.money(self.desk)(top[0]["s"]), text)
        many = paper.page("Long (one)", "Orion", [{"head": "All", "say": "Everything.", "rows": [(f"Row \\ {n}", "(x)") for n in range(200)], "how": ""}])
        self.assertGreater(many.count(b"/Type /Page "), 3)

    def test_before_a_meeting(self):
        a = self.ask("Prepare my meeting with Polar Ground Stations tomorrow")
        late = sum(r["total"] for r in self.rows("SELECT i.total FROM invoices i JOIN orders o ON o.id=i.sale JOIN customers c ON c.id=o.customer WHERE c.name='Polar Ground Stations' AND i.paid IS NULL AND i.due<?", date.today().isoformat()))
        self.assertIn(office.money(self.desk)(late), a["say"])
        for who in self.rows("SELECT contact, phone FROM customers WHERE name='Polar Ground Stations' AND phone<>''"):
            self.assertIn(f"{who['contact']}, {who['phone']}", a["say"] + a.get("more", ""))
        self.assertIn("purchase order 175", self.ask("Prepare my call with Calder Titanium")["say"])
        for name in [r["name"] for r in self.rows("SELECT name FROM customers UNION SELECT name FROM suppliers")]:  # Also somebody who waits for nothing and owes nothing.
            self.assertTrue(self.ask(f"Prepare my meeting with {name}")["say"], name)
        self.assertIsNone(paper.answer(self.desk, "Prepare my meeting with Ana Ruiz"))  # Works here, and isn't Ana Silva of a customer.

    def test_letters_to_everybody(self):
        a = self.desk.post("/api/desk/office", {"do": "ask", "text": "Draft follow-ups to everyone who is overdue"})
        self.assertEqual({p["who"] for p in a["post"]}, {"Polar Ground Stations", "Cobalt Space Labs"})
        self.assertTrue(all("@" in p["to"] and p["text"].startswith("Dear") for p in a["post"]))

    # The list of customers
    def test_the_list_of_customers(self):
        self.assertIn("in order", self.ask("Clean up our customer list")["say"])
        self.do("add_customer", name="Halcyon Orbital Inc.", contact="P. Raman", email="office@halcyonorbital.example", phone="555-0777")
        self.do("add_customer", name="Lone Star Labs", contact="", email="", phone="")
        self.do("add_customer", name="Far Point", contact="Sam", email="sam@lumenoptics.example", phone="555-0778")
        a = self.ask("Clean up our customer list")
        self.assertIn("Halcyon Orbital and Halcyon Orbital Inc. look like the same customer", a["say"])
        self.assertIn("Lone Star Labs has no person, email address and phone number", a["say"])
        self.assertIn(("Twice", "Far Point and Lumen Optics"), [tuple(r) for r in a["rows"]])  # The same address under two names.

    def test_a_new_address(self):
        for text, way, new in (("Halcyon's email is now p.raman@halcyonorbital.example", "email", "p.raman@halcyonorbital.example"), ("The phone number of Halcyon Orbital is +1 555 010 2233", "phone", "+1 555 010 2233"), ("Lumen Optics: ann@lumenoptics.example", "email", "ann@lumenoptics.example")):
            a = self.ask(text)
            self.assertIn("Until now it was", a["more"], text)
            self.desk.confirm({"id": a["change"]["id"], "yes": True})
            self.assertTrue(self.rows(f"SELECT 1 FROM customers WHERE {way}=?", new), text)
        for text in ("Write to ann@else.example about Halcyon", "What is Halcyon's email?", "Call Halcyon on 2027-01-05", "Invoice number 2026-0034 for Halcyon is paid", "Is ann@else.example at Halcyon?", "Halcyon has 1,200,000 in orders", "Check the customer order 47", "How do I avoid charging a customer twice?"):
            self.assertIsNone(contacts.answer(self.desk, text), text)

    # The page and a messenger say the same
    def test_the_same_words_everywhere(self):
        page = (PAGE / "reply.js").read_text()
        for name in ("YES", "NO", "SHOW"):
            self.assertEqual(re.search(rf"\b{name} = /\^(.*?)/[,;]", page)[1], getattr(reply, name).pattern)
        self.assertEqual(reply.plainly("Don’t do THAT, ok?"), "dont do that ok")
        self.assertIn("doing.js", (PAGE.parent / "desk.html").read_text())
        talk = messenger.Talk(self.desk)
        self.assertIn("Yes or no?", talk.say("Ship order 47")["text"])
        self.assertEqual(talk.say("no")["text"], "All right.")
        self.assertIn("nothing to take back", talk.say("undo")["text"])


if __name__ == "__main__":
    unittest.main()
