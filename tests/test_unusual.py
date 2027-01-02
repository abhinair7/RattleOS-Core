"""What Mello speaks of first: only what luck would hardly show, worked out exactly, and only for whoever may see it."""

from datetime import date, timedelta
from pathlib import Path
import re
import unittest

from launcher import people, unusual

TODAY = date(2026, 12, 31)
PAGE = Path(unusual.__file__).parent


def ago(n):
    return (TODAY - timedelta(days=n)).isoformat()


def reader(orders=(), stops=(), invoices=(), purchases=()):
    held = {"orders": [{"customer": who, "day": ago(n), "status": "shipped"} for who, n in orders], "stops": [{"machine": m, "began": ago(n) + "T08:00", "ended": None} for m, n in stops],
            "invoices": [{"id": i, "customer": who, "day": ago(day), "due": ago(due), "paid": paid, "total": 100, "status": "paid" if paid else "sent"} for i, (who, day, due, paid) in enumerate(invoices, 1)], "purchases": list(purchases)}
    return lambda name: held[name]


class Unusual(unittest.TestCase):
    def test_what_goes_as_always_is_not_spoken_of(self):
        self.assertIsNone(unusual.first(reader(orders=[("Ann", n) for n in range(5, 100, 10)], stops=[("Lathe", n) for n in range(3, 90, 7)]), today=TODAY))
        self.assertIsNone(unusual.first(reader(), today=TODAY))

    def test_a_customer_who_fell_silent(self):
        read = reader(orders=[("Ann", n) for n in range(100, 200, 10)] + [("Bo", n) for n in range(4, 90, 9)])
        said = unusual.first(read, today=TODAY)
        self.assertEqual((said["name"], said["head"], said["so"]), ("Ann", "Ann hasn’t ordered for 100 days.", "Usually it is every 10."))
        self.assertAlmostEqual(said["chance"], (90 / 190) ** 9 * 2)  # Nine gaps of 90 days together, and two customers were looked at.

    def test_a_machine_that_stops_more_than_before(self):
        read = reader(stops=[("Lathe", n) for n in (1, 2, 3, 4, 90)] + [("Mill", n) for n in (5, 40, 80)])
        said = unusual.first(read, today=TODAY)
        self.assertEqual((said["name"], said["head"]), ("Lathe", "Lathe stopped 4 times in the last 7 days."))
        self.assertAlmostEqual(unusual.tail(3, 2, .5), .5)

    def test_somebody_who_always_paid_on_time_is_late(self):
        paid = [("Ann", 400 - 20 * i, 390 - 20 * i, ago(391 - 20 * i)) for i in range(15)]
        said = unusual.first(reader(invoices=[*paid, ("Ann", 20, 6, None)]), today=TODAY)
        self.assertEqual((said["head"], said["so"]), ("Ann is 6 days late with invoice 16.", "They were on time 15 of the last 15 times."))
        self.assertAlmostEqual(said["chance"], 1 / 17)
        self.assertIsNone(unusual.first(reader(invoices=[*paid[:4], ("Ann", 20, 6, None)]), today=TODAY))  # Four times are no habit yet.

    def test_nobody_hears_of_what_they_may_not_see(self):
        read = reader(orders=[("Ann", n) for n in range(100, 200, 10)], stops=[("Lathe", n) for n in (1, 2, 3, 4, 90)])
        self.assertEqual(unusual.first(read, {"machine"}, TODAY)["name"], "Lathe")
        self.assertIsNone(unusual.first(read, {"order"}, TODAY))  # An order without its customer would still name the customer.


class Screen(unittest.TestCase):
    def test_nobody_has_to_choose_a_button(self):
        """At the front there is the light, one message and the field. Colleagues have the button that speaks, the one at the side that hides
        their apps, and the apps. A word answers what Mello asks, never a button."""
        page, start = (PAGE / "person/person.html").read_text(), (PAGE / "desk.html").read_text()
        self.assertEqual(sorted(re.findall(r'<button[^>]*?id="(\w+)"', page)), ["mic", "side"])
        self.assertEqual(page.count("<button"), 2)
        script = (PAGE / "person/person.js").read_text()
        self.assertEqual(script.count("createElement('button')"), 1)  # One way to make them: for the apps and their rows.
        self.assertNotRegex(script, r"""['"](?:Yes|No|Yes, do it|Do it anyway)['"]""")
        rule = next(line for line in start.splitlines() if line.startswith("#office:not([data-open]) :is(#index"))
        for part in (".around", "#under", "#door", ".ends:not(form .ends)"):
            self.assertIn(part, rule.split("{")[0])

    def test_rattle_os_is_for_whoever_looks_after_it(self):
        for text in ("Open Rattle OS", "Which model are you?", "What is Mellobell 1.0?"):
            self.assertTrue(people.BEHIND.search(text), text)
        for text in ("Which model of the pump do we sell?", "Which machine stops most often?"):
            self.assertFalse(people.BEHIND.search(text), text)
        self.assertNotIn("/api/desk", (PAGE / "person/person.js").read_text())


if __name__ == "__main__":
    unittest.main()
