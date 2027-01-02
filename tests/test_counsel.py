"""Mello speaks against what the records speak against, concedes what they concede, and stays out of the way otherwise."""

from types import SimpleNamespace
import unittest

from launcher import counsel


def bill(ident, who, total, status="due", due="2026-01-31", paid=None):
    return {"id": ident, "customer": who, "total": total, "status": status, "due": due, "paid": paid, "day": "2026-01-01"}


def order(ident, who, day, quantity, status="open"):
    return {"id": ident, "customer": who, "day": day, "status": status, "total": quantity * 100, "lines": [{"product": "Panel", "quantity": quantity}]}


RECORDS = {
    "customers": [{"name": "Big Works"}, {"name": "Small Labs"}, {"name": "Slow Payer"}],
    "products": [{"name": "Panel", "stock": 10, "counted": True}],
    "orders": [order(1, "Big Works", "2026-01-02", 8), order(2, "Small Labs", "2026-01-03", 5), order(3, "Slow Payer", "2026-01-04", 1)],
    "invoices": [bill(1, "Slow Payer", 500, "overdue", "2026-01-10"), bill(2, "Slow Payer", 700, "overdue", "2026-02-10"),
                 bill(3, "Slow Payer", 100, "paid", "2026-01-10", "2026-01-30"), bill(4, "Small Labs", 900, "paid", "2026-01-10", "2026-01-09")],
}
read = RECORDS.__getitem__
money = lambda v: f"${v}"  # noqa: E731


def view(desk, text):
    return counsel.view(desk, text, text.casefold().rstrip("?."), read, money)


class Counsel(unittest.TestCase):
    def why(self, name, **given):
        found = counsel.against(name, given, read, money)
        return found and f"{found[0]} {found[1]}"

    def test_what_the_records_speak_against(self):
        self.assertIn("$1200", self.why("ship_order", order=3))
        self.assertIn("order 1 needs", self.why("ship_order", order=2))  # The older order gets the stock.
        self.assertIsNone(self.why("ship_order", order=1))
        self.assertIn("largest customer", self.why("cancel_order", order=1))
        self.assertIsNone(self.why("cancel_order", order=2))
        self.assertIn("invoice 1 for $500 is older", self.why("mark_paid", invoice=2))
        self.assertIsNone(self.why("mark_paid", invoice=1))
        self.assertIn("hasn’t shipped", self.why("create_invoice", order=1))
        self.assertIn("deposit", self.why("create_order", customer="Slow Payer"))
        self.assertIsNone(self.why("create_order", customer="Small Labs"))

    def test_it_argues_with_their_own_history_and_concedes_what_is_true(self):
        desk = SimpleNamespace()
        self.assertIsNone(view(desk, "They always pay"))  # Nothing was argued about, so there is nothing to answer.
        self.assertTrue(view(desk, "Should I ship order 3?")[0].startswith("Not yet."))
        self.assertIn("1 of the 1 invoices they paid came late, by 20 days", view(desk, "But they always pay")[0])
        self.assertTrue(view(desk, "Should we give Small Labs a 5% discount?")[0].startswith("Your call."))
        self.assertIn("came on time", view(desk, "They're good for it")[0])
        self.assertTrue(view(desk, "Let's give Slow Payer a discount")[0].startswith("I wouldn’t."))

    def test_a_command_or_a_plain_question_is_not_argued_with(self):
        desk = SimpleNamespace()
        for text in ("Ship order 3", "Who owes us money?", "Write a discount letter to Slow Payer", "Can you show me order 3?", "Can we ship order 3?"):
            self.assertIsNone(view(desk, text), text)

    def test_help_with_a_problem_gets_what_is_seen_and_what_is_missing(self):
        for text in ("Help me with late payments", "Can you help us with collections?", "We have a problem with cash", "How do we fix late payments?"):
            say, _, more = view(SimpleNamespace(), text)
            self.assertEqual(say, "$1200 is overdue, $1200 of it from Slow Payer.", text)
            self.assertIn("two things that the records can’t tell me", more)
        say, _, _ = view(SimpleNamespace(), "Our customers keep paying late, can you help")
        self.assertEqual(say, "$1200 is overdue, $1200 of it from Slow Payer.")
        say, _, more = view(SimpleNamespace(), "I'm struggling with the printer")
        self.assertEqual(say, "I can help. First tell me three things.")
        self.assertIn("drop it here", more)
        for text in ("Help", "What is overdue?", "Help me write to Slow Payer"):
            self.assertIsNone(view(SimpleNamespace(), text), text)

if __name__ == "__main__":
    unittest.main()
