"""Files from other programs: Excel and CSV, read, shown, and added after a yes."""

import base64
from contextlib import closing
import csv
from datetime import date, timedelta
import io
from pathlib import Path
import tempfile
import types
import unittest
import zipfile

from apps import business, supply
from apps.bring import BOUGHT
from launcher import bring, sheets
from launcher.bases import ask as engine

DUE = (date.today() + timedelta(days=20)).strftime("%m/%d/%Y")
ORDERS = f"""Order No,Customer,Part No,Description,Qty,Due Date,Machine,Op,Setup Hrs,Run Min/Pc
WO-1,Keller Pump Co,P-10,Impeller hub,120,{DUE},Lathe 3,10,2.5,6.4
WO-1,Keller Pump Co,P-10,Impeller hub,120,{DUE},Mill 2,20,1.5,4.2
WO-2,Aerotek,A-7,Bracket,40,{DUE},Mill 2,10,4,22
"""


def sheet(rows, dated=()):
    """The XML of one sheet. Texts stand in the cell, numbers as they are, and the columns in `dated` have the style of a date."""
    cell = lambda r, c, v: "" if v is None else f'<c r="{chr(65 + c)}{r}" s="{int(c in dated)}"><v>{v}</v></c>' if isinstance(v, (int, float)) and not isinstance(v, bool) else f'<c r="{chr(65 + c)}{r}" t="b"><v>{int(v)}</v></c>' if isinstance(v, bool) else f'<c r="{chr(65 + c)}{r}" t="{v[0]}">{v[1]}</c>' if isinstance(v, tuple) else f'<c r="{chr(65 + c)}{r}" t="inlineStr"><is><t>{v}</t></is></c>'  # noqa: E731
    lines = "".join(f'<row r="{r}">{"".join(cell(r, c, v) for c, v in enumerate(row))}</row>' for r, row in enumerate(rows, 1))
    return f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{lines}</sheetData></worksheet>'


def book(*pages, shared=(), early=False, **more):
    """An Excel file as the page sends it. Each page is (name, state, XML)."""
    space = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as box:
        box.writestr("xl/workbook.xml", f'<workbook {space} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><workbookPr date1904="{int(early)}"/><sheets>' + "".join(f'<sheet name="{name}" sheetId="{n}" state="{state}" r:id="r{n}"/>' for n, (name, state, _) in enumerate(pages, 1)) + "</sheets></workbook>")
        box.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(f'<Relationship Id="r{n}" Target="worksheets/sheet{n}.xml"/>' for n in range(1, len(pages) + 1)) + "</Relationships>")
        box.writestr("xl/styles.xml", f'<styleSheet {space}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
        box.writestr("xl/sharedStrings.xml", f"<sst {space}>" + "".join(f"<si>{s}</si>" for s in shared) + "</sst>")
        for n, (_, _, xml) in enumerate(pages, 1):
            box.writestr(f"xl/worksheets/sheet{n}.xml", xml)
        for name, raw in more.items():
            box.writestr(name, raw)
    return base64.b64encode(out.getvalue()).decode()


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "company.sqlite"
        business.start(self.path, "Orion")
        self.desk = types.SimpleNamespace(file=self.path)

    def do(self, what, text, **more):
        return bring.do(self.desk, {"do": what, "text": text, **more})

    def add(self, text, **more):
        return self.do("add", text, seen=self.do("look", text, **more)["done"], **more)

    def rows(self, sql, *values):
        with closing(business.connect(self.path)) as db:
            return [tuple(r) for r in db.execute(sql, values)]

    def test_invoices_join_the_orders_they_name(self):
        self.add(ORDERS)
        given = ("Invoice No,Customer,Order No,Invoice Date,Due Date,Amount,Status\n"
                 "INV-41,Keller Pump Co,WO-1,3/1/2026,3/31/2026,900.00,Unpaid\n"
                 "INV-42,Aerotek,WO-2,3/2/2026,4/1/2026,100.00,Paid\n"
                 "INV-43,Aerotek,WO-2,3/3/2026,4/2/2026,5.00,Unpaid\n"
                 "INV-44,Aerotek,WO-9,3/3/2026,4/2/2026,5.00,Unpaid\n")
        seen = self.do("look", given)
        self.assertEqual((seen["kind"], seen["lacks"]), ("invoices", []))
        said = self.add(given)
        self.assertEqual((said["done"], [w["row"] for w in said["wrong"]]), ("Added 2 invoices.", [4, 5]))
        self.assertEqual(self.rows("SELECT id,day,due,total,paid FROM invoices ORDER BY id"),
                         [(41, "2026-03-01", "2026-03-31", 90000, None), (42, "2026-03-02", "2026-04-01", 10000, "2026-03-02")])
        self.assertEqual(self.add(given)["done"], "Everything was here already.")
        with closing(business.connect(self.path)) as db:
            self.assertEqual([(i["customer"], i["status"]) for i in business.invoices(db, status="unpaid")], [("Keller Pump Co", "overdue")])

    def test_an_order_is_found_by_the_number_it_came_with(self):
        given = ("Order,Customer,Product,Quantity\n2104,Aerotek,Bracket,3\nSO-2105,Aerotek,Bracket,1\nX-2104,Keller Pump Co,Bracket,2\n")
        self.add(given)
        self.assertEqual(self.rows("SELECT id,reference FROM orders ORDER BY id"), [(2104, "2104"), (2105, "SO-2105"), (2106, "X-2104")], "a number that is taken isn't given twice")

    def test_orders_come_with_customers_products_machines_and_steps(self):
        seen = self.do("look", ORDERS)
        self.assertEqual((seen["kind"], seen["lacks"], seen["out"], seen["total"]), ("orders", [], 0, 3))
        self.assertEqual([c["means"] for c in seen["columns"]], ["order", "customer", "code", "product", "quantity", "due", "machine", "place", "setup", "each"])
        self.assertEqual(self.rows("SELECT count(*) FROM orders"), [(0,)], "looking adds nothing")
        said = self.add(ORDERS)
        self.assertEqual(said["done"], "Added 2 customers, 2 products, 2 orders, 2 machines, 3 work steps and 2 work orders.")
        due = (date.today() + timedelta(days=20)).isoformat()
        self.assertEqual(self.rows("SELECT reference, due, status FROM orders ORDER BY id"), [("WO-1", due, "open"), ("WO-2", due, "open")])
        self.assertEqual(self.rows("SELECT quantity FROM lines ORDER BY id"), [(120,), (40,)], "two steps of one part aren't two lines")
        self.assertEqual(self.rows("SELECT m.name, s.each, s.setup FROM steps s JOIN machines m ON m.id=s.machine ORDER BY s.id"), [("Lathe 3", 384, 150), ("Mill 2", 252, 90), ("Mill 2", 1320, 240)])
        self.assertEqual(self.rows("SELECT m.name, j.quantity, j.due FROM jobs j JOIN machines m ON m.id=j.machine ORDER BY j.id"), [("Lathe 3", 120, due), ("Mill 2", 40, due)])
        again = self.do("look", ORDERS)
        self.assertEqual((again["done"], again["new"], again["changed"]), ("Everything was here already.", "", ""))
        self.assertIsNone(self.add(ORDERS)["change"], "the same file twice changes nothing")

    def test_what_changed_is_changed_and_what_left_the_list_is_named(self):
        self.add(ORDERS)
        later = ORDERS.replace(",120,", ",90,").rsplit("WO-2", 1)[0]
        said = self.add(later)
        self.assertEqual((said["done"], said["gone"], said["missing"]), ("Updated 1 order and 1 work order.", ["WO-2"], 1))
        self.assertEqual(self.rows("SELECT quantity FROM lines ORDER BY id"), [(90,), (40,)])
        self.assertEqual(self.rows("SELECT status FROM orders"), [("open",), ("open",)], "nobody but a person says that an order is gone")

    def test_an_order_goes_in_whole_or_stays_out_whole(self):
        said = self.add(ORDERS.replace("120,", "about 120,", 1))
        self.assertEqual([w["row"] for w in said["wrong"]], [2, 3])
        self.assertIn("about 120", said["wrong"][0]["why"])
        self.assertIn("the same order as row 2", said["wrong"][1]["why"])
        self.assertEqual(said["done"], "Added 1 customer, 1 product, 1 order, 1 machine, 1 work step and 1 work order.", "what stayed out isn't counted")
        self.assertEqual(self.rows("SELECT name FROM customers"), [("Aerotek",)])
        left = list(csv.reader(io.StringIO(self.do("faults", "Note," + ORDERS.replace("120,", "about 120,", 1).replace("\nWO", "\n=1+1,WO")).get("csv"))))
        self.assertEqual((left[0][-1], len(left), left[1][0]), ("What is wrong", 3, "'=1+1"), "a sheet mustn't run what another program wrote")

    def test_prices_that_come_later_reach_the_orders(self):
        self.assertEqual(self.add(ORDERS)["unpriced"], 2)
        said = self.add("Part,Description,Unit Price,On Hand,Min\nP-10,Impeller hub,41.50,14.00,20\nB-1,Bolt,0.35,900,100\n")
        self.assertEqual((said["kind"], said["done"]), ("products", "Added 1 product. Updated 1 product."))
        self.assertEqual(self.rows("SELECT price FROM lines ORDER BY id"), [(4150,), (0,)])
        self.assertEqual(self.rows("SELECT stock, reorder FROM products WHERE sku='P-10'"), [(14, 20)])

    def test_only_what_was_shown_is_added_and_it_can_be_taken_back(self):
        seen = self.do("look", ORDERS)
        business.run(self.path, "add_customer", {"name": "Aerotek"})
        again = self.do("add", ORDERS, seen=seen["done"])
        self.assertTrue(again["again"])
        self.assertEqual(self.rows("SELECT count(*) FROM orders"), [(0,)])
        said = self.add(ORDERS)
        business.run(self.path, "take_back", {"change": said["change"]})
        for table in ("orders", "lines", "jobs", "steps", "machines", "products"):
            self.assertEqual(self.rows(f"SELECT count(*) FROM {table}"), [(0,)], table)
        self.assertEqual(self.rows("SELECT name FROM customers"), [("Aerotek",)])

    def test_deliveries_go_through_the_rules_of_the_supply_plan(self):
        day = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731
        text = f"PO Number,Vendor,Item,Qty Ordered,Order Date,Promised Date,Received Date,Qty Received,Unit Cost\n17,Nimbus Metals,Bar 316,50,{day(-40)},{day(-20)},{day(-18)},50,12.4\n18,Nimbus Metals,Bar 316,80,{day(-3)},{day(9)},,,12.9\n19,Nimbus Metals,Bar 316,many,{day(-3)},{day(9)},,,12.9\n"
        said = self.add(text)
        self.assertEqual((said["kind"], said["window"], [w["row"] for w in said["wrong"]]), ("purchases", "supply", [4]))
        self.assertEqual(self.rows("SELECT status FROM purchases ORDER BY id"), [("received",), ("open",)])
        self.assertTrue(said["added"])
        self.assertEqual(self.rows("SELECT day, good FROM receipts"), [(day(-18), 50)])
        self.assertEqual({k for k in BOUGHT if not any(k in words.split() for words in supply.FILES["purchases"][0].values())}, set(), "every column that is handed on has a name that is known there")
        self.assertIn("were here already", self.do("look", text)["done"])

    def test_a_date_that_can_be_two_days_is_shown_and_can_be_turned(self):
        text = "Order,Customer,Product,Qty,Due\n1,Keller,Hub,5,3/4/2027\n2,Keller,Hub,5,5/6/2027\n"
        seen = self.do("look", text)
        self.assertEqual([c["open"] for c in seen["columns"] if c.get("open")], ["month"])
        self.add(text, dates="day")
        self.assertEqual(self.rows("SELECT due FROM orders ORDER BY id"), [("2027-04-03",), ("2027-06-05",)])

    def test_a_list_of_contracts_is_not_taken_for_customers(self):
        seen = self.do("look", "Customer,Phone,Site,Covers,End Date,Yearly Amt\nKeller,918 555 0101,Main St,Two units,1/2/27,1200\n")
        self.assertIsNone(seen["kind"])
        seen = self.do("look", "Customer,Phone,Contact\nKeller,918 555 0101,Ann\n")
        self.assertEqual((seen["kind"], seen["done"]), ("customers", "Added 1 customer."))

    # Excel

    def test_a_sheet_is_read_as_a_person_sees_it(self):
        first = sheet([["Orders as of today"], [], [("s", "<v>0</v>"), "Customer", "Item", "Qty", "Due", "Rush"], ["WO-9", "M\u00fcller &amp; S\u00f6hne", "Hub", 12.0, 46400, True], ["WO-10", ("s", "<v>1</v>"), "Hub", 0.30000000000000004, 46401.5, False]], dated=(4,))
        file = book(("Old", "hidden", sheet([["a", "b"], [1, 2]])), ("Open", "visible", first), ("Empty", "visible", sheet([])), shared=["<r><t>Order</t></r><r><t> No</t></r><rPh sb='0' eb='1'><t>x</t></rPh>", "<t>Keller</t>"])
        got = bring.do(self.desk, {"do": "open", "file": file})
        self.assertEqual((got["name"], got["others"]), ("Open", ["Old"]))
        self.assertEqual(list(csv.reader(io.StringIO(got["text"]))), [["Order No", "Customer", "Item", "Qty", "Due", "Rush"], ["WO-9", "M\u00fcller & S\u00f6hne", "Hub", "12", "2027-01-13", "Yes"], ["WO-10", "Keller", "Hub", "0.3", "2027-01-14 12:00", "No"]])
        self.assertEqual(self.do("look", got["text"])["kind"], "orders")

    def test_days_are_counted_as_excel_counts_them(self):
        for number, early, day in ((1, False, "1900-01-01"), (59, False, "1900-02-28"), (61, False, "1900-03-01"), (46400, False, "2027-01-13"), (44938, True, "2027-01-13")):
            self.assertEqual(sheets.when(number, early), day)
        self.assertIsNone(sheets.when(0.5, False))

    def test_a_file_that_would_harm_or_mislead_is_refused_in_plain_words(self):
        good = sheet([["a", "b"], [1, 2]])
        bomb = '<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>' + good.replace("<t>a</t>", "<t>&b;</t>")
        for words, file in (("safely", book(("S", "visible", bomb))), ("too large", book(("S", "visible", good), **{"xl/big.xml": "0" * 170_000_000})), ("No sheet", book(("S", "visible", sheet([])))), ("damaged", base64.b64encode(b"PK nothing").decode()),
                            ("old .xls", base64.b64encode(b"\xd0\xcf\x11\xe0" + b"0" * 600).decode()), ("damaged", "not base64!"), ("damaged", None), ("too large", book(("S", "visible", sheet([["a", "b"]] + [[1, 2]] * 50_001))))):
            with self.subTest(words), self.assertRaisesRegex(ValueError, words):
                sheets.opened(file)

    def test_a_small_file_cannot_become_a_huge_one(self):
        # A hundred thousand cells that all point to one text of 32,000 letters: a file of a few hundred KB that would hold 3 GB.
        row = "".join(f'<c r="{c}1" t="s"><v>0</v></c>' for c in "ABCDEFGHIJ")
        page = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + f"<row>{row}</row>" * 10_000 + "</sheetData></worksheet>"
        for shared in ("x" * 32_000, "x" * 40_000):
            with self.subTest(len(shared)), self.assertRaisesRegex(ValueError, "too large"):
                sheets.opened(book(("S", "visible", page), shared=[f"<t>{shared}</t>"]))

    def test_a_damaged_file_never_stops_the_desktop(self):
        import random
        raw, chance = base64.b64decode(book(("S", "visible", sheet([["Order", "Qty"], ["1", 2]])))), random.Random(7)
        for _ in range(300):
            broken = bytearray(raw)
            for _ in range(chance.randint(1, 6)):
                broken[chance.randrange(len(broken))] = chance.randrange(256)
            try:
                sheets.opened(base64.b64encode(bytes(broken)).decode())
            except ValueError:
                pass

    def test_values_that_do_not_fit_a_table_are_kept_beside_it(self):
        seen = engine("-", {"do": "look", "csv": "Customer,End Date,Yearly Amt\nRudy,1/2/2027,1200\nBlue,month to month,900\nMain,3/9/2027,call us\n" + "Ann,3/9/2027,300\n" * 6})
        self.assertEqual([c["name"] for c in seen["columns"]], ["Customer", "End Date", "End Date, as written", "Yearly Amt", "Yearly Amt, as written"])
        self.assertEqual([(n["column"], n["odd"][0]["value"]) for n in seen["notes"] if n.get("odd")], [("End Date", "month to month"), ("Yearly Amt", "call us")])


if __name__ == "__main__":
    unittest.main()
