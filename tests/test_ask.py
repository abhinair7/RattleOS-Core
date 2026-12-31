"""Questions answered from the records and documents without a model: each number is the one a direct query gives, what isn't
understood isn't answered, and what stays on this computer isn't in what somebody elsewhere may read."""

from contextlib import closing
from datetime import date, timedelta
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from apps import ask, business, search
from launcher.desk import Desk
from tests.test_desk import Policy

CASES = json.loads(Path(__file__).with_name("ask_cases.json").read_text())
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
TODAY = date.today()
ROOT = Path(__file__).resolve().parents[1]


def plain(text):
    return re.sub(r"(?<=\d),(?=\d{3})", "", str(text)).replace("$", "").lower()


def holds(must, said):
    """Whether an answer contains each number, name or date it has to."""
    text, listed = plain(said["text"]), plain(json.dumps(said.get("rows", []), ensure_ascii=False))
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text + " " + " ".join(re.findall(r"order \d+|invoice \d+", listed)))]
    for m in map(plain, must):
        day = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", m)
        if re.fullmatch(r"-?\d+(\.\d+)?", m):
            if not any(abs(n - float(m)) < .051 for n in numbers):
                return False
        elif not any(way in text or way in listed for way in ([m, f"{MONTHS[int(day[2]) - 1]} {int(day[3])}"] if day else [m])):
            return False
    return True


class Exam(unittest.TestCase):
    """A saved company, so that each question has one right answer for good."""

    @classmethod
    def setUpClass(cls):
        cls.names, cls.library = {}, sqlite3.connect(":memory:")
        cls.library.row_factory = sqlite3.Row
        cls.library.executescript("CREATE TABLE pages(document INTEGER, page INTEGER, text TEXT);" + search.SCHEMA)
        for i, (name, text) in enumerate(CASES["documents"].items(), 1):
            cls.library.execute("INSERT INTO pages VALUES(?,1,?)", (i, text))
            search.index(cls.library, i)
            cls.names[i] = name

    @classmethod
    def tearDownClass(cls):
        cls.library.close()

    def said(self, question):
        done = subprocess.run([str(ask.ENGINE), "ask"], input=json.dumps(dict(CASES["company"], question=question)), capture_output=True, text=True, timeout=20)
        return json.loads(done.stdout)

    def test_what_the_records_hold_is_answered_rightly(self):
        for x in CASES["exam"]:
            if x["way"] == "records":
                answers = self.said(x["question"])["answers"]
                self.assertTrue(any(holds(x["must"], a) for a in answers), f"{x['question']} {x['must']} {[a['text'] for a in answers]}")

    def test_the_records_stay_silent_about_what_they_do_not_hold(self):
        for x in CASES["exam"]:
            if x["way"] != "records":
                answers = self.said(x["question"])["answers"]
                self.assertTrue(all(a["text"].startswith("There is no ") for a in answers), f"{x['question']} {answers}")  # "There is no job 82" is known.

    def test_the_documents_show_the_right_place_and_what_it_does_not_mention(self):
        right = 0
        for x in CASES["exam"]:
            if x["way"] == "records":
                continue
            near = search.near(self.library, x["question"], self.names)
            for place in near:  # Word for word from the document, never put together.
                self.assertIn(re.sub(r"\s+", " ", place["quote"]), re.sub(r"\s+", " ", CASES["documents"][place["name"]]))
            if x["way"] == "documents":
                right += any(holds(x["must"], {"text": place["quote"]}) for place in near)
            else:  # Nothing that has no answer may look as if it was found.
                self.assertTrue(all(place["missing"] for place in near), x["question"])
        self.assertGreaterEqual(right, 18)

    def test_what_once_went_wrong_stays_right(self):
        for question, must in CASES["extra"]:
            answers = self.said(question)["answers"]
            if must is None:
                self.assertEqual(answers, [], question)
            else:
                self.assertIn(must, answers[0]["text"], question)


class Ask(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()

    def company(self):
        file = self.home / "company.sqlite"
        business.start(file, "Sample", sample=True)
        db = business.connect(file)
        self.addCleanup(db.close)
        return db

    def test_each_number_is_the_one_a_direct_query_gives(self):
        db = self.company()
        one = lambda sql, *values: db.execute(sql, values).fetchone()[0] or 0  # noqa: E731
        month, year = TODAY.replace(day=1).isoformat(), TODAY.replace(month=1, day=1).isoformat()
        monday = (TODAY - timedelta(days=TODAY.weekday())).isoformat()
        ordered = "SELECT sum(l.quantity*l.price)/100.0 FROM lines l JOIN orders o ON o.id=l.sale WHERE o.status!='cancelled'"
        for question, right in (
            ("how many customers do we have", one("SELECT count(*) FROM customers")),
            ("how many invoices are unpaid?", one("SELECT count(*) FROM invoices WHERE paid IS NULL")),
            ("how much are we owed", one("SELECT sum(total)/100.0 FROM invoices WHERE paid IS NULL")),
            ("overdue invoices", one("SELECT count(*) FROM invoices WHERE paid IS NULL AND due<?", TODAY.isoformat())),
            ("open orders", one("SELECT count(*) FROM orders WHERE status='open'")),
            ("total value of orders this month", one(ordered + " AND o.day>=?", month)),
            ("sales this year", one(ordered + " AND o.day>=?", year)),
            ("revenue this year", one("SELECT sum(total)/100.0 FROM invoices WHERE day>=?", year)),
            ("orders this week", one("SELECT count(*) FROM orders WHERE status!='cancelled' AND day>=?", monday)),
            ("how many machines do we have", one("SELECT count(*) FROM machines")),
            ("how many products do we have", one("SELECT count(*) FROM products")),
            ("how many materials do we have", one("SELECT count(*) FROM materials")),
            ("how many machine stops this month", one("SELECT count(*) FROM stops WHERE began>=?", month)),
            ("how many suppliers", one("SELECT count(*) FROM suppliers")),
            ("which materials are below the reorder level", one("SELECT count(*) FROM materials WHERE stock<=reorder")),
            ("how many different products do we sell", one("SELECT count(*) FROM products")),
            ("how many decisions did we write down", one("SELECT count(*) FROM decisions")),
            ("how many faults did we have this month", one("SELECT count(*) FROM faults WHERE day>=?", month)),
            ("how many pieces came back", one("SELECT sum(pieces) FROM faults WHERE outcome='customer'")),
            ("how many steps does the star tracker have", one("SELECT count(*) FROM steps s JOIN products p ON p.id=s.product WHERE p.name='Star tracker'")),
        ):
            said = ask.ask(db, question)
            self.assertTrue(said["answers"], f"{question} {said['missed']}")
            self.assertTrue(any(abs((a["value"] if a["value"] is not None else a["of"]) - right) < .01 or holds([f"{right:.2f}" if isinstance(right, float) else str(right)], a) for a in said["answers"]), f"{question}: {right} {[a['text'] for a in said['answers']]}")

    def test_a_limit_takes_in_exactly_what_it_says(self):
        db = self.company()
        names = [row[0] for row in db.execute("SELECT name FROM customers")]
        for state, where in (("", "1"), ("unpaid ", "i.paid IS NULL")):
            for n in range(1, 6):
                for words, beyond in ((f"more than {n}", n), (f"at least {n}", n - 1), (f"{n} or more", n - 1)):
                    right = {row[0] for row in db.execute(f"SELECT c.name FROM invoices i JOIN orders o ON o.id=i.sale JOIN customers c ON c.id=o.customer WHERE {where} GROUP BY c.id HAVING count(*)>?", (beyond,))}
                    question = f"customers with {words} {state}invoices"
                    said = ask.ask(db, question)["answers"][0]
                    self.assertTrue({name for name in names if name in said["text"]} == right or said["value"] == len(right) > 8, f"{question}: {sorted(right)} {said['text']}")
        cents = [row[0] for row in db.execute("SELECT total FROM invoices")]
        for amount in sorted(cents)[::7]:
            for words, right in (("over", sum(c > amount for c in cents)), ("of at least", sum(c >= amount for c in cents)), ("under", sum(c < amount for c in cents)), ("of at most", sum(c <= amount for c in cents))):
                question = f"how many invoices {words} ${amount / 100:.2f}"
                said = ask.ask(db, question)["answers"][0]
                self.assertEqual(said["of"], right, f"{question}: {said['text']}")

    def test_steps_come_in_order_and_faults_with_their_machine(self):
        db = self.company()
        steps = [r[0] for r in db.execute("SELECT s.name FROM steps s JOIN products p ON p.id=s.product WHERE p.name='Star tracker' ORDER BY s.place")]
        text = ask.ask(db, "how is the star tracker made")["answers"][0]["text"]
        self.assertEqual(sorted(steps, key=text.index), steps)
        most = db.execute("SELECT m.name, count(*) n FROM faults f JOIN runs r ON r.id=f.run JOIN machines m ON m.id=r.machine GROUP BY 1 ORDER BY 2 DESC").fetchone()
        self.assertIn(f"{most[0]} with {most[1]} faults", ask.ask(db, "which machine causes the most faults")["answers"][0]["text"])
        # Only some faults have a cost written down, so a sum of them would mislead.
        self.assertFalse(ask.ask(db, "what do faults cost")["answers"])

    def test_one_field_of_each_record(self):
        db = self.company()
        for table, field, question in (("customers", "email", "email of {}"), ("customers", "contact", "who is the contact at {}"), ("suppliers", "phone", "phone number of {}"), ("products", "stock", "how many {} do we have in stock"), ("materials", "reorder", "reorder level of {}")):
            for name, value in db.execute(f"SELECT name,{field} FROM {table}").fetchall():
                answers = ask.ask(db, question.format(name))["answers"]
                self.assertTrue(any(holds([str(value)], a) for a in answers), f"{question.format(name)}: {value} {[a['text'] for a in answers]}")

    def test_what_stays_on_this_computer_is_not_in_what_somebody_elsewhere_may_read(self):
        db = self.company()
        name, contact, email = db.execute("SELECT name,contact,email FROM customers LIMIT 1").fetchone()
        db.execute("INSERT INTO kept SELECT 'customer', id FROM customers WHERE name=?", (name,))
        db.commit()
        self.assertIn(email, ask.ask(db, f"email of {name}")["answers"][0]["text"])
        business.veil(db)
        for question in (f"email of {name}", "customers", "email of each customer", "orders", "unpaid invoices", "who is our best customer", "sales this year"):
            said = json.dumps(ask.ask(db, question))
            for private in (email, contact):
                self.assertNotIn(private, said, question)
            if name not in question:
                self.assertNotIn(name, said, question)

    def test_a_name_from_a_record_is_only_a_name(self):
        db = self.company()
        db.execute("INSERT INTO customers(name,contact,email,phone) VALUES('Unpaid; DROP TABLE orders --','x','x@x.example','1')")
        db.commit()
        self.assertTrue(ask.ask(db, "email of Unpaid; DROP TABLE orders --")["answers"] is not None)
        self.assertTrue(db.execute("SELECT count(*) FROM orders").fetchone()[0])
        for odd in ("?", "...", "  how   many \n customers ", "£$%&/()=", "a" * 1000, "order " * 160, "wie viele rechnungen sind offen", "请问有多少订单", "1 2 3 4 5", "order 99999999999999999999"):
            self.assertIn("answers", ask.ask(db, odd), odd)
        for refused in ("", "   ", "a" * 1001, None, 5):
            with self.assertRaises(ValueError):
                ask.ask(db, refused)


class OnTheDesk(unittest.TestCase):
    """The same question typed or spoken, with all models off."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.addCleanup(self.desk.close)
        self.desk.start({"name": "Sample", "sample": True})
        rules = b"Hand in receipts within 30 days of the trip.\n\nBook economy class for flights under six hours."
        self.desk.documents.add("Travel rules.txt", BytesIO(rules), len(rules))

    def test_records_first_then_documents_then_an_open_no(self):
        said = self.desk.asked({"text": "how many invoices are unpaid?"})
        self.assertRegex(said["records"][0]["text"], r"^\d+ unpaid invoices")
        self.assertEqual(said["documents"], [])
        said = self.desk.asked({"text": "What class for flights under six hours?"})
        self.assertEqual((said["records"], said["documents"][0]["missing"]), ([], []))
        self.assertEqual(said["documents"][0]["quote"], "Book economy class for flights under six hours.")
        said = self.desk.asked({"text": "Which hotel for flights under six hours?"})
        self.assertEqual(said["documents"][0]["missing"], ["hotel"])
        said = self.desk.asked({"text": "who is the king of france"})
        self.assertEqual((said["records"], said["documents"]), ([], []))
        self.assertTrue(said["unknown"])

    def test_the_command_says_the_same_and_shows_with_its_exit_whether_it_knew(self):
        def command(*words):
            return subprocess.run([sys.executable, str(ROOT / "rattleos"), "--home", str(self.desk.home.parent), "ask", *words], capture_output=True, text=True, timeout=60)
        said = command("how", "many", "invoices", "are", "unpaid")
        self.assertEqual((said.returncode, said.stdout.splitlines()[0]), (0, self.desk.asked({"text": "how many invoices are unpaid"})["records"][0]["text"]), said.stderr)
        said = command("who is the king of france")
        self.assertEqual((said.returncode, said.stdout[:43]), (1, "Neither the records nor the documents say. "))
        # What a document holds is shown, and never steers the terminal: here a new window title, a cleared screen and a line turned around.
        trap = "The \x1b]0;owned\x07zebra \x1b[2Jcrossing \x9b31m closes at \u202enoon every Friday.".encode()
        self.desk.documents.add("Trap.txt", BytesIO(trap), len(trap))
        for more in ([], ["--json"]):
            said = command(*more, "when does the zebra crossing close")
            self.assertIn("zebra", said.stdout)
            self.assertFalse(set(said.stdout) & set("\x1b\x07\x9b\u202e"), said.stdout)

    def test_a_spoken_question_is_answered_without_a_model(self):
        said = self.desk.say({"text": "how many invoices are unpaid"})
        self.assertEqual(said["kind"], "answer")
        self.assertIn("unpaid invoices", said["say"])
        self.assertEqual(self.desk.say({"text": "ship order 47"})["kind"], "do")  # A command stays a command, and is only prepared.

    def test_what_is_kept_ready_is_never_out_of_date(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.addCleanup(desk.close)
        desk.start({"name": "Sample", "sample": True})
        ready = ask.Ready(most=2)
        self.addCleanup(ready.close)
        count = lambda only=None: ready.ask(desk.file, "how many customers do we have", only)["answers"][0]["value"]  # noqa: E731
        before = count()
        engine = next(iter(ready.engines.values()))[1].pid
        self.assertEqual((count(), next(iter(ready.engines.values()))[1].pid), (before, engine))  # Nothing was read again.
        business.run(desk.file, "add_customer", {"name": "Quillon Works"})
        self.assertEqual(count(), before + 1)
        with closing(sqlite3.connect(desk.file)) as db:  # Another program writes.
            db.execute("INSERT INTO customers(name, contact, email, phone) VALUES('Tarn Glass', '', '', '')")
            db.commit()
        self.assertEqual(count(), before + 2)
        self.assertEqual(len(ready.ask(desk.file, "email of Tarn Glass", frozenset({"orders"}))["answers"]), 0)
        for only in ("orders", "machines", "products"):
            ready.ask(desk.file, "how many machines do we have", frozenset({only}))
        self.assertEqual(len(ready.engines), 2)
        engines = [e for _, e in ready.engines.values()]
        ready.close()
        self.assertTrue(all(e.poll() is not None for e in engines))

    def test_a_firm_that_is_called_just_that_comes_before_its_namesakes(self):
        held = {"now": "2026-12-30T10:00", "currency": "USD", "customers": [{"id": 1, "name": "Acme", "email": "a@acme.example"}, {"id": 2, "name": "Acme Europe", "email": "e@acme.example"}]}
        self.assertIn("a@acme.example", ask.read(held, "email of Acme")["answers"][0]["text"])
        self.assertNotIn("e@acme.example", ask.read(held, "email of Acme")["answers"][0]["text"])
        self.assertIn("e@acme.example", ask.read(held, "email of Acme Europe")["answers"][0]["text"])


if __name__ == "__main__":
    unittest.main()
