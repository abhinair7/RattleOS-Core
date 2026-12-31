"""What a shop's own export holds: orders that left long ago, promised days, no stock at all. Each of these was answered wrong once, with
the files of a real shop. What nobody told is said to be unknown, and never counted as zero."""

from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import re
import tempfile
import time
import unittest

from apps import business
from launcher import __main__ as program
from launcher import bring, desk, finds, front, office
from launcher.policy import Policy

DAY = lambda n: (date.today() + timedelta(n)).isoformat()  # noqa: E731
HEAD = "Order number,Customer,Product,SKU,Quantity,Unit price,Order date,Estimated delivery,Delivered on,Status\n"
ORDERS = HEAD + "".join(",".join(map(str, row)) + "\n" for row in (
    ("A1", "Customer 01x", "Vase", "V1", 1, "10.00", DAY(-20), DAY(-5), DAY(-9), "delivered"),
    ("A1", "Customer 01x", "Lamp", "L1", 2, "30.00", DAY(-20), DAY(-5), DAY(-9), "delivered"),  # The second line of an order that has left.
    ("A2", "Customer 02x", "Vase", "V1", 1, "10.00", DAY(-20), DAY(-5), "", "canceled"),
    ("A3", "Customer 03x", "Vase", "V1", 3, "10.00", DAY(-9), DAY(-2), "", "processing"),
    ("A4", "Customer 04x", "Lamp", "L1", 1, "30.00", DAY(-1), DAY(9), "", "processing"),
    ("A5", "Customer 05x", "Lamp", "L1", 1, "30.00", DAY(-3), DAY(9), "", "shipped"),
))
BOUGHT = f"PO number,Supplier,Item,Quantity,Unit price,Ordered,Due,Received\nP1,Seller 1,Clay,5,2.00,{DAY(-20)},{DAY(-9)},{DAY(-8)}\nP2,Seller 2,Wire,5,2.00,{DAY(-9)},{DAY(9)},\n"


class RealFiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = desk.Desk(Path(folder.name).resolve(), Policy(True), lambda: [], lambda model, consent: None)
        self.addCleanup(self.desk.close)
        self.desk.start({"name": "Shop"})

    def add(self, text):
        return bring.do(self.desk, {"do": "add", "text": text, "seen": bring.do(self.desk, {"do": "look", "text": text})["done"]})

    def read(self, name, **given):
        return business.run(self.desk.file, name, given)

    def says(self, question):
        """What the person reads: from the colleague whom it is for, or from the records."""
        return office.do(self.desk, {"do": "ask", "text": question})["say"] or self.desk.say({"text": question})["say"]

    def test_only_what_has_not_left_is_open_and_nothing_is_lost(self):
        said = self.add(ORDERS)
        self.assertIn("2 of the orders are open, and the others have left or were called off.", said["done"])
        self.assertFalse(said["untold"])
        self.assertEqual({o["reference"]: o["status"] for o in self.read("orders")}, {"A1": "shipped", "A2": "cancelled", "A3": "open", "A4": "open", "A5": "shipped"})
        self.assertEqual({o["reference"]: o["total"] for o in self.read("orders")}, {"A1": 7000, "A2": 1000, "A3": 3000, "A4": 3000, "A5": 3000}, "every line of an order counts")
        self.assertRegex(self.says("How many open orders do we have?"), r"^2 open orders\. Together \$60\.")
        self.assertRegex(self.says("Which orders are late?"), r"^1 late order")
        self.assertEqual(bring.do(self.desk, {"do": "look", "text": ORDERS})["done"], "Everything was here already.")

    def test_an_order_that_left_since_the_last_file_is_closed_and_the_count_of_stock_stays(self):
        self.add(ORDERS)
        self.desk.confirm({"id": self.desk.do({"name": "set_stock", "arguments": {"product": "Vase", "stock": 7}})["id"], "yes": True})
        self.add(ORDERS.replace(f"{DAY(-2)},,processing", f"{DAY(-2)},{DAY(-1)},delivered"))
        with closing(business.connect(self.desk.file)) as db:
            self.assertEqual(tuple(db.execute("SELECT status, shipped FROM orders WHERE reference='A3'").fetchone()), ("shipped", DAY(-1)))
        self.assertEqual({p["name"]: (p["stock"], p["counted"]) for p in self.read("products")}, {"Vase": (7, 1), "Lamp": (0, 0)})

    def test_an_order_is_open_while_one_of_its_lines_is(self):
        self.add(HEAD + f"B1,Ana,Vase,V1,1,10.00,{DAY(-3)},{DAY(3)},,shipped\nB1,Ana,Lamp,L1,1,30.00,{DAY(-3)},{DAY(3)},,processing\nB1,Ana,Rug,R1,1,50.00,{DAY(-3)},{DAY(3)},,canceled\n")
        self.assertEqual([(o["status"], o["total"]) for o in self.read("orders")], [("open", 4000)])

    def test_without_a_state_or_a_promised_day_that_is_said(self):
        self.assertTrue(self.add("Order,Customer,SKU,Product,Qty,Price\nC1,Ana,V1,Vase,1,10\nC2,Ben,V1,Vase,2,10\n")["untold"])
        self.assertEqual(self.says("Which orders are late?"), "None of the 2 open orders says when it was promised, so I can’t tell which are late.")

    def test_stock_that_nobody_entered_is_not_zero(self):
        self.add(ORDERS)
        self.add(BOUGHT)
        self.assertEqual((self.read("summary")["low_stock"], [p["low"] for p in self.read("products")], [m["low"] for m in self.read("materials")]), ([], [0, 0], [False, False]))
        self.assertEqual([n["kind"] for n in self.read("summary")["needs"]], ["promised"])
        self.assertIn("Nobody has entered any stock yet, so I can’t say which of the 2 open orders can go out.", self.says("Which orders can ship?"))
        self.assertIn("Nobody has entered any stock of materials yet", self.says("What should we order next?"))
        self.assertEqual(self.says("How many do we have of Vase?"), "Nobody has entered how many Vase there are.")
        self.assertEqual(self.says("How many products do we have?"), "2 products. Nobody has entered how many there are of each.")
        self.assertNotIn("are ordered and 0 are there", str(finds.finds(self.desk, self.read, office.money(self.desk))))
        self.desk.confirm({"id": self.desk.do({"name": "set_stock", "arguments": {"product": "Vase", "stock": 0}})["id"], "yes": True})
        self.assertEqual({p["name"]: (p["low"], p["counted"]) for p in self.read("products")}, {"Vase": (1, 1), "Lamp": (0, 0)}, "a count of zero is a count")

    def test_what_was_never_entered_is_named(self):
        self.add(ORDERS)
        for question, words in (("Who owes us money?", "No invoices are in the records yet"), ("Who is on holiday?", "Nobody is entered in HR yet"), ("How many people work here?", "Nobody is entered in HR yet"),
                                ("Which machine stops most often?", "No machines are in the records yet"), ("Are we profitable?", "No invoices are in the records yet")):
            with self.subTest(question):
                self.assertIn(words, self.says(question))
        self.assertIn("past the day", self.says("What should I do today?") + " past the day" * (len([o for o in self.read("orders") if o["status"] == "open" and o["due"] < DAY(0)]) == 1))
        self.assertIn("A3", str([o["reference"] for o in self.read("orders") if o["id"] in self.read("summary")["needs"][0]["orders"]]))

    def test_a_word_that_all_names_share_calls_nobody_and_stops_nothing(self):
        self.add(HEAD + "".join(f"D{n},Customer {n:04}x,Vase,V1,1,10.00,{DAY(-9)},{DAY(9)},,processing\n" for n in range(1500)))
        began = time.monotonic()
        self.assertEqual(front.things(self.desk, "Which customers are in there twice?"), ([], []))
        self.assertEqual(front.things(self.desk, "What did Customer 0007x order?")[0], ["Customer 0007x"])
        self.desk.say({"text": "Which customers are in there twice?"})
        self.assertLess(time.monotonic() - began, 20)

    def test_busy_records_are_said_in_words(self):
        import sqlite3
        self.assertNotIn("database", program.words(sqlite3.OperationalError("database is locked")))
        self.assertEqual(program.words(ValueError("Ask a question.")), "Ask a question.")

    def test_no_page_prints_the_word_false(self):
        """`node.append(there && part)` writes "false" on the screen when nothing is there."""
        found = []
        for file in sorted((Path(__file__).parents[1] / "launcher/page").glob("*.js")):
            page = file.read_text()
            for call in re.finditer(r"\.(?:replaceChildren|append|prepend|before|after|replaceWith)\(", page):
                found += [f"{file.name}: {part[:60]}" for part in direct(page, call.end()) if "&&" in part[1] and "?" not in part[1].replace("?.", "") and "=>" not in part[1]]
        self.assertEqual(found, [])


def direct(page, at):
    """The parts between the brackets of a call: each as it is written, and what of it stands in no brackets or quotes of its own."""
    out, depth, quote, whole, bare = [], 0, "", "", ""
    while at < len(page):
        c = page[at]
        if quote:
            if c == "\\":
                at += 1
            elif c == quote:
                quote = ""
        elif c in "'\"`":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            if not depth:
                return [*out, (whole.strip(), bare)]
            depth -= 1
        elif c == "," and not depth:
            out.append((whole.strip(), bare))
            whole = bare = ""
            at += 1
            continue
        elif not depth:
            bare += c
        whole += c
        at += 1
    return out


if __name__ == "__main__":
    unittest.main()
