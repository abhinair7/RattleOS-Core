"""A company's own database is asked where it is, and what most of the trouble in it has in common is named only if it is more than chance."""

from contextlib import closing
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import random
import re
import shutil
import sqlite3
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

from apps import business
from launcher import bases, causes, finds, given, instinct, known, theirs
from launcher.desk import Desk
from launcher.policy import Policy

ROOT = Path(__file__).parent.parent
NOW = datetime(2026, 12, 30, 17)
WORD = "secret"
HEAD = ["id", "created_at", "customer", "amount", "currency", "method", "bank", "status", "error"]


def server(rest, word=WORD, how="postgresql"):
    return "://".join((how, f"ann:{word}@{rest}"))


def money(cents):
    return f"${cents / 100:,.2f}".replace(".00", "")


def payments(n, sick="Fjord", since=datetime(2026, 12, 30, 14, 5), until=None, rate=.7, seed=1):
    r, out = random.Random(seed), []
    for i in range(n):
        at, bank = NOW - timedelta(days=2) * (n - i) / n, r.choice(["Alder", "Birch", "Cedar", "Dune", "Fjord"])
        bad = r.random() < (rate if bank == sick and at >= since and (not until or at < until) else .02)
        out.append([i, at.strftime("%Y-%m-%d %H:%M:%S"), f"Shop {r.randint(1, 400)}", r.randint(100, 9000) / 100, "USD", r.choice(["card", "wallet"]), bank, "failed" if bad else "succeeded", "issuer down" if bad else None])
    return out


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class TheirsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.file = self.home / "shop.db"

    def make(self, sql, rows=(), table="payments"):
        with closing(sqlite3.connect(self.file)) as db:
            db.executescript(sql)
            if rows:
                db.executemany(f"INSERT INTO {table} VALUES({','.join('?' * len(rows[0]))})", rows)
            db.commit()

    def answer(self, table="payments", now=NOW):
        return theirs.answer(SimpleNamespace(home=self.home), {"file": str(self.file)}, "", table, money, now)

    def pay(self, rows):
        self.make("CREATE TABLE payments(id INTEGER PRIMARY KEY, created_at DATETIME, customer TEXT, amount NUMERIC, currency TEXT, method TEXT, bank TEXT, status TEXT, error TEXT); CREATE INDEX at ON payments(created_at)", rows)

    def test_one_call_instead_of_a_thousand_rows(self):
        self.pay(payments(20_000))
        before = hashlib.sha256(self.file.read_bytes()).hexdigest()
        said = self.answer()
        self.assertRegex(said["say"], r"^Most of the payments that failed since 2:0[4-7] pm come from one bank, Fjord\. Call them first\.$")
        self.assertIn(["What it says", "issuer down"], said["rows"])
        self.assertEqual(hashlib.sha256(self.file.read_bytes()).hexdigest(), before)
        self.assertEqual([f.name for f in self.home.iterdir()], ["shop.db"])

    def test_a_list_and_a_database_say_the_same(self):
        rows = payments(6000)
        self.pay(rows)
        listed = given.answer("payments.csv", HEAD, [["" if v is None else str(v) for v in r] for r in rows], money, today=NOW.date())
        there = self.answer()
        plain = lambda text: re.sub(r"\$|(?<=\d)\.\d\d(?= didn)", "", text)  # noqa: E731  # Large sums are told without the cents there.
        self.assertEqual((listed["say"], plain(listed["more"])), (there["say"], plain(there["more"])))

    def test_without_a_cause_none_is_named(self):
        for seed in range(6):
            self.file.unlink(missing_ok=True)
            self.pay(payments(4000, sick=None, seed=seed))
            said = self.answer()
            self.assertRegex(said["say"], "of the payments failed, about as usual", seed)
            self.assertTrue(said["calm"])

    def test_what_is_over_is_not_called_new_and_silence_is_not_the_end(self):
        self.pay(payments(20_000, since=datetime(2026, 12, 30, 9), until=datetime(2026, 12, 30, 12)))
        self.assertRegex(self.answer()["say"], r"from (?:9:0\d|8:5\d) am to about 12:00 pm come from one bank, Fjord\. It is over")
        few = [["12:00", 10, 6], ["13:00", 10, 7], ["14:00", 2, 0]]
        self.assertEqual(causes.spell([[f"{h:02}:00", 200, 2] for h in range(12)] + few), (12, 14))

    def test_the_customer_who_owes_most_of_it(self):
        r, today = random.Random(2), NOW.date()
        rows = [(f"{1000 + i}", c := "Marlow Ltd" if i % 9 == 0 else f"Firm {r.randint(1, 90)}", str(today - timedelta(r.randint(-40, 200))), r.randint(1000, 9000) / 100, "open" if r.random() < (.8 if c == "Marlow Ltd" else .04) else "paid") for i in range(5000)]
        self.make("CREATE TABLE invoices(number TEXT, customer TEXT, due_date DATE, amount NUMERIC, status TEXT)", rows, "invoices")
        said = self.answer("invoices")
        late = [x for x in rows if x[4] == "open" and x[2] < str(today)]
        self.assertTrue(said["say"].startswith(f"{len(late):,} of "), said["say"])
        self.assertIn(f"together {money(round(sum(x[3] for x in late) * 100))}", said["say"])
        self.assertIn("Most of them come from one customer, Marlow Ltd", said["more"])
        self.assertEqual(len(said["rows"]), 6)

    def test_euros_and_dollars_are_not_added_up(self):
        rows = [[*r[:4], "EUR" if i % 2 else "USD", *r[5:]] for i, r in enumerate(payments(6000))]
        self.pay(rows)
        listed = given.answer("payments.csv", HEAD, [["" if v is None else str(v) for v in r] for r in rows], money, today=NOW.date())
        for said in (self.answer(), listed):
            self.assertNotIn("Together", said["more"])
            self.assertTrue(said["more"].endswith("more than one currency, so I didn’t add them up."), said["more"])
        bills = [["1", "Ash", "2026-01-02", "€900.00"], ["2", "Elm", "2026-01-01", "$100.00"]]
        said = given.answer("bills.csv", ["Invoice", "Customer", "Due", "Amount"], bills, money, today=NOW.date())
        self.assertNotIn("1,000", json.dumps(said))
        self.assertIn("Start with Invoice 2, Elm", said["more"])

    def test_what_runs_low_and_what_says_nothing(self):
        self.make("CREATE TABLE parts(name TEXT, in_stock INT, reorder_level INT); CREATE TABLE notes(text TEXT)", [(f"Part {i}", i, 5) for i in range(30)], "parts")
        self.assertEqual(self.answer("parts")["say"], "6 of 30 parts are at or below the level at which you want a warning.")
        self.assertIsNone(self.answer("notes"))

    def test_an_address_says_what_is_wrong_with_it(self):
        note = self.home / "a.txt"
        note.write_text("hello")
        for address, why in {"mysql://a@b/c": "only PostgreSQL and SQLite", str(note): "isn’t an SQLite database", "nowhere.db": "Give me the address", "": "Give me the address", "postgresql://h:x/y": "can’t read that address"}.items():
            with self.assertRaisesRegex(ValueError, why):
                theirs.place({"address": address})
        at, password, authority = theirs.place({"address": server("db.example.com:6432/shop?sslrootcert=/ca.pem", WORD.replace("t", "%40"))})
        self.assertEqual((at["host"], at["port"], at["user"], at["database"], password, authority), ("db.example.com", 6432, "ann", "shop", WORD.replace("t", "@"), "/ca.pem"))

    def test_a_view_is_refused_by_name_too(self):
        self.make("CREATE TABLE a(id INTEGER, status TEXT); CREATE VIEW peek AS SELECT * FROM a; CREATE VIRTUAL TABLE notes USING fts5(text)", [(1, "failed")], "a")
        desk = SimpleNamespace(home=self.home)
        self.assertEqual([t["table"] for t in theirs.said(desk, {"file": str(self.file)}, {"tables": True})["tables"] if not t["table"].startswith("notes")], ["a"])
        for name in ("peek", "notes", "sqlite_schema", "gone"):
            with self.assertRaisesRegex(ValueError, "no such table", msg=name):
                theirs.pin(desk, {"place": {"file": str(self.file)}, "table": name})

    def test_a_password_in_a_question_is_written_nowhere(self):
        gone = lambda rest, **more: server(rest, "…", **more)  # noqa: E731
        for text, left in {f"Why does {server('db/x')} fail?": f"Why does {gone('db/x')} fail?", f"use {server('h/x', how='https')} and {server('d')}": f"use {gone('h/x', how='https')} and {gone('d')}",
                           f"jdbc:postgresql://h/x?user=a&password={WORD}&ssl=1": "jdbc:postgresql://h/x?user=a&password=…&ssl=1", server("db/x", f"{WORD}/a@b"): gone("db/x")}.items():
            self.assertEqual(theirs.hushed(text), left)
        for text, left in {f"host=h user=a password={WORD} dbname=x": "host=h user=a password=… dbname=x", f"Server=h; Pwd = '{WORD} ;x'; Database=y": "Server=h; Pwd = …; Database=y", f"PGPASSWORD={WORD} psql": "PGPASSWORD=… psql",
                           f'password="{WORD} x" sslmode=require': "password=… sslmode=require", f"PWD={{{WORD};1}};UID=a": "PWD=…;UID=a"}.items():
            self.assertEqual(theirs.hushed(text), left)
        for odd in ("{a}}b;c}", "'a''b c'", '"a""b;c"', "a&b;c", "a b", "'a b", "{a b", "a;b;", r"'a\'b c'"):
            for text in (f"Server=h;Password={odd};Database=y", f"Server=h;Password={odd}"):
                left = theirs.hushed(text)
                self.assertTrue(left.startswith("Server=h;Password=…"), left)
                self.assertRegex(left, r"^Server=h;Password=…(?:;Database=y| b)?$" if odd == "a b" else r"^Server=h;Password=…(?:;Database=y)?$", odd)
        began = datetime.now()
        for long in ("password=" + "&" * 40_000, "password='" + "a\\" * 20_000, "password={" + "}}" * 20_000, "password=" + "a b;" * 10_000):
            theirs.hushed(long)
        self.assertLess((datetime.now() - began).total_seconds(), 3)
        self.assertEqual(theirs.hushed({"before": [{"ask": server("d")}], "n": 1, "on": True}), {"before": [{"ask": gone("d")}], "n": 1, "on": True})
        for plain in ("Who owes us money?", "See http://host:8080/a?mail=ann@b.c", "a = b", "if password == x", "Mail ann@example.com: is it 5:30?"):
            self.assertEqual(theirs.hushed(plain), plain)
        desk = Desk(self.home / "desk", Policy(True), lambda: [], lambda *a: None)
        self.addCleanup(desk.close)
        desk.start({"name": "Orion", "currency": "USD", "tax": "0", "sample": True})
        said = f"Why is {server('db/x')} slow?"
        ways = [("office", {"do": do, "text": said}) for do in ("ask", "crew", "beside", "where")] + [(name, {"text": said, "question": said, "before": {"ask": said}}) for name in ("answer", "say", "point", "find", "note-text", "memory", "agents")]
        for name, body in ways:
            try:
                self.assertNotIn(WORD, json.dumps(desk.post(f"/api/desk/{name}", body)), name)
            except (ValueError, RuntimeError, LookupError, TypeError):
                pass
        desk.close()
        self.assertFalse([f.name for f in (self.home / "desk").rglob("*") if f.is_file() and WORD.encode() in f.read_bytes()])

    def test_it_stands_on_the_start_page_and_says_so_when_it_is_gone(self):
        self.pay(payments(5000))
        desk = Desk(self.home / "desk", Policy(True), lambda: [], lambda *a: None)
        self.addCleanup(desk.close)
        desk.start({"name": "Orion", "currency": "USD", "tax": "0", "sample": False})
        post = lambda **body: desk.post("/api/desk/office", body)  # noqa: E731
        said = post(do="theirs", address=str(self.file))
        self.assertEqual((said["table"], said["others"]), ("payments", []))
        kept = post(do="pin theirs", place=said["place"], table=said["table"], schema=said["schema"])
        self.assertEqual(desk.get("/api/desk/pins")["pins"][0]["text"], said["say"])
        self.assertEqual(post(do="ask", text=kept["ask"])["say"], said["say"])
        self.file.unlink()
        self.assertEqual(desk.get("/api/desk/pins")["pins"][0]["text"], said["say"])  # Asked once in five minutes, and not at every look.
        theirs.held.clear()
        self.assertEqual(desk.get("/api/desk/pins")["pins"][0]["text"], "I can’t look into payments now.")


class LongTests(unittest.TestCase):
    """What a company with many years of records needs."""

    def test_a_long_history_is_read_once(self):
        today, r = date(2026, 12, 30), random.Random(5)
        bills = []
        for i in range(30_000):
            d = today - timedelta(r.randint(0, 900))
            due = d + timedelta(14)
            paid = d + timedelta(r.randint(3, 30))
            bills.append({"customer": f"Firm {r.randint(1, 3000)}", "id": i, "day": str(d), "due": str(due), "paid": str(paid) if paid <= today else None, "total": 5})
        read = lambda name: bills if name == "invoices" else []  # noqa: E731
        began = datetime.now()
        whole = finds.replay(read, today)["invoice"]
        self.assertLess((datetime.now() - began).total_seconds(), 5)  # Each against each took minutes.
        for s in r.sample(whole["said"], 40):  # And it says what counting anew for each one says.
            b = next(x for x in bills if x["id"] == s["id"])
            before = [x for x in bills if x["customer"] == b["customer"] and (x["day"], x["id"]) < (b["day"], b["id"]) and (x["paid"] and x["paid"] <= b["day"] or x["due"] < b["day"])]
            self.assertEqual((s["of"], s["was"]), (len(before), sum(not (x["paid"] and x["paid"] <= b["day"]) or x["paid"] > x["due"] for x in before)))

    def company(self, n, every=50):
        """n orders, all shipped. One in `every` is still to be paid, the oldest too."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        desk = Desk(Path(folder.name).resolve(), Policy(True), lambda: [], lambda *a: None)
        self.addCleanup(desk.close)
        desk.start({"name": "Big", "currency": "USD", "tax": "0", "sample": False})
        ago = lambda d: str(date.today() - timedelta(d))  # noqa: E731
        with closing(sqlite3.connect(desk.file)) as db:
            db.executemany("INSERT INTO customers VALUES(?,?,'','','')", ((i, f"Firm {i}") for i in range(1, n // 10 + 1)))
            db.executemany("INSERT INTO products(id,sku,name,price,stock,reorder) VALUES(?,?,?,1000,5,1)", ((i, f"S{i}", f"P{i}") for i in range(1, 6)))
            db.executemany("INSERT INTO orders(id,customer,day,status,shipped) VALUES(?,?,?,'shipped',?)", ((i, i % (n // 10) + 1, ago(90), ago(80)) for i in range(1, n + 1)))
            db.executemany("INSERT INTO lines(sale,product,quantity,price) VALUES(?,?,1,1000)", ((i, i % 5 + 1) for i in range(1, n + 1)))
            db.executemany("INSERT INTO invoices(sale,day,due,tax,total,paid) VALUES(?,?,?,0,1000,?)", ((i, ago(60), ago(30), None if i % every == 1 else ago(20)) for i in range(1, n + 1)))
            db.commit()
        return desk

    def test_the_page_gets_what_is_open_and_finds_the_rest(self):
        desk = self.company(3000)
        page = desk.get("/api/desk")
        ids, open_ = {o["id"] for o in page["orders"]}, set(range(1, 3001, 50))
        self.assertTrue(open_ <= ids)  # What still needs somebody is there, however old it is.
        self.assertEqual((len(ids), page["older"]), (len(open_ | set(range(2001, 3001))), 3000 - len(ids)))
        self.assertEqual({i["order"] for i in page["invoices"]}, ids)
        self.assertTrue({o["customer"] for o in page["orders"]} <= {c["name"] for c in page["customers"]})
        self.assertEqual(page["habits"]["Firm 8"], [40, 10])  # Counted in all of its orders, not only in the three that are there.
        self.assertNotIn("overdue_invoices", page["summary"])
        whole = desk.post("/api/desk/more", {"customer": "Firm 8"})
        self.assertEqual([o["id"] % 300 for o in whole["orders"]], [7] * 10)
        self.assertEqual({o["id"] for o in desk.post("/api/desk/more", {"find": "777"})["orders"]}, {777, 1777, 2777})
        self.assertEqual(len(desk.post("/api/desk/more", {"product": "P1"})["orders"]), 600)
        for bad in ({}, {"habits": "x"}):
            with self.assertRaises(ValueError):
                desk.post("/api/desk/more", bad)
        self.assertEqual(desk.post("/api/desk/more", {"find": "' OR 1=1 --"})["orders"], [])

    def test_a_small_company_gets_everything_at_once(self):
        page = self.company(200).get("/api/desk")
        self.assertEqual((len(page["orders"]), page["older"]), (200, 0))

    def test_sixty_late_payers_are_told_in_a_few_lines(self):
        desk = self.company(3000, 49)
        say, rows, _ = known.today(desk, lambda name: business.run(desk.file, name, {}), money)
        self.assertRegex(say, r"^(?:Ask )?Firm \d+ .*\$10.* 61 more things after that\.$")
        self.assertLessEqual(len(rows), 9)
        self.assertTrue(any("more late payers" in r[0] for r in rows), rows)

    def test_chance_is_the_same_worked_out_the_short_way(self):
        for a, n, b, m in ((40, 600, 30, 900), (3, 501, 0, 2000), (200, 900, 210, 1100), (0, 700, 5, 700)):
            all_, bad = n + m, a + b
            exact = sum(instinct.comb(n, k) * instinct.comb(m, bad - k) for k in range(a, min(n, bad) + 1) if bad - k <= m) / instinct.comb(all_, bad)
            self.assertAlmostEqual(instinct.tail(a, n, b, m) / exact, 1, 8)

    @unittest.skipUnless(shutil.which("node"), "node isn't installed")
    def test_an_address_is_never_taken_for_a_question(self):
        """A password can stand in it, so it must not reach the history of the talk."""
        page = (ROOT / "launcher/page/home.js").read_text()
        line = "\n".join(re.search(rf"^const {name} = .*", page, re.M)[0] for name in ("addressIn", "wantsBase"))
        cases = {server("db.example.com/shop"): True, f"Look at {server('c/d')}, please.": True, "Ask our own database": True, "connect to my database.": True, "What is a database?": False, "Who owes us money?": False, "read the invoice": False,
                 "We want to connect our database": True, "Can you hook up our company database?": True, "Our data is in Postgres, connect it": True, "Please connect our SQL Server": True,
                 "Set up our database": True, "Set up a database for my contacts": False, "Make a database": False, "Our data is wrong": False, "Connect my calendar": False}
        out = subprocess.run(["node", "-e", f"{line}\nconsole.log(JSON.stringify({json.dumps(list(cases))}.map(t => !!addressIn(t) || wantsBase(t))))"], capture_output=True, text=True)
        self.assertEqual(json.loads(out.stdout), list(cases.values()))

    @unittest.skipUnless(shutil.which("node"), "node isn't installed")
    def test_no_name_stands_twice_in_the_scripts_of_the_page(self):
        """They share one room. A name that is declared a second time takes a whole script out of the page."""
        files = [*sorted((ROOT / "launcher/page").glob("*.js")), ROOT / "launcher/desk.js"]
        whole = "\n;\n".join(re.sub(r"^'use strict';", "", f.read_text()) for f in files)
        done = subprocess.run(["node", "-"], input=f"new (require('vm').Script)({json.dumps(whole)})", capture_output=True, text=True)  # Linux takes no word this long.
        self.assertEqual(done.returncode, 0, done.stderr[-600:])


if __name__ == "__main__":
    unittest.main()
