"""A list that somebody hands over: what in it needs them, in the file as it came, and each day after it was kept."""

from contextlib import closing
from datetime import date, timedelta
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from apps import business
from launcher import bounds, given, office
from launcher.desk import Desk
from launcher.policy import Policy

TODAY = date.today()
ROOT = Path(__file__).parent.parent


def ago(n, how="%Y-%m-%d"):
    return f"{TODAY - timedelta(n):{how}}"


class GivenTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk(Path(folder.name).resolve(), Policy(True), lambda: [], lambda *a: None)
        self.addCleanup(self.desk.close)
        self.desk.start({"name": "Orion", "currency": "USD", "tax": "0", "sample": False})

    def say(self, name, text, **more):
        return self.desk.post("/api/desk/office", {"do": "given", "name": name, "text": text, **more})

    def keep(self, name, text):
        return self.desk.post("/api/desk/office", {"do": "keep", "name": name, "text": text})

    def test_invoices_whose_orders_are_not_here_become_a_table(self):
        text = f"Invoice,Customer,Order No,Amount,Due date,Paid on\nR-1,Vega,W-1,900,{ago(45)},\n"
        self.assertEqual(self.say("Invoices", text)["say"], "The only open invoice is overdue.")
        kept = self.keep("Invoices", text)
        self.assertEqual((kept["kind"], kept["say"]), (None, "I kept Invoices, and I look at it again each day."))

    def test_invoices_say_who_to_call_first(self):
        text = f"Invoice,Customer,Amount,Due date,Paid on\nR-1,Vega,\"$9,000.00\",{ago(45)},\nR-2,Lyra,$400,{ago(60)},{ago(50)}\nR-3,Lyra,\"$1,200\",{ago(-9)},\nR-4,Mira,$150,{ago(70)},"
        said = self.say("Invoices", text)
        self.assertEqual(said["say"], "2 of 3 open invoices are overdue, together $9,150.")
        self.assertTrue(said["more"].startswith("Start with R-1, Vega: 45 days late and $9,000, the most money. 1 more comes up"), said["more"])
        self.assertEqual(said["rows"][0], ["R-1, Vega", "45 days late", "$9,000"])
        self.assertIn("“Due date” for the day", said["how"])  # So that a wrong reading is seen.
        self.assertIn("1 row counts as done, by “Paid on”", said["how"])
        self.assertEqual(business.run(self.desk.file, "customers", {}), [])  # Nothing was kept.

    def test_orders_say_the_same_as_the_records_do_later(self):
        lines = [f"A-{i},Firm {i % 7},Bracket,{i},10,{ago(30 - i)},{'shipped' if i % 3 == 0 else 'cancelled' if i % 5 == 0 else 'open'}" for i in range(1, 60)] + [f"A-1,Firm 1,Panel,5,10,{ago(29)},open"]
        text = "Order ID,Client,Item,Qty,Unit price,Promised,Status\n" + "\n".join(lines)
        said = self.say("Orders", text)
        self.assertEqual("orders", self.keep("Orders", text)["kind"])
        need = next(n for n in business.run(self.desk.file, "summary", {})["needs"] if n["kind"] == "promised")
        self.assertTrue(said["say"].startswith(f"{len(need['orders'])} of "), (said["say"], need))
        self.assertIn(f"${need['money'] / 100:,.0f}", said["say"])

    def test_every_trade_has_a_list(self):
        for name, text, starts in (
            ("Leases", f"Tenant,Unit,Rent,Lease ends,Status\nAna,1A,1200,{ago(3)},active\nBen,2B,900,{ago(-200)},active", "1 of 2 open tenants is past its date."),
            ("Contracts", f"Contract,Partner,Yearly cost,Ends on,Notice until\nOffice,Hill,50000,{ago(-180)},{ago(-6)}\nPhones,Telco,3600,{ago(-90)},{ago(-60)}", "Nothing is late. 1 contract comes up"),
            ("Checks", f"Machine,Next inspection\nLift,{ago(2)}\nPress,{ago(-3)}", "1 of 2 open machines is past its date."),
            ("Stock", "Item,In stock,Minimum\nGloves,3,20\nMasks,500,100\nGowns,0,10", "2 of 3 products are at or below"),
            ("Members", "Name,Phone\nHill Ltd,1\nHill Limited,2\nVega,3\nLyra,4\nMira,5\nOrion,6\nNova,7\nAtlas,8\nZeta,9\nIris,10", "1 customer is in there twice."),
            ("Tickets", f"Ticket,Status,Deadline\n17,open,{ago(-1)}\n18,resolved,{ago(9)}", "Nothing is late. 1 ticket comes up"),
        ):
            said = self.say(name, text)
            self.assertTrue(said["say"].startswith(starts), (name, said["say"], said["how"]))
        self.assertIn("Notice until", self.say("Contracts", f"Contract,Ends on,Notice until\nOffice,{ago(-180)},{ago(2)}")["rows"][0][1])
        self.assertEqual(self.say("Stock", "Item,In stock,Minimum\nGloves,3,20\nGowns,0,10")["rows"][0], ["Gowns", "0 left, warning at 10"])

    def test_it_does_not_say_more_than_the_list_holds(self):
        said = self.say("Thoughts", "Idea,Colour\nBoat,blue\nHouse,red")
        self.assertTrue(said["say"].startswith("I don’t see"), said)
        blind = self.say("Bills", f"Bill,Amount,Due\nB1,10,{ago(2)}\nB2,20,{ago(4)}")
        self.assertEqual(blind["say"], "All 2 open bills are overdue, together $30.")
        self.assertIn("No column says what is done", blind["more"])
        part = self.say("Bills", f"Bill,Amount,Due,Status\nB1,10,{ago(2)},unpaid\nB2,20,{ago(4)},partly paid\nB3,20,{ago(4)},Paid")
        self.assertTrue(part["say"].startswith("All 2 open bills"), part["say"])
        silent = self.say("Orders", "Order ID,Client,Item,Qty,Unit price,Status\nA,Vega,Bolt,2,10,open")
        self.assertIn("No column says when they were promised", silent["more"])

    def test_a_day_that_can_be_read_in_two_ways_is_asked(self):
        text = "Bill,Due,Status\nB1,03/04/2026,open\nB2,05/06/2026,open"
        said = self.say("Bills", text)
        self.assertEqual((said["odd"]["is"], said["odd"]["or"]), ("March 4", "April 3"))
        other = self.say("Bills", text, dates=said["odd"]["first"])
        self.assertNotIn("odd", other)
        self.assertEqual(self.say("Bills", text, usual="day")["odd"]["is"], "April 3")
        self.assertNotIn("odd", self.say("Bills", text + "\nB3,25/06/2026,open"))  # This one settles it.
        self.assertEqual((given.day("04.03.2026"), given.day("Mar 4, 2026"), given.day("4-Mar-26"), given.day("13/13/2026"), given.day("soon")), (date(2026, 3, 4),) * 3 + (None, None))

    def test_a_list_that_was_kept_is_read_again_each_day(self):
        kept = self.keep("Leases", f"Tenant,Rent,Lease ends\nAna,1200,{ago(-3)}\nBen,900,{ago(-200)}")
        self.assertEqual(kept["ask"], "What in Leases needs me?")
        pin = self.desk.pins.view()["pins"][0]
        self.assertTrue(pin["text"].startswith("Nothing is late. 1 tenant comes up"), pin)
        self.assertEqual(self.desk.post("/api/desk/office", {"do": "ask", "text": "what in Leases needs me?"})["rows"][0][:2], ["Ana", "in 3 days"])
        later = given.again(self.desk, self.desk.pins.held()[0], office.money(self.desk), TODAY + timedelta(5))
        self.assertTrue(later["say"].startswith("1 of 2 open tenants is past its date"), later["say"])

    def test_a_long_list_is_read_to_its_end(self):
        """The late ones stand at the end. A sum over the first 20,000 would say that nothing is late."""
        text = "Bill,Due\n" + "\n".join(f"B{i},{ago(5 if i >= 25_000 else -90)}" for i in range(25_010))
        first = self.say("Bills", text)["say"]
        self.keep("Bills", text)
        self.assertEqual((first, self.desk.pins.view()["pins"][0]["text"]), ("10 of 25,010 open bills are overdue.",) * 2)

    def test_a_log_goes_to_whoever_knows_it(self):
        text = "Sample ID,Analyte,Result,Units,Screening level,Screening level units\nB-1,Lead,900,mg/kg,400,mg/kg"
        said = self.say("Soil", text)
        self.assertEqual((said["id"], said.get("keep")), ("lab", None))
        failed = self.say("", "job\tstep\tline\nbuild\ttest\tnpm error code EUSAGE\nbuild\ttest\tnpm error `npm ci` can only install packages when your package.json and package-lock.json are in sync.")
        self.assertIn("lock file", failed["say"])

    def test_a_question_may_stand_above_the_rows(self):
        self.assertEqual(self.say("", f"Who is late?\nTenant,Rent,Lease ends\nAna,1200,{ago(3)}")["say"], "The only open tenant is past its date.")
        self.assertEqual(given.apart("a,b\n1,2"), ("", "a,b\n1,2"))

    def test_a_report_as_a_program_writes_it(self):
        """A title above the columns, a total below the rows, and an open balance beside the amount."""
        text = f"Open invoices,,,,,\nPrinted {ago(0)},,,,,\n,,,,,\nDate,Type,Num,Customer,Due date,Amount,Open balance\n{ago(50)},Invoice,1001,Vega,{ago(20)},500,200\n{ago(40)},Invoice,1002,Lyra,{ago(30)},700,0.00\n{ago(9)},Invoice,1003,Mira,{ago(-10)},90,90\nTotal,,,,,1290,290"
        said = self.say("Aging", text)
        self.assertEqual(said["say"], "1 of 2 open rows is overdue.")
        self.assertEqual(said["rows"][0], ["1001, Vega", "20 days late", "$200"])
        self.assertTrue(said["text"].startswith("Date,Type"))  # What is kept begins with the columns too.
        self.assertIn("by “Open balance”", said["how"])

    def test_a_list_in_another_language_asks_which_column_it_is(self):
        text = f"Rechnung;Kunde;Fällig am\nR1;Vega;{ago(5, '%d.%m.%Y')}\nR2;Lyra;{ago(-5, '%d.%m.%Y')}"
        self.assertEqual(self.say("Offen", text)["days"], ["Fällig am"])
        self.assertTrue(self.say("Offen", text, due="Fällig am")["say"].startswith("1 of 2 open rows is past its date"))
        self.desk.post("/api/desk/office", {"do": "keep", "name": "Offen", "text": text, "due": "Fällig am"})
        self.assertTrue(self.desk.pins.view()["pins"][0]["text"].startswith("1 of 2 open rows"))

    def test_rules_that_cannot_be_read_stay_strict_in_the_next_company(self):
        """From the example to one's own company: a broken file may not turn into no rule at all."""
        for file in (self.desk.bounds.file, self.desk.links.file):
            file.write_text("{")
        to = self.desk.home.parent / "next"
        bounds.carry(self.desk, to)
        self.assertTrue(bounds.Bounds(to).sealed())
        self.assertEqual((to / "connections.json").read_text(), "{")
        self.assertEqual({oct(f.stat().st_mode & 0o777) for f in to.iterdir()}, {"0o600"})
        # The rule about records is there in the same step as the company, or the company isn't there either.
        for said, kinds in (("{", {"customer": "all", "supplier": "all"}), ('["other"]', {"customer": "all", "supplier": "all"}), ('["customer"]', {"customer": "all"})):
            (to / "stays.json").write_text(said)
            (to / "company.sqlite").unlink(missing_ok=True)
            with patch.object(business, "keep_here", side_effect=OSError), self.assertRaises(OSError):
                business.start(to / "company.sqlite", "Vega", stays=bounds.stay(to))
            with closing(business.connect(to / "company.sqlite")) as db:
                self.assertIsNone(business.company(db))
            business.start(to / "company.sqlite", "Vega", stays=bounds.stay(to))
            self.assertEqual(business.holds_back(to / "company.sqlite"), kinds)

    def test_a_company_that_began_with_a_list_gets_its_name(self):
        self.assertEqual(self.desk.post("/api/desk/start", {"rename": True, "name": "Vega Works"})["company"]["name"], "Vega Works")

    @unittest.skipUnless(shutil.which("node"), "node isn't installed")
    def test_the_page_knows_a_pasted_table_from_a_letter(self):
        """The field makes one line of what is pasted. A table has to go another way, or it never arrives as one."""
        page = (ROOT / "launcher/page/home.js").read_text()
        code = re.search(r"const TABS = .*", page)[0]
        cases = {"Invoice\tDue\nA\t2026-01-01": True, "a,b,c\n1,2,3": True, "How is it used?\nuser,date,app\nana,2026-01-01,x": True, "a;b\n1;2": True, "Dear Ana,\nthank you, and see you,\nBen": False,
                 "We look for:\nPython, SQL\n5 years": False, "one line": False, "Traceback (most recent call last):\n  File \"a.py\", line 1\nValueError: x": False}
        self.assertEqual(self.node(code, "tableIn", cases), list(cases.values()))
        self.assertRegex(page, r"if \(tableIn\(all\)\) return handed\(")
        # Whoever asks how a list gets in is given the way in, and nobody else is.
        asked = {"How do I get my data in?": True, "I have an Excel file": True, "Where can I upload a spreadsheet?": True, "Import csv": True, "how can we bring our customer list into Mello?": True, "We have a list price of 40": False,
                 "How do I get a loan?": False, "Which file does the build need?": False, "I have a table saw that stops": False}
        self.assertEqual(self.node(re.search(r"const wantsIn = .*", page)[0], "wantsIn", asked), list(asked.values()))

    def node(self, code, name, cases):
        out = subprocess.run(["node", "-e", f"{code}\nconsole.log(JSON.stringify({json.dumps(list(cases))}.map({name})))"], capture_output=True, text=True)
        return json.loads(out.stdout or "[]") or out.stderr
