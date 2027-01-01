"""What somebody takes along: a spreadsheet, a chart, slides and two spans of time side by side. Each figure is held against the records."""
import base64
from datetime import date, timedelta
import io
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock
from xml.dom import minidom
import zipfile

from apps import business
from launcher import gateway, handout, office, sheets
from launcher.desk import Desk
from launcher.policy import Policy


class Handout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        apart = mock.patch.object(gateway, "PROFILES", Path(cls.folder.name) / "profiles")
        apart.start()
        cls.addClassCleanup(apart.stop)
        cls.desk = Desk(Path(cls.folder.name) / "home", Policy(True), lambda: [], lambda model: None)
        cls.desk.start({"name": "Orion", "sample": True, "papers": True})

    def ask(self, text):
        return office.do(self.desk, {"do": "ask", "text": text})

    def file(self, text, ends):
        a = self.ask(text)
        self.assertTrue(a["paper"]["name"].endswith(ends), a["paper"]["name"])
        return a, base64.b64decode(a["paper"]["file"])

    def test_a_list_becomes_a_spreadsheet_that_reads_back(self):
        a, raw = self.file("Give me the overdue invoices as an Excel file", ".xlsx")
        late = [b for b in office.reader(self.desk)("invoices") if b["status"] == "overdue"]
        self.assertIn(f"{len(late)} lines, {office.money(self.desk)(sum(b['total'] for b in late))} in all", a["say"])
        _, text, _ = sheets.opened(base64.b64encode(raw).decode())
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("Invoice,Customer,Contact,Email,Date,Due,Status,Amount"))  # Nobody of them paid, so there is no column for it.
        for b in late:
            self.assertTrue(any(line.startswith(f"{b['id']},{b['customer']},") and b["due"] in line for line in lines), b["id"])

    def test_the_files_are_sound(self):
        for text, ends, parts in (("Export our customers to Excel", ".xlsx", 6), ("Make a presentation about our quarter", ".pptx", 14)):
            _, raw = self.file(text, ends)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                self.assertGreaterEqual(len(z.namelist()), parts)
                for name in z.namelist():
                    minidom.parseString(z.read(name))
                there = set(z.namelist())
                for name in there:  # Whatever a part points to is in the file.
                    if name.endswith(".rels"):
                        base = Path(name).parent.parent
                        for to in re.findall(rb'Target="([^"]+)"', z.read(name)):
                            at = str(Path("/", base, to.decode()).resolve()).lstrip("/") if ".." in to.decode() else str(base / to.decode())
                            self.assertIn(at, there, name)

    def test_a_name_is_never_a_formula(self):
        raw = handout.book("Names", [("Name", "text", "name"), ("Amount", "money", "n")], [["=HYPERLINK(\"http://x\")", 1050], ["<b>&\x07", 250]])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            sheet = z.read("xl/worksheets/sheet1.xml").decode()
        self.assertEqual(re.findall(r"<f>(.*?)</f>", sheet), ["SUBTOTAL(109,B2:B3)"])
        self.assertIn('t="inlineStr"><is><t xml:space="preserve">=HYPERLINK', sheet)
        self.assertIn("&lt;b&gt;&amp;<", sheet)
        self.assertIn("<v>13.0</v>", sheet)  # 10.50 and 2.50.

    def test_a_chart_says_what_it_shows(self):
        a, raw = self.file("Draw a chart of purchases by supplier", ".pdf")
        self.assertTrue(raw.startswith(b"%PDF"))
        by = {}
        for p in business.run(self.desk.file, "purchases", {"open_only": False}):
            if p["status"] != "cancelled":
                by[p["supplier"]] = by.get(p["supplier"], 0) + p["total"]
        top = max(by, key=by.get)
        self.assertEqual(a["say"], f"{top} is the largest with {office.money(self.desk)(by[top])}, {round(100 * by[top] / sum(by.values()))}% of all.")
        self.assertIn("strongest month", self.ask("Make a chart of our sales by month")["say"])

    def test_two_quarters(self):
        a, now = self.ask("Compare this quarter with the last one"), date.today()
        quarter = lambda d: date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)  # noqa: E731
        first, end = quarter(now), now
        if (now - first).days < 6:  # Its first days say nothing, so the last full one stands for it.
            end = first - timedelta(1)
            first = quarter(end)
            self.assertIn("so I took the last full one", a["say"])
        orders = [o for o in office.reader(self.desk)("orders") if o["status"] != "cancelled"]
        self.assertIn(f"Customers ordered {office.money(self.desk)(sum(o['total'] for o in orders if f'{first}' <= o['day'] <= f'{end}'))} ", a["say"], a)
        self.assertRegex(a["how"], r"Both are counted over \d+ days?|Two full quarters")
        self.assertIn("nothing to compare with", self.ask("How are sales this year compared to last year?")["say"])

    def compared(self, today, orders):
        class Day(date):
            @classmethod
            def today(cls):
                return cls(*today)
        rows = {"orders": [{"status": "open", "day": day, "total": total, "customer": "A"} for day, total in orders], "invoices": []}
        with mock.patch.object(handout, "date", Day), mock.patch.object(handout.office, "reader", lambda desk: rows.get), mock.patch.object(handout.office, "money", lambda desk: str):
            return handout.answer(mock.Mock(ready=lambda: {"name": "X"}), "Compare this month with the last one")

    def test_a_month_that_began_isnt_held_against_a_whole_one(self):
        a = self.compared((2026, 3, 10), [("2026-02-02", 100), ("2026-02-20", 9000), ("2026-03-02", 200)])
        self.assertIn("200 this month, 100% more", a["say"])  # Against the first ten days of February, and not all of it.

    def test_the_first_days_of_a_month_say_nothing(self):
        a = self.compared((2026, 3, 1), [("2026-01-15", 100), ("2026-02-02", 150), ("2026-02-20", 250)])
        self.assertIn("This month is 1 day old, so I took the last full one. Customers ordered 400 in it, 300% more", a["say"])

    def test_what_isnt_in_the_records_is_left_alone(self):
        for text in ("Make a chart of accounts", "Put the deck chairs on the roof", "Make a graph of our circuit", "Show me the orders", "Who are our best customers?", "Make a spreadsheet for my diet", "Send me the orders as a spreadsheet every Monday"):
            self.assertIsNone(handout.answer(self.desk, text), text)

    def test_what_stays_here_is_marked(self):
        with mock.patch.object(type(self.desk), "names", lambda desk, *texts: any("Polar" in t for t in texts)):
            self.assertTrue(self.ask("Give me the overdue invoices as an Excel file")["paper"]["kept"])

    def test_asked_every_morning_isnt_answered_once(self):
        self.assertIn("at 7 am, I\u2019ll tell you", self.ask("Every weekday at 7 tell me what is late")["say"])
        self.assertIn("at 9 am, I\u2019ll tell you", self.ask("Every day at 9 tell me who is off next week")["say"])

    def test_whoever_owes_gets_a_letter(self):
        for text in ("Write an email to everybody who is overdue", "Email everyone who hasn't paid", "Write to the customers who are overdue"):
            self.assertIsNone(self.ask(text)["say"])
            self.assertIn("reminders, over", self.desk.say({"text": text})["say"], text)


if __name__ == "__main__":
    unittest.main()
