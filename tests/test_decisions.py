"""Decisions that come back to be checked: what was expected stays as it was written, and the figures say the same as everywhere else."""

from contextlib import closing
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

from apps import business, decisions, figures, supply
from launcher.reports import Reports
from launcher.voice import understand

TODAY = date.today()


class Decisions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name).resolve() / "company.sqlite"

    def do(self, operation, **arguments):
        return business.run(self.file, operation, arguments)

    def sample(self):
        business.start(self.file, "Sample", sample=True)
        return closing(business.connect(self.file))

    def older(self, ident, days):
        """A decision of today, moved back, as if its time had passed."""
        with closing(sqlite3.connect(self.file)) as db, db:
            for column in ("day", "check_on"):
                db.execute(f"UPDATE decisions SET {column}=date({column}, ?) WHERE id=?", (f"-{days} days", ident))

    def test_each_figure_says_what_the_other_windows_say(self):
        with self.sample() as db:
            known = json.loads(subprocess.run([str(figures.ENGINE), "supply"], input=json.dumps(supply.everything(db)), capture_output=True, text=True).stdout)
            for s in known["suppliers"]:
                days = figures.span(db, "on_time", s["id"], date(2000, 1, 1), TODAY)
                self.assertEqual((sum(r[1] for r in days), sum(r[2] for r in days)), (s["kept"], s["of"]), s["id"])
            report = Reports(self.file, self.file.with_name("none"))
            money = {f["id"]: f["value"] for f in report.view({"report": "money", "days": 90})["figures"]}
            begin = TODAY - timedelta(days=89)
            for ident in ("invoiced", "received"):
                self.assertEqual(sum(r[1] for r in figures.span(db, ident, None, begin, TODAY + timedelta(days=1))), money[ident], ident)
            lost = report.view({"report": "factory", "days": 30})["figures"][0]["value"]
            self.assertAlmostEqual(sum(r[1] for r in figures.span(db, "lost", None, TODAY - timedelta(days=29), TODAY + timedelta(days=1))), lost, delta=30)  # A day cut at midnight rounds on its own.
            sold = db.execute("SELECT sum(l.quantity) FROM lines l JOIN orders o ON o.id=l.sale WHERE o.status!='cancelled' AND o.day<?", (TODAY.isoformat(),)).fetchone()[0]
            self.assertLessEqual(abs(sum(w[0] for w in figures.weeks(db, "sold", None, TODAY)) - sold), 60)  # Without the first days that make no whole week.
            for ident, f in figures.FIGURES.items():  # Each can be narrowed to one record, and all of them together make the whole.
                whole = figures.weeks(db, ident, None, TODAY)
                each = [figures.weeks(db, ident, r[0], TODAY) for r in db.execute(f"SELECT id FROM {f.of}s")]
                self.assertEqual([w[0] for w in whole], [sum(e[i][0] for e in each) for i in range(len(whole))], ident)

    def test_what_was_expected_comes_back_beside_what_came(self):
        with self.sample():
            pass
        told = business.propose_all(self.file, [("write_decision", {"title": "Two suppliers", "why": "One is late", "weeks": 4, "figure": "on_time", "about": "Calder", "low": "50", "high": 90, "sure": 90})])[0]
        lines = {k: v for k, v in told[2]}
        self.assertEqual((lines["Expected"], lines["How sure"], lines["Measured by"]), ("From 50.0% to 90.0%", "90 of 100", "Deliveries on time and complete, Calder Titanium"))
        ident = business.run(self.file, "write_decision", told[1], told[3])["id"]
        with self.assertRaisesRegex(business.Refused, "Until then you can only drop it"):
            self.do("check_decision", decision=ident, verdict="keep")
        self.older(ident, 28)
        one = next(d for d in self.do("decisions") if d["id"] == ident)
        self.assertEqual((one["state"], one["low"], one["high"], one["passed"]), ("due", .5, .9, 4))
        self.assertIn(ident, [n.get("decision") for n in self.do("summary")["needs"]])
        self.do("check_decision", decision=ident, verdict="change", learned="Ask sooner")
        one = next(d for d in self.do("decisions") if d["id"] == ident)
        self.assertEqual((one["state"], one["verdict"], one["learned"]), ("checked", "change", "Ask sooner"))
        with closing(business.connect(self.file)) as db:
            weeks = figures.weeks(db, "on_time", one["about"], TODAY, 4)
            self.assertAlmostEqual(one["came"], sum(w[0] for w in weeks) / sum(w[1] for w in weeks), places=3)
            self.assertEqual(one["held"], .5 <= one["came"] <= .9)
            self.assertGreaterEqual(one["others"], 2)
        with self.assertRaisesRegex(business.Refused, "was checked on"):
            self.do("check_decision", decision=ident, verdict="keep")
        self.assertNotIn(ident, [n.get("decision") for n in self.do("summary")["needs"]])

    def test_the_range_by_itself_uses_nothing_that_came_later(self):
        with self.sample() as db:
            then = TODAY - timedelta(days=70)
            before = figures.usual(db, "rejected", None, 4, then)
            with db:
                db.execute("UPDATE receipts SET bad=good WHERE day>=?", (then.isoformat(),))
            self.assertEqual(figures.usual(db, "rejected", None, 4, then), before)
            self.assertNotEqual(figures.usual(db, "rejected", None, 4)["now"], before["now"])

    def test_what_makes_no_sense_is_said(self):
        with self.sample():
            pass
        good = {"title": "T", "why": "W", "weeks": 4}
        for more, words in (({}, "what you expect"), ({"figure": "on_time"}, "at least how much"), ({"figure": "happy", "low": 1}, "no figure called"), ({"low": 3}, "what the numbers count"), ({"figure": "on_time", "low": 101}, "up to 100%"),
                            ({"figure": "on_time", "low": 60, "high": 50}, "above the highest"), ({"figure": "on_time", "low": 60, "sure": 100}, "Nobody is sure"), ({"figure": "on_time", "low": "much"}, "has to be a number"), ({"about": "Calder", "expects": "x"}, "which figure"),
                            ({"figure": "on_time", "about": "Nobody Ltd", "low": 5}, "no supplier"), ({"weeks": 105, "expects": "x"}, "1 to 104"), ({"weeks": 0, "expects": "x"}, "1 or more"), ({"why": " ", "expects": "x"}, "Why is missing")):
            with self.assertRaisesRegex(business.Refused, words, msg=more):
                self.do("write_decision", **{**good, **more})

    def test_words_and_numbers_of_your_own(self):
        with self.sample():
            pass
        words = self.do("write_decision", title="Move the lathe", why="Long ways", weeks=1, expects="Less walking")["id"]
        own = self.do("write_decision", title="Call back the same day", why="Angry calls", weeks=2, unit="complaints a week", high=3)["id"]
        dropped = self.do("write_decision", title="Work on Sundays", why="Late orders", weeks=9, figure="lost", high=10)["id"]
        self.do("check_decision", decision=dropped, verdict="drop")  # Before its time, so it says nothing about how sure they were.
        for ident in (words, own):
            self.older(ident, 14)
        self.do("check_decision", decision=words, verdict="keep")
        with self.assertRaisesRegex(business.Refused, "Say how much came: complaints a week"):
            self.do("check_decision", decision=own, verdict="keep")
        self.do("check_decision", decision=own, verdict="keep", came=4.5)
        seen = {d["id"]: d for d in self.do("decisions")}
        self.assertEqual((seen[own]["came"], seen[own]["held"], seen[words]["came"], seen[dropped]["came"]), (4.5, False, None, None))
        with closing(business.connect(self.file)) as db:
            sure = decisions.sureness(db)
        self.assertEqual((sure["of"], sure["says"]), (2, "unclear"))  # The example's own one, and this one.

    def test_a_model_elsewhere_reads_nothing_about_a_record_that_stays(self):
        with self.sample():
            pass
        self.do("write_decision", title="Leave Norrholm Metals", why="Price", weeks=4, expects="Cheaper")
        read = lambda: business.run_veiled(self.file, "decisions", {})  # noqa: E731
        whole = read()
        self.assertTrue(any(d["low"] for d in whole))
        self.do("keep_here", supplier="Norrholm Metals", stays=True)
        self.do("keep_here", supplier="Calder Titanium", stays=True)
        left = read()
        self.assertEqual(len(left), len(whole) - 2)
        self.assertNotRegex(json.dumps(left), "Norrholm|Calder")
        self.assertTrue(all(d[k] is None for d in left for k in ("before", "low", "high", "usual_low", "usual_high", "came")))  # They count those suppliers too.

    def test_a_text_that_names_it_in_any_way_stays_too(self):
        with self.sample() as db:
            with db:
                db.execute("UPDATE suppliers SET name='Ö-Metall AG', contact='Zoë Ård', phone='+49 30 5550 1234' WHERE name='Norrholm Metals'")
            who = dict(db.execute("SELECT * FROM suppliers WHERE name='Ö-Metall AG'").fetchone())
        ways = (who["name"].upper(), "zoë å" + "rd", who["email"].upper(), "030 5550-1234", f"supplier {who['id']}", "Ö‑Metall  AG")
        for n, said in enumerate(ways):
            spot = {"title": f"Case {n}", "why": "W", "weeks": 4, "expects": "E"}
            self.do("write_decision", **{**spot, ("why", "expects", "instead")[n % 3]: f"Because of {said}."})
        self.do("write_decision", title="Case unit", why="W", weeks=4, unit=f"calls to {who['contact']}", low=1)
        running = [m["id"] for m in self.do("machines") if not m["stopped"]]
        self.do("stop_machine", machine=running[0], reason=f"Waiting for {who['contact']}")
        self.do("stop_machine", machine=running[1], reason="Belt torn")
        read = lambda name: json.dumps(business.run_veiled(self.file, name, {}), ensure_ascii=False)  # noqa: E731
        self.assertIn("Case 0", read("decisions"))
        self.do("keep_here", supplier=who["name"], stays=True)
        for name, op in business.OPERATIONS.items():
            if not op[1] and name not in business.ASKS:
                self.assertNotRegex(read(name), "(?i)Case|zoë|metall|norrholm|5550.1234", name)
        self.assertIn("Belt torn", read("machines"))
        self.assertIn("The reason stays on this computer", read("machines") and read("stops"))

    def test_words_for_it(self):
        for said in ("show me our decisions", "What did we decide?", "which decisions are due", "open decisions"):
            got = understand(said, {"materials": [], "company": {}})
            self.assertEqual((got.get("app"), got.get("find")), ("reports", "decisions"), said)


if __name__ == "__main__":
    unittest.main()
