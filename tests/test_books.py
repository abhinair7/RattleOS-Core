"""An accountant's work: both sides of an entry agree, no cost gets lost, and what is missing is asked for."""
import unittest

from launcher import books


class Books(unittest.TestCase):
    def test_no_cost_gets_lost(self):
        for way in ("straight", "double", "digits"):
            for cost, rest, years in ((50_000, 5_000, 9), (1_200, 0, 3), (80_000, 20_000, 5)):
                off = books.wear(cost, rest, years, way)
                self.assertEqual(len(off), years)
                self.assertGreaterEqual(cost - sum(off), rest - 1e-6, (way, cost))
                if way != "double":  # Double declining may leave a little more than the rest.
                    self.assertAlmostEqual(sum(off), cost - rest, places=6)
        bought = [(100, 10.0), (50, 12.0), (30, 15.0)]
        cost = {way: books.layers(bought, 120, way) for way in ("fifo", "lifo", "average")}
        for sold, left in cost.values():
            self.assertAlmostEqual(sold + left, sum(n * p for n, p in bought))
        self.assertEqual((cost["fifo"][0], cost["lifo"][0]), (1240, 1450))
        self.assertTrue(cost["fifo"][0] < cost["average"][0] < cost["lifo"][0])  # Prices rose.

    def test_every_entry_has_the_same_amount_on_both_sides(self):
        for text, debit, credit in (("How do I book a 1,200 prepaid insurance?", "Prepaid expense", "Cash"), ("How do I record a customer paid invoice of $500?", "Cash", "Accounts receivable"),
                                    ("Journal entry for accrued wages of 3,000", "Wages expense", "Wages payable"), ("How do I book the purchase of a machine for 20,000?", "Equipment", "Cash, or notes payable")):
            rows = dict(books.answer(text)["rows"])
            self.assertTrue(rows["Debit"].startswith(debit) and rows["Credit"].startswith(credit), (text, rows))
            self.assertEqual(rows["Debit"].rsplit(", ", 1)[1], rows["Credit"].rsplit(", ", 1)[1])

    def test_money_over_time(self):
        self.assertAlmostEqual(books.yearly([-1000, 1100]), .1)
        self.assertAlmostEqual(books.bond(1000, .05, .05, 10)[0], 1000)  # A bond that pays what the market pays is worth its face.
        price, lasts, moves = books.bond(1000, .06, .04, 7)
        up, down = books.bond(1000, .06, .0401, 7)[0], books.bond(1000, .06, .0399, 7)[0]
        self.assertAlmostEqual((down - up) / (2 * .0001 * price), moves, places=3)
        self.assertLess(lasts, 7)

    def test_what_is_said_in_a_list_is_read_and_records_are_left_alone(self):
        self.assertIn("1,240", str(books.answer("FIFO cost of goods sold: bought 100 at 10, 50 at 12, sold 120")))
        self.assertIn("I still need", books.answer("Straight-line depreciation of a machine over 9 years?")["say"])
        for text in ("Which invoices are late?", "Mark invoice 30 as paid", "What did we buy last month?", "Create an invoice for order 40"):
            self.assertIsNone(books.answer(text), text)


if __name__ == "__main__":
    unittest.main()
