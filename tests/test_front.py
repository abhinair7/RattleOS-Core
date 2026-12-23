"""The one field: every sentence takes the simplest way that settles it, and an agent that is started for a job can read what the job needs and nothing else."""

import json
from pathlib import Path

from launcher import front
from tests import test_agents, test_documents

CASES = json.loads((Path(__file__).parent / "front_cases.json").read_text())
KIND = {"solve": "build"}
WHY = "why does the lathe produce so much scrap, and what should we do about it?"


class FrontTests(test_agents.Stage, test_documents.Case):
    def way(self, text):
        return self.desk.say({"text": text, "context": {}})

    def test_sentences_take_the_way_that_was_written_down_first(self):
        for part, least in (("first", len(CASES["first"])), ("second", len(CASES["second"]) - 2)):
            right, wanted, given = 0, 0, 0
            for text, way, must in CASES[part]:
                said = self.way(text)
                right += KIND.get(said["kind"], said["kind"]) == way
                reads = {r["name"] for r in said.get("reads", [])}
                self.assertLessEqual(reads, set(front.READS), text)  # Never something that changes a record.
                wanted, given = wanted + len(must), given + len(reads & set(must))
            self.assertGreaterEqual(right, least, part)
            self.assertGreaterEqual(given, wanted - 1, part)

    def test_the_records_speak_before_any_model_does(self):
        said = self.way(WHY)
        self.assertEqual(said["kind"], "agent")
        self.assertTrue(said["facts"])
        self.assertTrue(all(f["of"] and f["window"] for f in said["facts"]))

    def test_an_agent_is_started_for_one_job_and_can_only_read(self):
        self.stage()
        with test_agents.patch.object(self.agents, "awake", side_effect=lambda models: models):
            ready = self.way(WHY)
            self.assertTrue(ready["models"])
            taken = ready["reads"][0]["name"]
            test_agents.Model.script = ["Most of the scrap is from dull tools."]
            run = self.agents.do({"do": "spawn", "text": WHY, "without": [taken]})["run"]
            self.until(lambda: not run["busy"])
        self.assertFalse(run.get("failed"), run["answer"])
        self.assertEqual((run["answer"], run["end"]), ("Most of the scrap is from dull tools.", "done"))
        asked = json.dumps(test_agents.Model.asked)
        self.assertIn("What the records say", asked)
        tools = {t["function"]["name"] for a in test_agents.Model.asked for t in a[2].get("tools") or []}
        self.assertFalse({t for t in tools if any(t.endswith(n) for n in ("ship_order", "set_stock", "add_customer", taken))}, tools)

    def test_what_the_rules_close_is_said_and_not_read(self):
        every = self.desk.allowed()
        name = self.way(WHY)["reads"][0]["name"]
        with test_agents.patch.object(self.desk, "allowed", return_value=every - {name}):
            said = self.way(WHY)
        self.assertNotIn(name, [r["name"] for r in said["reads"]])
        self.assertTrue(said["kept"])

    def test_the_index_tells_what_was_tested_just_now(self):
        seen = front.view(self.desk, self.desk.health)
        self.assertEqual([p["name"] for p in seen["parts"]], ["Records", "Copies", "Documents", "Models", "Connections", "Rules", "For you"])
        self.assertTrue(all(p["state"] in front.WORDS and p["said"] and p["app"] for p in seen["parts"]), seen)


if __name__ == "__main__":
    test_agents.unittest.main()
