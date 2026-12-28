"""The Builder: from a problem to a table and a workflow that answers it, with no AI model on the computer."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from launcher import builder
from launcher.bases import ENGINE
from launcher.desk import Desk
from launcher.policy import HOST, Policy

LATE = """Vendor,PO,Material,Promised,Arrived
Kestrel Metals,4711,Aluminium plate,2020-12-01,
Kestrel Metals,4712,Steel bar,2020-12-05,2020-12-04
Nordlager,4713,Bearing 7014,2020-12-10,
Kestrel Metals,4714,Titanium rod,2020-12-12,
Fastline,4715,Bolts M8,2099-12-30,
"""


@unittest.skipUnless(ENGINE.is_file() and HOST.is_file(), "needs make engine and make host")
class Builder(unittest.TestCase):
    def setUp(self):
        self.held = tempfile.TemporaryDirectory()
        self.desk = Desk(Path(self.held.name), Policy(True), lambda: [], lambda *a: None)
        self.desk.post("/api/desk/start", {"name": "Kestrel Works", "sample": True})
        # No model anywhere, so nothing here can lean on one.
        for what in (patch.object(self.desk, "choices", return_value=[]), patch.object(self.desk.agents, "models", return_value=[]), patch.object(self.desk.bases, "held", side_effect=ValueError("no model"))):
            what.start()
            self.addCleanup(what.stop)
        self.addCleanup(self.held.cleanup)
        self.addCleanup(self.desk.close)

    def do(self, what, **more):
        return builder.do(self.desk, {"do": what, **more})

    def run_flow(self, flow):
        self.desk.flows.do({"do": "start", "flow": flow, "given": {}})
        for _ in range(200):
            run = self.desk.flows.run
            if not run["busy"]:
                return run
            time.sleep(0.05)
        self.fail("The workflow didn't end")

    def test_spoken_ticketing_goal_builds_and_runs_a_real_workflow(self):
        before = len(self.desk.bases.view()["bases"])
        intent = self.desk.say({"text": "Make a ticketing system"})
        self.assertEqual(intent["kind"], "solve")
        said = self.do("say", text=intent["text"])
        self.assertEqual(said["plan"]["table"]["name"], "Tickets")
        self.assertEqual(len(self.desk.bases.view()["bases"]), before)
        csv = "What is needed,From,Urgency,Opened,Who takes it,Solved\nPrinter broken,Alice,Stops work,2020-01-01,,\n"
        made = self.do("build", talk=said["talk"], csv=csv)
        self.assertEqual(made["issue"], "")
        result = self.run_flow(made["flow"])
        self.assertEqual(result["end"], "done", result["said"])
        self.assertIn("1 ticket has nobody", result["result"]["text"])

    def test_a_file_becomes_an_answer_without_any_model(self):
        said = self.do("say", text="our suplliers deliver late")
        fits = self.do("fits", talk=said["talk"], csv=LATE)
        self.assertEqual(fits["fits"], ["Vendor", "PO", "Material", "Promised", "Arrived"])
        made = self.do("build", talk=said["talk"], csv=LATE)
        self.assertEqual((made["base"]["rows"], made["asks"]), (5, 0))
        run = self.run_flow(made["flow"])
        self.assertEqual(run["end"], "done", run["said"])
        self.assertIn("3 deliveries are late", run["result"]["text"])
        self.assertEqual(run["result"]["by_vendor"], "Kestrel Metals 2, Nordlager 1")

    def test_a_list_that_is_here_already_is_used_as_it_is(self):
        self.desk.bases.do({"do": "create", "name": "Contracts", "csv": "Customer,Site,Yearly Amt,End Date\nRudy's,Lewis,3200,2020-04-04\nPho Saigon,,2400,2099-08-24\n"})
        self.desk.bases.do({"do": "create", "name": "Contracts of old", "csv": "Paper,Shelf\nA,1\n"})  # The same name, and nothing that would do.
        said = self.do("say", text="Tell me each month which contracts end in the next 60 days")
        self.assertEqual([(t["table"], t["rows"]) for t in said["there"]], [("Contracts", 2)])
        use, before = said["there"][0], len(self.desk.bases.view()["bases"])
        fits = self.do("fits", talk=said["talk"], use=use)
        self.assertEqual((set(fits["fits"]) >= {"Customer", "End Date"}, fits["adds"]), (True, ["Renewed on"]))
        made = self.do("build", talk=said["talk"], use=use)
        self.assertEqual((made["base"]["id"], made["issue"], len(self.desk.bases.view()["bases"])), (use["base"], "", before))
        run = self.run_flow(made["flow"])
        self.assertEqual(run["end"], "done", run["said"])
        self.assertIn("Rudy's", str(run["result"]))
        self.assertNotIn("Pho", str(run["result"]))
        with self.assertRaisesRegex(ValueError, "isn't there"):
            self.do("fits", talk=said["talk"], use={"base": use["base"], "table": "Gone"})

    def test_a_large_table_is_counted_whole(self):
        lines = "".join(f"Kestrel,{i},Part,2020-01-01,\n" for i in range(1500))
        said = self.do("say", text="suppliers deliver late")
        run = self.run_flow(self.do("build", talk=said["talk"], csv="Vendor,PO,Material,Promised,Arrived\n" + lines)["flow"])
        self.assertIn("1500 deliveries are late, out of 1500", run["result"]["text"], run["said"])

    def test_every_known_problem_can_be_built_and_run(self):
        for r in json.loads((ENGINE.parents[3] / "engine/src/plan.json").read_text()):
            said = self.do("say", talk={"issues": [r["id"]], "at": 0, "known": {}, "limits": {}})
            made = self.do("build", talk=said["talk"])
            run = self.run_flow(made["flow"])
            self.assertEqual(run["end"], "done", (r["id"], run["said"]))
            self.assertTrue(json.dumps(run["result"]), r["id"])

    def test_a_table_that_is_not_what_was_agreed_is_said_so(self):
        said = self.do("say", text="Our suppliers are always late and we find out too late")
        make = self.desk.bases.do

        def loses(body):
            """A copy that loses the last line of a file."""
            return make({**body, "csv": body["csv"].rsplit("\n", 2)[0] + "\n"} if body["do"] == "create" else body)

        with patch.object(self.desk.bases, "do", loses):
            made = self.do("build", talk=said["talk"], csv=LATE)
        self.assertIn("Check the import", made["issue"])
        odd = LATE.replace("\n", "\r\n") + "\r\n\r\n"  # Another program's line ends, and empty lines at the end.
        self.assertEqual(self.do("build", talk=said["talk"], csv=odd)["issue"], "")

    def test_nothing_is_made_before_it_can_be(self):
        before = len(self.desk.bases.view()["bases"])
        said = self.do("say", text="suppliers deliver late")
        with self.assertRaises(ValueError):
            self.do("build", talk=said["talk"], csv="Name,Colour\nA,red\n")
        with self.assertRaises(ValueError):
            self.do("build", talk={"issues": ["late"], "at": 0, "known": {"late": {"n": 1, "m": 1}}, "limits": {}})
        with patch.object(self.desk, "halted", return_value=True), self.assertRaises(ValueError):
            self.do("build", talk=said["talk"])
        self.assertEqual(len(self.desk.bases.view()["bases"]), before)

    def test_an_agent_is_never_promised_without_a_model(self):
        said = self.do("say", text="suppliers deliver late")
        said = self.do("say", talk=said["talk"], text="I want an agent")
        self.assertNotEqual(said["plan"]["way"], "agent")
        self.assertIn("isn't possible yet", " ".join(said["say"]))


if __name__ == "__main__":
    unittest.main()
