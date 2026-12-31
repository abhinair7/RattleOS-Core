"""AI work in one place: what runs, what waits, what is done, and what was cut off. No model runs here."""

import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from apps import business
from launcher import desk, gateway
from launcher.policy import Policy
from launcher.tower import CALLED, Tower, claims


class TowerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        patcher = patch.object(gateway, "PROFILES", base / "profiles")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.desk = desk.Desk(base, Policy(True), lambda: [{"id": "here", "label": "Here", "cloud": False}], lambda model, consent: None)
        self.desk.start({"name": "Orion", "sample": True})
        self.tower = self.desk.tower

    def ship(self, heard=None):
        order = self.ready()
        meant = self.desk.do({"name": "ship_order", "arguments": {"order": order}}, heard)
        self.desk.confirm({"id": meant["id"], "yes": True})
        return order

    def ready(self):
        """An order that can be shipped now."""
        return next(n for n in business.run(self.desk.file, "summary", {})["needs"] if n["kind"] == "ship")["orders"][0]

    def test_work_that_was_cut_off_is_never_shown_as_done(self):
        ended, stopped = self.tower.begin("agents", "Compare two offers", "Here"), self.tower.begin("flows", "Remind late payers")
        self.tower.over(ended, "done")
        self.tower.over(stopped, "stopped")
        self.tower.begin("agents", "Read the letters", "Here", ["d1"])
        self.assertEqual([(d["what"], d["state"]) for d in self.tower.done()], [("Remind late payers", "stopped"), ("Compare two offers", "done")])
        # Rattle OS starts again, and the letters were never finished.
        later = Tower(self.desk)
        # Its words went with the Rattle OS that knew them, and none of them were ever on the disk.
        self.assertEqual([d["state"] for d in later.done()], ["cut", "stopped", "done"])
        for word in (b"letters", b"payers", b"offers"):
            self.assertNotIn(word, self.tower.file.read_bytes())
        self.assertIsNone(next(d for d in later.done() if d["state"] == "cut")["seconds"])
        later.forget("d1")
        self.assertEqual([d["state"] for d in later.done()], ["stopped", "done"])

    def test_a_question_is_kept_only_until_its_trace_is(self):
        ident = self.tower.begin("assistant", "Who owes us money?", "Here")
        self.tower.rests(ident, ["d2"])
        self.assertEqual([(d["what"], d["state"]) for d in Tower(self.desk).done()], [("", "cut")])
        Tower(self.desk).clear()
        self.assertEqual(Tower(self.desk).done(), [])
        ident = self.tower.begin("assistant", "Who is late?", "Here")
        self.tower.over(ident, "done")
        self.assertNotIn(b"Who is late?", self.tower.file.read_bytes())

    def test_only_so_much_is_kept_and_a_broken_file_stops_no_work(self):
        with patch("launcher.tower.KEEP", 3):
            for n in range(8):
                self.tower.over(self.tower.begin("agents", f"Task {n}"), "done")
        self.assertLessEqual(len(self.tower.done()), 4)
        self.tower.file.write_bytes(b"this is no database" * 100)
        self.assertIsNone(self.tower.begin("agents", "Task"))
        self.tower.over(None, "done")
        self.assertEqual(self.tower.done(), [])

    def test_a_change_shows_its_words_its_fields_and_the_way_back(self):
        order = self.ship("ship it")
        new = self.tower.did()[0]
        self.assertEqual((new["who"], new["operation"], new["heard"], new["back"]), ("person", "ship_order", "ship it", True))
        self.assertIn(("To ship", "Shipped"), [(t["before"], t["after"]) for t in new["touched"]])
        self.assertEqual(self.desk.view()["did"][0]["id"], new["id"])
        self.assertEqual(self.tower.done(), [])  # A person did it, so it is no AI work.
        self.assertEqual(next(o for o in business.run(self.desk.file, "orders", {}) if o["id"] == order)["status"], "shipped")

    def test_what_waits_and_what_runs(self):
        self.assertEqual((self.tower.running(), self.tower.waiting()), ([], []))
        self.desk.chat += [{"who": "person", "text": "Ship what is ready", "at": time.time(), "model": "Here"}, {"who": "assistant", "text": "", "steps": [{"label": "Read orders", "state": "done"}]}]
        self.desk.busy = True
        self.assertEqual([(r["who"], r["what"], r["now"]) for r in self.tower.running()], [("Assistant", "Ship what is ready", "Read orders")])
        order = self.ready()
        refused = [json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "1", "name": "mcp__business__ship_order", "input": {"order": order}}]}}),
                   json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "1", "is_error": True, "content": desk.DENIED}]}}), json.dumps({"type": "result", "result": "I have shipped it."})]
        self.desk.follow(iter(refused), {"text": "", "steps": []})
        card = self.tower.waiting()[0]
        self.assertEqual((card["who"], card["deed"]), ("Assistant", "change"))
        self.assertIn("Shipped", [t["after"] for t in card["touched"]])

    def test_every_kind_of_work_is_shown_and_can_be_stopped(self):
        self.assertEqual(set(self.tower.ends()), set(CALLED))
        page = (Path(__file__).parents[1] / "launcher" / "page" / "tower.js").read_text()
        for kind in CALLED:
            self.assertIn(f" {kind}: [", page.split("const WHERE", 1)[1].split("\n", 1)[0], "the page knows where to open it")
        self.desk.prompts.now = {"prompt": 1, "run": 1, "name": "Sort messages", "done": 3, "of": 80, "began": time.time()}
        self.addCleanup(setattr, self.desk.prompts, "now", None)
        self.desk.summaries.running["x"] = {"what": "Summary", "name": "Meeting", "began": time.time(), "share": .5, "model": "here", "error": None}
        self.addCleanup(self.desk.summaries.running.clear)
        self.assertEqual([(r["who"], r["now"]) for r in self.tower.running()], [("Prompt test", "3 of 80 replies"), ("Documents", "50% read")])
        self.assertEqual(self.desk.changed()["running"], 2)

    def test_stop_ends_one_thing_only(self):
        with patch.object(self.desk.flows, "stop") as flows, patch.object(self.desk.agents, "stop") as agents:
            self.tower.do({"stop": "flows"})
        flows.assert_called_once()
        agents.assert_not_called()
        self.assertFalse(self.desk.halted())
        for wrong in ("everything", None, []):
            with self.assertRaises((ValueError, TypeError)):
                self.tower.do({"stop": wrong})

    def test_a_run_is_done_only_with_proof(self):
        run = {"id": "r1"}
        self.assertEqual(self.tower.proof(run), "done")
        self.assertEqual(self.tower.proof({**run, "unseen": ["42"]}), "unseen")
        self.assertEqual(self.tower.proof({**run, "unseen": ["42"], "claims": True}), "claimed")
        self.assertEqual(self.tower.proof({**run, "claims": True, "receipts": [{"verified": True}, {"verified": None}]}), "unverified")
        call = {"id": "c1", "server": "bank", "tool": "pay_bill", "app": 3, "run": "r1", "started": 1000, "phase": 6, "call": {"name": "pay_bill", "arguments": {"to": "Aquila"}}}
        with patch("launcher.tower.once.waiting", return_value=[call]), patch.object(Path, "is_file", return_value=True), patch("launcher.tower.sqlite3.connect"):
            self.assertEqual((self.tower.proof({**run, "claims": True}), self.tower.proof({"id": "r2"})), ("unsure", "done"))
            card = self.tower.unsure()[0]
            self.assertEqual((card["what"], card["details"]), ("Pay bill", [["to", "Aquila"]]))
        with patch.object(self.tower, "unsure", side_effect=OSError):  # A log that can't be read proves nothing.
            self.assertEqual(self.tower.proof(run), "unsure")

    def test_an_answer_that_says_it_did_something(self):
        for said in ("I have shipped order 48.", "I’ve added Acme as a customer.", "Done! I updated the price.", "Order 4 was successfully shipped.", "I've now sent the invoice."):
            self.assertTrue(claims(said), said)
        for said in ("Order 48 is ready to ship. It waits for your yes.", "Orbit owes $4,000.", "I added up the three invoices.", "I found nothing late.", "You shipped it on Monday.", "", None):
            self.assertFalse(claims(said), said)


if __name__ == "__main__":
    unittest.main()
