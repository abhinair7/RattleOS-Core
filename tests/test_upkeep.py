"""Maintenance: what the stops say about machines, and what a person says about them."""

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from apps import business
from launcher.making import Making
from launcher.upkeep import Upkeep


class UpkeepTest(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.file = Path(base.name).resolve() / "company.sqlite"
        business.start(self.file, "Orion", sample=True)
        self.upkeep = Upkeep(self.file, Making(self.file, None).engine)

    def stops(self, *some):
        """Put these stops in place of all others: reason, days ago, hours."""
        now = datetime.now().replace(microsecond=0)
        with closing(business.connect(self.file)) as db, db:
            db.execute("DELETE FROM stops")
            db.execute("DELETE FROM shifts")
            for reason, ago, hours in some:
                began = now - timedelta(days=ago)
                db.execute("INSERT INTO stops(machine, reason, began, ended) VALUES(1,?,?,?)", (reason, began.isoformat(), (began + timedelta(hours=hours)).isoformat()))

    def kind(self, view, reason):
        return next(k for k in view["kinds"] if k["reason"] == reason)

    def test_wear_is_told_from_chance_and_setup_is_no_breakdown(self):
        self.stops(("Setup", 201, 1), *(("Belt torn", 10 * n + n % 3, 2) for n in range(1, 20)), ("Sensor fault", 5, 1))
        view = self.upkeep.view()
        self.assertEqual([self.kind(view, r)["state"] for r in ("Belt torn", "Sensor fault", "Setup")], ["wear", "few", None])
        mill = view["machines"][0]
        self.assertEqual((mill["times"], round(mill["repair"], 1)), (20, 1.9))  # Nineteen of two hours, and one of one.
        self.assertTrue(mill["low"] < mill["between"] < mill["high"] and .98 < mill["ready"] < 1)
        self.assertTrue(200 < mill["between"] < 260)  # 201 days with 20 breakdowns.
        belt = self.kind(self.upkeep.do({"reason": "Belt torn", "planned": 100, "broken": 5000}), "Belt torn")
        self.assertTrue(0 < belt["change"]["from"] <= belt["change"]["to"] < 24 * 13)
        self.assertIsNone(self.kind(self.upkeep.do({"reason": "Belt torn", "planned": 100, "broken": 100}), "Belt torn")["change"])

    def test_a_person_says_what_a_breakdown_is(self):
        view = self.upkeep.view()
        self.assertFalse(self.kind(view, "Tool change")["fault"])
        self.assertTrue(self.kind(self.upkeep.do({"reason": "Tool change", "fault": True}), "Tool change")["fault"])
        self.assertTrue(self.kind(self.upkeep.view(), "Tool change")["fault"])
        for wrong in ({"reason": "Nobody said this", "fault": True}, {"reason": "Tool change", "planned": -1, "broken": 1}, {"reason": "Tool change"}, {"needed": 1, "days": 0, "wait": 3, "price": 1, "down": 1}):
            with self.assertRaises(ValueError):
                self.upkeep.do(wrong)
        self.upkeep.beside.write_text("broken")
        self.assertFalse(self.kind(self.upkeep.view(), "Tool change")["fault"])

    def test_spares_and_an_empty_company(self):
        dear = self.upkeep.do({"needed": 6, "days": 365, "wait": 30, "price": 100, "down": 2000})
        self.assertGreaterEqual(dear["keep"], 1)
        self.assertEqual(self.upkeep.do({"needed": 1, "days": 3650, "wait": 2, "price": 50_000, "down": 10})["keep"], 0)
        self.stops()
        self.assertEqual(self.upkeep.view()["kinds"], [])


if __name__ == "__main__":
    unittest.main()
