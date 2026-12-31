"""The one field: every sentence takes the simplest way that settles it, and an agent that is started for a job can read what the job needs and nothing else."""

import json
from pathlib import Path
from unittest.mock import patch

from apps import business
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
                right += KIND.get(said["kind"], said["kind"]) == way or (way, said["kind"]) == ("agent", "known")  # A note of the trade saves asking a model.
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

    def test_the_assistant_answers_from_the_records_without_a_model(self):
        self.desk.halt({"on": True})  # Not even stopping all AI stops it, because no AI is asked.
        said = self.desk.ask({"text": "Who owes us money?"})
        self.assertFalse(said["busy"])
        self.assertTrue(said["chat"][-1]["found"]["records"])
        self.assertTrue(all(t["private"] for t in said["chat"][-2:]))  # No model elsewhere is ever told of it.
        material = self.desk.state()["materials"][0]
        now = self.desk.ask({"text": f"set the stock of {material['name']} to 7"})
        self.assertEqual((now["now"]["kind"], now["now"]["name"]), ("do", now["now"]["name"]))
        self.assertEqual(self.desk.state()["materials"][0]["stock"], material["stock"])  # Nothing happens before the yes.
        with self.assertRaisesRegex(ValueError, "All AI is stopped"):
            self.desk.ask({"text": "Who owes us money?", "anyway": True})

    def test_a_question_may_go_on_from_the_last_answer(self):
        earlier = {"ask": WHY, "answer": "Most of it is from dull tools."}
        alone = self.way("and what did that cost us?")
        self.assertEqual({f["name"] for f in self.way(WHY)["facts"]}, {f["name"] for f in self.desk.say({"text": "and what did that cost us?", "context": {"before": earlier}})["facts"]})
        self.assertNotEqual(alone.get("facts"), self.way(WHY)["facts"])
        self.assertEqual(front.whole("Which customers are in Boston?", earlier), "Which customers are in Boston?")  # This one stands alone.
        for wrong in (None, "x", {"ask": 3, "answer": "a"}, {"ask": "", "answer": "a"}):
            self.assertIsNone(front.before(wrong))

    def test_a_model_here_does_not_read_the_same_facts_twice(self):
        with test_agents.patch.object(self.desk.agents, "start", side_effect=lambda job: job):
            job = front.spawn(self.desk, {"text": WHY})
            self.assertFalse(set(job["records"]) & {f["name"] for f in self.way(WHY)["facts"]})
            self.assertNotIn("Look something up", job["rules"]) if not job["records"] else None

    def test_what_the_rules_close_is_said_and_not_read(self):
        every = self.desk.allowed()
        name = self.way(WHY)["reads"][0]["name"]
        with test_agents.patch.object(self.desk, "allowed", return_value=every - {name}):
            said = self.way(WHY)
        self.assertNotIn(name, [r["name"] for r in said["reads"]])
        self.assertTrue(said["kept"])

    def test_a_model_elsewhere_never_hears_of_what_stays_here(self):
        row = max(business.run(self.desk.file, "customers", {}), key=lambda r: r["owes"])  # The one that the facts begin with.
        business.run(self.desk.file, "keep_here", {"customer": row["name"], "stays": True})
        reads = ["customers", "orders", "invoices"]
        here, away = (json.dumps(front.facts(self.desk, reads, [], veil)) for veil in (False, True))
        self.assertIn(row["name"], here)
        self.assertNotIn(row["name"], away)
        # Someone's own server is another computer too, and a model there gets the facts without that customer.
        server = {"id": "server", "name": "big", "label": "Our server", "remote": True}
        with patch.object(self.desk.agents, "models", return_value=[server]), patch.object(self.desk.agents, "start", side_effect=lambda body: body):
            sent = front.spawn(self.desk, {"text": "Which customers owe us the most, and why?", "model": "server"})
            # An answer from before may rest on records that stay here, so only the question goes along.
            on = front.spawn(self.desk, {"text": "and why is that?", "model": "server", "before": {"ask": "Who owes us the most?", "answer": "8 customers, $1,265,929.50 in all."}})
            # With no model on this computer, nothing goes to the one elsewhere unless a person picks it.
            with self.assertRaisesRegex(ValueError, "No model answers on this computer"):
                front.spawn(self.desk, {"text": "Which customers owe us the most, and why?"})
        self.assertNotIn(row["name"], sent["facts"])
        self.assertIn("Who owes us the most?", on["ask"])
        self.assertNotIn("1,265,929", on["ask"])
        # Even if facts with that name got as far as the agent, it wouldn't start.
        job = {"ask": "Who owes us?", "rules": "Answer.", "facts": f"{row['name']}: 3 invoices", "model": "server", "steps": 3, "seconds": 60, "context": 4096}
        for more, why in (({"veil": True}, "stays on this computer"), ({}, "put together for a model on this computer"), ({"facts": "8 customers, 1,265,929.50 in all"}, "put together for a model on this computer")):
            with patch.object(self.desk, "chosen", return_value={**server, "place": "server"}), self.assertRaisesRegex(ValueError, why):
                self.desk.agents.start({**job, **more})

    def test_the_index_tells_what_was_tested_just_now(self):
        with patch.object(self.desk.tower, "waiting", return_value=[
                {"deed": "unsure", "what": "private question"}, {"deed": "send", "id": "private token"}]) as queue:
            seen = front.view(self.desk, self.desk.health)
            queue.assert_called_once_with(reconcile=False)
        self.assertEqual(seen["attention"], {"uncertain": 1, "decisions": 1, "stopped": False})
        self.assertNotIn("private question", str(seen))
        self.assertNotIn("private token", str(seen))
        self.assertEqual([p["name"] for p in seen["parts"]], ["Records", "Backups", "Documents", "Models", "Connections", "Rules", "For you"])
        self.assertTrue(all(p["state"] in front.WORDS and p["said"] and p["app"] for p in seen["parts"]), seen)


if __name__ == "__main__":
    test_agents.unittest.main()
