"""How things are made: steps, runs, faults, measurements and hours, the plan made from them, and what they say about time and quality."""

from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from apps import business, making
from launcher.making import Making
from launcher.supply import Supply


class Base(unittest.TestCase):
    sample = False

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "company.sqlite"
        business.start(self.path, "Orion", "EUR", "19", self.sample)
        self.desk = Making(self.path, Supply(self.path))

    def do(self, operation, **arguments):
        return business.run(self.path, operation, arguments)

    def refused(self, words, operation, **arguments):
        with self.assertRaisesRegex(business.Refused, words):
            self.do(operation, **arguments)

    def sql(self, text, *values):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(text, values).fetchall()

    def shop(self):
        """Two machines, one product with three steps, and a work order for ten."""
        self.do("add_machine", name="Saw", kind="Saw")
        self.do("add_machine", name="Press", kind="Press")
        self.do("add_product", name="Frame", price=100)
        self.do("add_material", name="Bar", stock=100, cost=2)
        self.do("add_material", name="Paint", stock=100, cost=1)
        for name, machine, each, setup in (("Cut", "Saw", 6, 30), ("Bend", "Press", 3, 0), ("Paint", "Press", 12, 15)):
            self.do("set_step", product="Frame", name=name, machine=machine, each=each, setup=setup)
        self.do("set_recipe", product="Frame", material="Bar", quantity=2)
        self.do("set_recipe", product="Frame", material="Paint", quantity=1, step="Paint")
        self.do("set_hours", name="Day", days="Mon to Sun", began="00:00", ended="23:59")
        return self.do("create_work_order", product="Frame", quantity=10, machine="Saw", due=(date.today() + timedelta(days=9)).isoformat())["id"]


class Floor(Base):
    def test_pieces_go_from_step_to_step_and_only_the_last_one_fills_the_shelf(self):
        job = self.shop()
        self.refused("ready for “Bend”", "start_step", work_order=job, step="Bend")
        self.do("start_step", work_order=job)
        self.refused("Finish that first", "start_step", work_order=job, step="Cut")
        self.refused("Only 10 were ready", "finish_step", machine="Saw", good=11)
        self.refused("how many pieces", "finish_step", machine="Saw", good=0)
        said = self.do("finish_step", machine="Saw", good=7, rework=1, scrap=2, fault="Too short")
        self.assertIn("7 good, 1 reworked, 2 scrapped", said["done"])
        self.assertEqual({m["name"]: m["stock"] for m in self.do("materials")}, {"Bar": 96, "Paint": 100})  # What was thrown away had no paint on it yet.
        self.assertEqual(self.do("products")[0]["stock"], 0)
        self.assertEqual([(f["kind"], f["outcome"], f["pieces"]) for f in self.do("faults")], [("Too short", "scrap", 2), ("Too short", "rework", 1)])
        self.do("start_step", work_order=job, step="2")
        self.do("finish_step", machine="Press", good=8)
        self.do("start_step", work_order=job, step="Paint")
        self.assertIn("2 to go", self.do("finish_step", machine="Press", good=8)["done"])
        self.assertEqual((self.do("products")[0]["stock"], {m["name"]: m["stock"] for m in self.do("materials")}), (8, {"Bar": 80, "Paint": 92}))
        self.do("start_step", work_order=job)  # The two that were scrapped are cut anew.
        self.do("finish_step", machine="Saw", good=2)
        for _ in range(2):
            self.do("start_step", work_order=job)
            last = self.do("finish_step", machine="Press", good=2)
        self.assertIn("It is finished", last["done"])
        self.assertEqual(self.sql("SELECT good, scrap, finished IS NOT NULL FROM jobs"), [(10, 2, 1)])
        self.assertEqual(self.sql("SELECT sum(good), sum(scrap) FROM made"), [(10, 2)])
        self.refused("already finished", "start_step", work_order=job)

    def test_a_step_runs_only_where_it_can(self):
        job = self.shop()
        self.do("add_machine", name="Saw 2", kind="Saw")
        self.refused("runs on Saw, not on Press", "start_step", work_order=job, machine="Press")
        self.do("stop_machine", machine="Saw", reason="Belt torn")
        self.refused("Belt torn", "start_step", work_order=job)
        self.do("start_step", work_order=job, machine="Saw 2")  # One of the same kind takes over.
        self.assertEqual(self.do("work_orders")[0]["machine"], "Saw 2")
        self.refused("is running now", "remove_step", product="Frame", step="Cut")
        self.do("remove_step", product="Frame", step="Bend")
        self.assertEqual([(s["place"], s["name"]) for s in self.do("steps")], [(1, "Cut"), (2, "Paint")])

    def test_steps_keep_their_order_whatever_is_put_where(self):
        self.shop()
        self.do("set_step", product="Frame", name="Wash", machine="Press", each=1, place=1)
        self.do("set_step", product="Frame", name="Cut", machine="Saw", each=5, place=99)
        self.assertEqual([(s["place"], s["name"], s["each"]) for s in self.do("steps")], [(1, "Wash", 1), (2, "Bend", 3), (3, "Paint", 12), (4, "Cut", 5)])
        for wrong in ({"each": 0}, {"each": "x"}, {"each": 5, "setup": -1}, {"each": 5, "place": 0}, {"each": 5, "alike": "yes"}):
            with self.assertRaises(business.Refused):
                self.do("set_step", product="Frame", name="Cut", machine="Saw", **wrong)

    def test_hours_go_past_midnight_join_and_leave_out_days_off(self):
        self.do("set_hours", name="Late", days="Fri", began="14:00", ended="22:00")
        self.do("set_hours", name="Night", days=["Fri", "Sat"], began="22:00", ended="06:00")
        monday = date(2030, 7, 1)
        with closing(business.connect(self.path)) as db:
            hours = lambda: [(a.strftime("%a %H:%M"), b.strftime("%a %H:%M")) for a, b in making.open_hours(db, datetime(2030, 7, 1), datetime(2030, 7, 8))]  # noqa: E731
            self.assertEqual((monday.isoweekday(), hours()), (1, [("Fri 14:00", "Sat 06:00"), ("Sat 22:00", "Sun 06:00")]))
            found = db.execute("SELECT * FROM shifts").fetchall()
            self.assertEqual([making.shift_at(found, t) for t in ("2030-07-06T03:00", "2030-07-05T14:00", "2030-07-05T13:59", "2030-07-07T06:00")], ["Night", "Late", None, None])
        self.do("set_closed", name="Fair", first="2030-07-05")
        with closing(business.connect(self.path)) as db:
            self.assertEqual(hours(), [("Sat 22:00", "Sun 06:00")])
        self.do("remove_closed", name="Fair")
        for wrong in ("Mon to Xyz", "", "every day"):
            with self.assertRaises(business.Refused):
                self.do("set_hours", name="Late", days=wrong, began="06:00", ended="14:00")
        self.refused("on or after the first", "set_closed", name="Fair", first="2030-07-05", last="2030-07-04")
        self.refused("such as 06:00", "set_hours", name="Late", days="Mon", began="25:00", ended="14:00")

    def test_measurements_stay_as_they_were_taken(self):
        self.shop()
        self.do("add_measure", product="Frame", step="Cut", name="Length", unit="mm", low=99.5, high=100.5)
        self.assertIn("outside", self.do("note_measure", measure="Length", found=[100.1, 101])["done"].lower())
        self.assertEqual(self.do("measures")[0]["last"]["found"], [100.1, 101])
        for wrong in ([], ["x"], [float("nan")], [1] * 500):
            with self.assertRaises(business.Refused):
                self.do("note_measure", measure="Length", found=wrong)
        self.refused("least", "add_measure", product="Frame", step="Cut", name="Width", low=2, high=1)


class Plan(Base):
    def at(self, moment):
        """The desk's clock stands still, so that the plan can be worked out by hand."""
        class Still(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment
        return patch("launcher.making.datetime", Still)

    def test_a_plan_that_can_be_worked_out_by_hand(self):
        job = self.shop()
        self.do("set_hours", name="Day", days="Mon to Sun", began="08:00", ended="16:00")
        now = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).replace(hour=8)
        with self.at(now):
            said = self.desk.plan()
        # Setting up 30 and ten times 6 minutes, then ten times 3, then setting up 15 and ten times 12: done after 255 minutes.
        self.assertEqual([(s["name"], s["on"], s["begin"][11:], s["end"][11:]) for s in sorted(said["steps"], key=lambda s: s["begin"])], [("Cut", "Saw", "08:00", "09:30"), ("Bend", "Press", "09:30", "10:00"), ("Paint", "Press", "10:00", "12:15")])
        self.assertEqual([(j["id"], j["end"], j["late"]) for j in said["jobs"]], [(job, (now + timedelta(minutes=255)).isoformat(timespec="minutes"), False)])
        self.do("set_closed", name="Fair", first=now.date().isoformat())
        with self.at(now):
            self.assertEqual(self.desk.plan()["jobs"][0]["end"], (now + timedelta(days=1, minutes=255)).isoformat(timespec="minutes"))

    def test_a_step_waits_for_its_own_material_and_no_other(self):
        self.shop()
        self.do("add_supplier", name="Hues")
        self.do("set_offer", supplier="Hues", material="Paint", price=1, days=3)
        self.do("count_material", material="Paint", stock=0)
        with self.at(now := datetime.combine(date.today(), datetime.min.time()).replace(hour=1)):
            steps = {s["name"]: datetime.fromisoformat(s["begin"]) for s in self.desk.plan()["steps"]}
        self.assertEqual(steps["Cut"], now)  # The bars are there, so cutting doesn't wait.
        self.assertEqual((steps["Paint"] + timedelta(minutes=16)).date(), now.date() + timedelta(days=4))  # The machine is set up before the paint comes.

    def test_a_promise_takes_from_the_shelf_first(self):
        self.shop()
        until = (date.today() + timedelta(days=30)).isoformat()
        self.do("set_stock", product="Frame", stock=5)
        said = self.desk.plan({"product": "Frame", "quantity": 4, "day": until})
        self.assertEqual((said["asked"]["free"], said["asked"]["make"], said["ask"]), (4, 0, []))
        said = self.desk.plan({"product": "Frame", "quantity": 9, "day": until})
        self.assertEqual((said["asked"]["free"], said["asked"]["make"]), (5, 4))
        self.assertTrue(said["ask"] and not said["ask"][0]["late"])
        self.assertEqual({s["what"] for way in said["ask"] for s in way["sets"]} & {"work"}, {"work"})
        # What sets the date is named: the paint that has to be ordered, and the day on which nobody works.
        self.do("count_material", material="Paint", stock=0)
        off = (date.today() + timedelta(days=1)).isoformat()
        self.do("set_closed", name="Fair", first=off)
        said = self.desk.plan({"product": "Frame", "quantity": 9, "day": until})
        for way in said["ask"]:
            wait = next(s for s in way["sets"] if s["what"] == "material")
            self.assertEqual((wait["material"], wait["time"] > 0), (["Paint"], True))
        self.assertEqual([(d["name"], d["first"]) for d in said["asked"]["off"]], [("Fair", off)])
        for wrong in ({"quantity": 0}, {"day": "soon"}, {"product": "Moon"}):
            with self.assertRaises(ValueError):
                self.desk.plan({"product": "Frame", "quantity": 1, "day": until, **wrong})

    def test_without_records_it_says_what_is_missing(self):
        self.assertEqual((self.desk.plan()["jobs"], self.desk.time()["machines"], self.desk.quality()["measures"]), ([], [], []))
        with self.assertRaisesRegex(ValueError, "example company"):
            self.desk.example()


class Sample(Base):
    sample = True

    def test_no_machine_did_two_things_at_once(self):
        self.assertEqual(self.sql("SELECT count(*) FROM runs a JOIN runs b ON a.machine=b.machine AND a.id<b.id AND a.began<coalesce(b.ended, '9') AND b.began<coalesce(a.ended, '9')"), [(0,)])
        self.assertEqual(self.sql("SELECT sum(good), sum(scrap) FROM jobs WHERE id<8"), self.sql("SELECT sum(good), sum(scrap) FROM made WHERE job IS NOT NULL"))
        self.assertEqual(self.sql("SELECT sum(scrap) FROM runs"), self.sql("SELECT sum(scrap) FROM made"))
        with closing(business.connect(self.path)) as db:
            for job in db.execute("SELECT * FROM jobs WHERE finished IS NULL").fetchall():
                steps = making.to_do(db, job)
                self.assertTrue(all(0 <= s["ready"] <= s["left"] for s in steps), (job["id"], steps))
                self.assertEqual(steps[-1]["left"], job["quantity"] - job["good"])

    def test_the_plan_keeps_to_order_hours_and_machines(self):
        said, hours = self.desk.plan(), []
        with closing(business.connect(self.path)) as db:
            hours = making.open_hours(db, datetime.fromisoformat(said["now"]), datetime.fromisoformat(said["now"]) + timedelta(days=120))
        spans = sorted((s["on"], s["begin"], s["end"]) for s in said["steps"])
        self.assertGreater(len(spans), 10)
        self.assertTrue(all(a[0] != b[0] or a[2] <= b[1] for a, b in zip(spans, spans[1:])))  # One thing at a time on each machine.
        for job in said["jobs"]:
            mine = [s for s in said["steps"] if s["job"] == job["id"]]
            self.assertEqual(max(s["end"] for s in mine), job["end"])
            self.assertEqual(job["late"], job["end"][:10] > job["due"])
        for s in said["steps"]:  # Work begins and ends while the company works.
            self.assertTrue(any(a <= datetime.fromisoformat(s[k]) <= b for a, b in hours for k in ("begin",)) and any(a <= datetime.fromisoformat(s["end"]) <= b for a, b in hours), s)
        self.assertGreaterEqual(said["check"]["inside"] / said["check"]["of"], 0.8)  # The ranges held as often as they say, on runs they hadn't seen.

    def test_time_and_money_are_those_of_the_records(self):
        said = self.desk.time({"days": 28})
        for m in said["machines"]:
            if m["oee"] is not None:
                self.assertAlmostEqual(m["oee"], m["availability"] * min(1, m["performance"]) * m["quality"], places=6)  # Quicker than written down doesn't make up for faults.
                self.assertTrue(0 < m["availability"] <= 1 and 0 < m["quality"] <= 1, m)
        with self.assertRaises(ValueError):
            self.desk.time({"days": 3})
        cost = {p["name"]: p for p in said["products"]}["Star tracker"]
        self.assertEqual(cost["material"], self.sql("SELECT sum(r.quantity*m.cost) FROM recipes r JOIN materials m ON m.id=r.material WHERE r.product=1")[0][0])

    def test_quality_finds_what_was_put_there_and_nothing_else(self):
        said = self.desk.quality()
        moved = {g["name"]: bool(g.get("signal")) for g in said["measures"]}
        self.assertEqual(moved, {"Ring diameter": True, "Bearing seat": False, "Winding resistance": False})
        self.assertEqual([c["which"] for c in said["causes"] if c["sure"]], ["Mill 2"])
        start = (datetime.now() - timedelta(days=91)).isoformat(timespec="minutes")
        self.assertEqual((said["right"], said["all"]), self.sql("SELECT sum(good), sum(good+rework+scrap) FROM runs WHERE ended IS NOT NULL AND began>=?", start)[0])
        self.assertEqual(sum(k["pieces"] for k in said["kinds"]), self.sql("SELECT sum(pieces) FROM faults WHERE day>=?", start[:10])[0][0])
        self.do("renew_measure", measure="Ring diameter")  # After the machine was put right, its past no longer counts.
        self.assertFalse({g["name"]: g for g in self.desk.quality()["measures"]}["Ring diameter"].get("signal"))

    def test_an_older_example_company_gets_the_same_records_once(self):
        for table in ("readings", "measures", "faults", "runs", "closed", "shifts"):
            self.sql(f"DELETE FROM {table}")
        self.sql("UPDATE recipes SET step=NULL")
        self.sql("DELETE FROM steps")
        self.sql("DELETE FROM made WHERE job IS NOT NULL")
        stops = self.sql("SELECT count(*) FROM stops")
        self.desk.example()
        self.assertGreater(self.sql("SELECT count(*) FROM runs")[0][0], 500)
        self.assertGreater(self.sql("SELECT count(*) FROM stops"), stops)  # The stops that were there stay.
        with self.assertRaisesRegex(ValueError, "no steps"):
            self.desk.example()

    def test_a_reason_that_names_somebody_stays_here(self):
        self.do("keep_here", customer="Meridian Satellites", stays=True)
        self.do("note_fault", product="Star tracker", kind="Meridian Satellites sent it back", pieces=1)
        self.assertNotIn("Meridian", str(business.run_veiled(self.path, "faults", {})))
        self.assertIn("Meridian", str(self.do("faults")))
        # The same holds for everything else in here that a person gives a name to.
        self.do("set_hours", name="Meridian Satellites night", days="Mon to Fri", began="22:00", ended="06:00")
        self.do("set_closed", name="Visit of Meridian Satellites", first=date.today().isoformat())
        self.do("set_step", product="Star tracker", name="Check for Meridian Satellites", machine="Mill 1", each=5)
        self.do("add_measure", product="Star tracker", step="Check for Meridian Satellites", name="Meridian Satellites gap", unit="mm")
        for name in ("shifts", "closed", "steps", "runs", "measures", "faults"):
            self.assertNotIn("Meridian", str(business.run_veiled(self.path, name, {})), name)
            if name != "runs":
                self.assertIn("Meridian", str(self.do(name)), name)


if __name__ == "__main__":
    unittest.main()
