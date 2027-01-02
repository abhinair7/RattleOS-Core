"""Somebody brings their own invoices, as a list or as a database, and then asks the next question. That question once got
"No customers are in the records yet", because only the first reading knew about the list."""
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import tempfile
import unittest

from launcher import people
from launcher.desk import Desk
from launcher.policy import Policy

TODAY = date.today()


def ago(days):
    return (TODAY - timedelta(days)).isoformat()


def us(days):
    return f"{TODAY - timedelta(days):%m/%d/%Y}"


# The column names that two common accounting programs use. Birch is late on two bills, Cole isn't late.
BOOKS = ("Date,Transaction Type,Num,Customer,Due Date,Amount,Open Balance\n"
         f"{us(61)},Invoice,2041,Birch Dental,{us(31)},4200.00,4200.00\n"
         f"{us(43)},Invoice,2052,Birch Dental,{us(13)},1800.00,1800.00\n"
         f"{us(18)},Invoice,2077,Cole Freight,{us(-12)},950.00,950.00\n"
         f"{us(93)},Invoice,2013,Cole Freight,{us(63)},3000.00,0.00\n")
OTHER = ("ContactName,InvoiceNumber,InvoiceDate,DueDate,Total,AmountPaid,AmountDue,Status,EmailAddress\n"
         f"Birch Dental,INV-2041,{ago(61)},{ago(31)},4200.00,200.00,4000.00,AUTHORISED,pay@birch.example\n"
         f"Cole Freight,INV-2013,{ago(93)},{ago(63)},3000.00,3000.00,0.00,PAID,ap@cole.example\n"
         f"Cole Freight,INV-2077,{ago(18)},{ago(-12)},950.00,0.00,950.00,AUTHORISED,ap@cole.example\n")


class Brought(unittest.TestCase):
    def desk(self, sample=False):
        folder = tempfile.TemporaryDirectory()
        desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        desk.start({"name": "Sample" if sample else "Ours", "sample": sample})
        self.addCleanup(folder.cleanup)
        self.addCleanup(desk.close)
        return desk

    def drop(self, desk, text, name="invoices.csv", keep=True):
        desk.post("/api/desk/office", {"do": "given", "name": name, "text": text})
        if keep:
            desk.post("/api/desk/office", {"do": "keep", "name": name, "text": text})

    def ask(self, desk, text):
        """What the page does with a typed line: the office first, then `say`."""
        said = desk.post("/api/desk/office", {"do": "ask", "text": text})
        return said if said and said.get("say") else desk.post("/api/desk/say", {"text": text, "context": {}})

    def all_of(self, said):
        return " ".join(str(said.get(k) or "") for k in ("say", "more", "letter", "rows"))

    def test_who_owes_after_a_kept_list(self):
        desk = self.desk()
        self.drop(desk, BOOKS)
        said = self.ask(desk, "who owes us money?")
        self.assertIn("$6,950", said["say"])
        self.assertIn("$6,000", said["say"])
        self.assertIn("Birch Dental", self.all_of(said))
        self.assertNotIn("No customers", self.all_of(said))

    def test_the_question_works_before_anything_is_kept(self):
        desk = self.desk()
        self.drop(desk, BOOKS, keep=False)
        self.assertIn("$6,950", self.ask(desk, "who owes us money?")["say"])

    def test_a_reminder_lists_what_is_late(self):
        desk = self.desk()
        self.drop(desk, BOOKS)
        said = self.ask(desk, "write a reminder to Birch Dental")
        for part in ("Dear Birch Dental", "Invoice 2041", "$4,200", "Invoice 2052", "$1,800", "$6,000"):
            self.assertIn(part, said["letter"])
        self.assertNotIn("2077", said["letter"])

    def test_one_customer_and_one_who_is_not_late(self):
        desk = self.desk()
        self.drop(desk, BOOKS)
        self.assertIn("$950", self.ask(desk, "how much does Cole Freight owe?")["say"])
        said = self.ask(desk, "remind Cole Freight")
        self.assertIn("isn’t late", said["say"])
        self.assertFalse(said.get("letter"))

    def test_a_part_payment_counts_and_the_address_is_used(self):
        desk = self.desk()
        self.drop(desk, OTHER)
        self.assertIn("$4,950", self.ask(desk, "who owes us money?")["say"])
        said = self.ask(desk, "write a reminder to Birch")
        self.assertIn("To: pay@birch.example", said["letter"])
        self.assertIn("$4,000", said["letter"])

    def test_a_bill_that_stands_there_twice_counts_once(self):
        desk = self.desk()
        row = f"1002,Acme,\"1.250,00\",{ago(40)},\n"
        sheet = f"Inv No,Client,Amt (EUR),Due,Paid\n1001,Acme,\"1.250,00\",{ago(50)},\n{row}{row}1003,Borg,980,{ago(20)},yes\n"
        self.assertIn("€2,500", desk.post("/api/desk/office", {"do": "given", "name": "invoices.csv", "text": sheet})["say"])  # Already when shown.
        self.drop(desk, sheet)
        said = self.ask(desk, "who owes us money?")
        self.assertIn("€2,500", said["say"])
        self.assertIn("twice", said["more"])

    def test_what_isnt_money_owed_to_us_is_left_alone(self):
        desk = self.desk()
        self.drop(desk, f"Bill No,Supplier,Amount Due,Due Date\n7,Acme Steel,500,{ago(9)}\n8,Borg Paint,90,{ago(2)}\n", name="supplier bills.csv")
        self.assertNotIn("$590", self.all_of(self.ask(desk, "who owes us money?")))

    def test_other_reminders_are_left_alone(self):
        desk = self.desk()
        self.drop(desk, BOOKS)
        self.assertFalse(self.ask(desk, "write a reminder to call the dentist").get("letter"))

    def test_records_still_answer_for_themselves(self):
        desk = self.desk(sample=True)
        self.assertIn("$1,265,929.50", self.ask(desk, "who owes us money?")["say"])

    def test_a_report_grouped_by_customer(self):
        report = ("Acme Supply,,,,,\nOpen Invoices,,,,,\n\n,Date,Transaction Type,Num,Due Date,Open Balance\nBirch Dental,,,,,\n"
                  f",{us(61)},Invoice,2041,{us(31)},\"4,200.00\"\n,{us(43)},Invoice,2052,{us(13)},\"1,800.00\"\nTotal for Birch Dental,,,,,\"$6,000.00\"\n"
                  f"Cole Freight,,,,,\n,{us(18)},Invoice,2077,{us(-12)},950.00\nTotal for Cole Freight,,,,,$950.00\nTOTAL,,,,,\"$6,950.00\"\n")
        desk = self.desk()
        first = desk.post("/api/desk/office", {"do": "given", "name": "open invoices.csv", "text": report})
        self.assertIn("2 of 3", first["say"])
        self.assertIn("$6,000", first["say"])
        desk.post("/api/desk/office", {"do": "keep", "name": "open invoices.csv", "text": first.get("text", report)})
        desk.brought = None  # The next morning only what was kept is there.
        said = self.ask(desk, "who should I chase first?")
        self.assertTrue(said["say"].startswith("Start with Birch Dental"), said["say"])
        self.assertIn("Invoice 2052", self.ask(desk, "write a reminder to Birch Dental")["letter"])

    def test_a_summary_by_age(self):
        report = (",Current,1 - 30,31 - 60,61 - 90,91 and over,Total\nBirch Dental,,\"1,800.00\",\"4,200.00\",,,\"6,000.00\"\n"
                  "Cole Freight,950.00,,,,,950.00\nTOTAL,$950.00,\"$1,800.00\",\"$4,200.00\",,,\"$6,950.00\"\n")
        desk = self.desk()
        first = desk.post("/api/desk/office", {"do": "given", "name": "AR aging.csv", "text": report})
        self.assertIn("$6,950", first["say"])
        self.assertIn("$4,200", self.ask(desk, "how much is over 30 days?")["say"])
        said = self.ask(desk, "write a reminder to Birch Dental")
        self.assertIn("totals by age", said["say"])
        self.assertFalse(said.get("letter"))

    def test_the_names_indian_accounting_uses(self):
        desk = self.desk()
        self.drop(desk, f"Date,Ref. No.,Party's Name,Pending Amount,Due on,Overdue by days\n{ago(61)},S-41,Birch Dental,\"4,200.00\",{ago(31)},31\n", name="Bills Receivable.csv")
        self.assertIn("$4,200", self.ask(desk, "what is our total outstanding?")["say"])

    def test_nothing_to_go_by_is_not_nobody_late(self):
        said = self.ask(self.desk(), "who should I chase first?")
        self.assertNotIn("Nobody", said["say"])

    def test_nothing_from_the_sample_stands_under_the_field_meanwhile(self):
        desk = self.desk(sample=True)
        self.drop(desk, BOOKS, keep=False)
        self.assertFalse(desk.post("/api/desk/answer", {"text": "who owes us money?"})["records"])

    def test_who_in_the_company_gets_to_see_it(self):
        desk = self.desk()
        self.drop(desk, f"Invoice,Customer,Due Date,Balance\n9,Secret Buyer,{ago(3)},77\n", name="my own invoices.csv")
        self.connect(desk)
        staff = people.People(desk)
        finance, buyer = (staff.give({"name": role, "role": role})["id"] for role in ("Finance", "Purchasing"))
        said = staff.ask(finance, "who owes us money?")
        self.assertIn("$6,950", said["say"])
        self.assertNotIn("Secret Buyer", self.all_of(said))  # What the owner dropped isn't everybody's.
        self.assertIn("Invoice 2041", staff.ask(finance, "write a reminder to Birch Dental")["letter"])
        for question in ("who owes us money?", "write a reminder to Birch Dental"):
            said = staff.ask(buyer, question)
            self.assertTrue(said.get("refused"), said["say"])

    def test_a_connected_database_names_the_customer_from_the_start(self):
        desk = self.desk()
        found = self.connect(desk)
        self.assertTrue(found["say"].startswith("Customers owe $6,950"), found["say"])
        self.assertIn("Birch Dental", found["more"])

    def test_before_the_yes_it_says_what_the_database_adds(self):
        desk = self.desk()
        self.connect(desk)
        self.assertIn("who owes money", people.invited(desk, "let Priya in as finance")["more"])
        self.assertNotIn("who owes money", people.invited(desk, "let Sam in as buyer")["more"])

    def connect(self, desk):
        file = Path(desk.home).parent / "shop.sqlite"
        with sqlite3.connect(file) as db:
            db.executescript(f"""create table customers(id integer primary key, name text, email text);
                create table invoices(id integer primary key, customer_id integer references customers(id), total real, due date, paid date);
                insert into customers values(1,'Birch Dental','pay@birch.example'),(2,'Cole Freight','ap@cole.example');
                insert into invoices values(2041,1,4200,'{ago(31)}',null),(2052,1,1800,'{ago(13)}',null),(2077,2,950,'{ago(-12)}',null),(2013,2,3000,'{ago(63)}','{ago(62)}');""")
        db.close()
        found = desk.post("/api/desk/office", {"do": "theirs", "address": str(file)})
        desk.post("/api/desk/office", {"do": "pin theirs", "place": found["place"], "table": found["table"], "schema": found["schema"]})
        return found

    def test_a_connected_database(self):
        desk = self.desk()
        self.connect(desk)
        said = self.ask(desk, "who owes us money?")
        self.assertIn("$6,950", said["say"])
        self.assertIn("$6,000", said["say"])
        letter = self.ask(desk, "write a reminder to Birch Dental")["letter"]
        for part in ("To: pay@birch.example", "Invoice 2041", "Invoice 2052", "$6,000"):
            self.assertIn(part, letter)
        self.assertNotIn("2077", letter)


if __name__ == "__main__":
    unittest.main()
