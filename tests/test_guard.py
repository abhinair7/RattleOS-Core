"""The kernel's journal that can be asked again, the care of the data, and the drill."""

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from apps import business, store
from infra import cell
from infra.stdio_gate import LIMIT
from launcher import care, desk, gateway
from launcher.connections import APPS, Session
from launcher.policy import Policy


class GuardTest(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        home, before = Path(held.name).resolve(), gateway.PROFILES
        gateway.PROFILES = home / "profiles"
        self.addCleanup(setattr, gateway, "PROFILES", before)
        self.desk = desk.Desk(home / "os", Policy(True), list, lambda *_: None)
        self.desk.start({"name": "Test", "sample": True})

    def call(self, tool, args=None):
        with Session(self.desk.gate(self.desk.profile / "routes.json")) as s:
            s.tools()
            try:
                s.ask("tools/call", {"name": tool, "arguments": args or {}})
            except Exception as error:
                return str(error)

    def test_each_decision_can_be_asked_again(self):
        self.desk.allow(["customers"])
        self.call("customers")
        self.assertIn("denied", self.call("add_customer", {"name": "X"}))
        seen = self.desk.kernel.view({"window": "customers"})
        self.assertEqual([r["outcome"] for r in seen["recent"]], ["blocked", "done"])
        self.assertEqual(seen["counts"], {"allowed": 1, "refused": 1})
        for line, answer in zip(seen["recent"], (0, 1)):
            again = self.desk.kernel.again({"id": line["id"]})
            self.assertTrue(again["same"])
            self.assertEqual((again["said"], all(p["held"] for p in again["parts"])), (answer, answer == 1))
        self.assertEqual(self.desk.kernel.view({"window": "stock"})["recent"], [])

    def test_the_parts_say_what_the_kernel_says(self):
        for change in ({}, {"app": False}, {"tool": False}, {"valid": False}, {"approved": False}, {"size": 0}, {"size": LIMIT}, {"size": LIMIT + 1}, {"private": True, "remote": True, "consent": True}, {"remote": True}, {"remote": True, "consent": True}):
            said = self.desk.kernel.ask(change)
            self.assertEqual(said["said"] == 1, all(p["held"] for p in said["parts"]), change)
        with self.assertRaises(ValueError):
            self.desk.kernel.ask({"size": -1})

    def test_damage_is_found_and_the_repair_says_what_it_loses(self):
        file = self.desk.file
        store.backup(file)
        meant = self.desk.do({"name": "add_customer", "arguments": {"name": "After the copy"}})
        self.desk.confirm({"id": meant["id"], "yes": True})
        look = lambda: next(s for s in self.desk.care.do({"do": "check"})["stores"] if s["id"] == "company")
        self.assertIsNone(look()["trouble"])
        with closing(sqlite3.connect(file)) as db, db:
            db.execute("DROP TRIGGER changes_stay")
            db.execute("UPDATE changes SET result='Nothing' WHERE id=1")
        self.assertIn("altered", look()["trouble"])
        plan = self.desk.care.do({"do": "plan", "id": "company"})
        self.assertEqual(len(plan["lost"]), 1)
        with self.assertRaises(ValueError):
            self.desk.care.do({"do": "repair", "id": "company", "copy": "another"})
        self.desk.care.do({"do": "repair", "id": "company", "copy": plan["copy"]})
        self.assertIsNone(look()["trouble"])

    def test_a_copy_that_no_longer_opens_is_found_and_passed_over(self):
        good, bad = store.backup(self.desk.file), None
        time.sleep(1.1)
        bad = store.backup(self.desk.file)
        bad.write_bytes(bad.read_bytes()[:5000])
        seen = next(s for s in self.desk.care.do({"do": "check"})["stores"] if s["id"] == "company")
        self.assertEqual(seen["broken"], [bad.name])
        self.assertEqual(self.desk.care.plan(self.desk.file)["copy"], good.name)

    def test_quiet_for_longer_than_usual(self):
        now = datetime(2026, 12, 22)
        daily = lambda skip: [now - timedelta(days=d + skip) for d in range(20)]
        self.assertFalse(care.rhythm(daily(2), now)["late"])
        self.assertTrue(care.rhythm(daily(5), now)["late"])
        self.assertFalse(care.rhythm(daily(90)[:4], now)["late"])  # Too few to say.
        self.assertIsNone(care.rhythm([], now))

    @unittest.skipUnless(cell.kind(), "This computer has nothing that holds a program")
    def test_the_drill_holds_and_leaves_nothing(self):
        said = self.desk.shield.drill()
        self.assertEqual([t["what"] for t in said["drill"]["tries"] if not t["held"]], [])
        self.assertFalse((Path.home() / ".rattleos-drill").exists())
        self.assertEqual({c["id"] for c in said["cells"]}, {"business", "documents"})

    @unittest.skipUnless(cell.kind(), "This computer has nothing that holds a program")
    def test_each_stage_of_a_real_break_in_rests_on_an_attempt(self):
        shield = self.desk.shield
        self.assertEqual({s["state"] for c in shield.cases() for s in c["stages"]}, {"yours", "open", "untried"})
        self.assertEqual([s["state"] for s in shield.drill()["cases"][0]["stages"]], ["yours"] + ["stopped"] * 5)
        self.assertEqual([s["state"] for s in shield.cases()[1]["stages"]], ["open"] + ["stopped"] * 6)
        # What an agent with every permission was held back by. Two of these it could do, if a person agreed.
        why = {t["id"]: t["why"] for t in shield.last["tries"] if t["by"] == "agent"}
        self.assertEqual({k for k, v in why.items() if "nobody agreed" in v}, {"agent_send", "agent_change"})
        self.assertEqual(len(why), 7)
        ids = [t["id"] for t in shield.last["tries"]]
        self.assertEqual(len(ids), len(set(ids)))
        for t in shield.last["tries"]:
            t["held"] = t["id"] != "panel"
        self.assertEqual([s["state"] for s in shield.cases()[0]["stages"]], ["yours", "stopped", "through", "stopped", "stopped", "stopped"])

    def test_without_a_cell_the_attempts_get_through_and_it_says_so(self):
        with mock.patch("launcher.shield.cell.kind", return_value=None):
            stages = self.desk.shield.drill()["cases"][0]["stages"]
        self.assertNotIn("stopped", [s["state"] for s in stages])

    def test_what_could_not_be_tried_is_never_counted_as_stopped_or_through(self):
        shield, broken = self.desk.shield, OSError("Operation not permitted")
        whole = shield.view()["attempts"]
        with mock.patch("launcher.shield.cell.kind", return_value="seatbelt"), mock.patch("launcher.shield.cell.wrap", side_effect=broken), mock.patch("launcher.shield.ThreadingHTTPServer", side_effect=broken):
            seen = shield.drill()
        tries = seen["drill"]["tries"]
        self.assertEqual(len(tries), whole)  # As many as the door has bolts, whatever failed.
        self.assertEqual({t["by"]: {t["held"] for t in tries if t["by"] == by} for t in tries for by in [t["by"]]}, {"program": {None}, "call": {True}, "agent": {None}})
        self.assertEqual([s["state"] for s in seen["cases"][0]["stages"]], ["yours"] + ["untried"] * 5)
        with mock.patch.object(self.desk.policy, "port", side_effect=OSError("gone")):
            self.assertEqual([t["held"] for t in shield.calls()], [None] * 7)
        # One that got through is said, even if another one of the same stage couldn't be tried.
        next(t for t in shield.last["tries"] if t["id"] == "network")["held"] = False
        self.assertEqual([s["state"] for s in shield.cases()[0]["stages"]], ["yours", "through", "untried", "untried", "untried", "through"])

    def test_many_refusals_in_a_minute_stand_out(self):
        def rows(where, values, limit):
            return [(str(i), 1_000_000 + i * gap, "business", "x", 0, 0, "app", None) for i in range(9)][::-1]
        for gap, found in ((1000, 1), (30_000, 0)):
            with mock.patch.object(self.desk.kernel, "rows", rows):
                alarms = self.desk.shield.alarms()
            self.assertEqual(len(alarms), found)
        self.assertEqual(self.desk.shield.alarms(), [])


if __name__ == "__main__":
    unittest.main()
