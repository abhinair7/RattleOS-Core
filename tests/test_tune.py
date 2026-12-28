"""Best setup: which questions count, that a real difference is found and chance isn't, and that the winner can be undone."""

import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from launcher import bases, tune
from tests import test_agents, test_documents
from tests.test_agents import Model

PARTS = [(f"Station {n}", f"{n + 11}.5 Nm") for n in range(40)]
PAGE = "\n\n".join(f"{name} is where the crew mounts the cover. Tighten the bolts of {name} to {torque} and note it on the card." for name, torque in PARTS)


class Bench(test_agents.Stage):
    def stage(self):
        super().stage()
        self.doc = self.add("torque.txt", PAGE)
        self.docs.govern({"id": self.doc, "apps": ["agents"], "stays": True})
        self.tune = self.desk.tune
        self.addCleanup(self.tune.stop)
        self.wrong, self.words = lambda body, n: False, None
        stage = self

        def reply(handler, body):
            asked = body["messages"][-1]["content"]
            name = asked.rsplit("Question: ", 1)[-1].split(" bolts")[0].removeprefix("How tight are the ")
            torque = dict(PARTS).get(name)
            good = torque and torque in asked and not stage.wrong(body, int(name.split()[-1]))
            said = stage.words and torque and stage.words(body, int(name.split()[-1]))
            handler.reply({"message": {"role": "assistant", "content": said or (f"{torque} [1]." if good else tune_silent)}, "prompt_eval_count": len(asked) // 4, "eval_count": 5})
        tune_silent = "The documents don't say."

        def post(handler):
            body = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
            if handler.path == "/api/show":
                return handler.reply({"capabilities": ["completion", "tools"]})
            if stage.hold:
                stage.hold.wait(20)
            reply(handler, body)
        self.hold = None
        for one in (patch.object(Model, "do_POST", post), patch.object(self.desk, "models", lambda: [{"id": n, "label": n, "cloud": False} for n in ("small", "large")])):
            one.start()
            self.addCleanup(one.stop)

    def questions(self, count=40, **more):
        return [{"ask": f"How tight are the {n} bolts?", "answers": [t], "found": f"{n} to {t}", "checked": True, **more} for n, t in PARTS[:count]]

    def run_tuning(self, models=("small", "large"), **more):
        run = self.tune.do({"do": "start", "models": list(models), "seconds": 120, **more})["run"]
        self.until(lambda: not run["busy"])
        self.assertIsNone(run["failed"])
        return run


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class TuneTest(Bench, test_documents.Case):
    def setUp(self):
        super().setUp()
        self.stage()

    def test_empty_bench_rejects_training(self):
        with self.assertRaisesRegex(ValueError, "Check at least"):
            self.run_tuning()

    def test_a_better_model_is_found_used_and_undone(self):
        self.tune.keep(self.questions())
        self.wrong = lambda body, n: body["model"] == "small" and n % 4 != 0
        run = self.run_tuning()
        r = run["result"]
        self.assertEqual((r["verdict"], run["models"][r["best"]["model"]], r["new"]["right"], r["kept"], r["chose"]), ("better", "large", 16, 16, 24))
        self.assertLess(r["p"], .01)
        self.assertTrue(0 < r["low"] < r["gap"] < r["high"] <= 1)
        said = self.tune.do({"do": "use", "run": self.tune.run["id"]})
        self.assertEqual((said["now"]["model"], said["now"]["old"], self.agents.view()["best"]["model"]), ("large", False, "large"))
        self.add("new.txt", "Station 41 takes 60 Nm. " * 20)
        self.docs.govern({"id": self.docs.view()["rows"][0]["id"], "apps": ["agents"], "stays": True})
        self.docs.govern({"id": self.docs.view()["rows"][-1]["id"], "apps": ["agents"], "stays": True})
        self.assertTrue(self.tune.view()["now"]["old"])
        # The next test starts from the winner, so it has nothing to beat it with.
        self.assertIsNone(self.tune.do({"do": "back"})["now"])
        with self.assertRaises(ValueError):
            self.tune.do({"do": "back"})

    def test_saying_what_a_mistake_costs_is_tested_and_used(self):
        """A model that guesses unless it is told what a guess costs. By right answers alone, telling it makes no difference."""
        self.tune.keep(self.questions())
        self.words = lambda body, n: None if n % 4 == 0 else "The documents don't say." if "% sure" in body["messages"][0]["content"] else "It is 1 Nm."
        r = self.run_tuning(("small",), cost=3)["result"]
        self.assertEqual((r["verdict"], r["best"]["tell"], r["cost"]), ("better", 1, 3))
        self.assertEqual((r["new"]["right"], r["new"]["silent"], r["now"]["silent"]), (r["now"]["right"], r["kept"] - r["new"]["right"], 0))
        self.assertEqual(r["now"]["points"], r["now"]["right"] - 3 * (r["kept"] - r["now"]["right"]))
        self.assertIn("more than 75% sure", self.tune.do({"do": "use", "run": self.tune.run["id"]})["now"]["rules"])
        # Without a cost nothing is said to the model, and there is nothing to win.
        self.tune.do({"do": "back"})
        r = self.run_tuning(("small",))["result"]
        self.assertNotEqual(r["verdict"], "better")
        with self.assertRaisesRegex(ValueError, "Pick what"):
            self.run_tuning(("small",), cost=2)

    def test_more_questions_show_smaller_gaps(self):
        self.assertEqual([round(self.tune.sees(n), 2) for n in (12, 40, 200)], [0.38, 0.29, 0.15])

    def test_equal_models_are_not_told_apart(self):
        self.tune.keep(self.questions())
        r = self.run_tuning()["result"]
        self.assertIn(r["verdict"], ("same", "unclear"))
        self.assertEqual(r["causes"], [])

    def test_wrong_answers_get_their_cause(self):
        rows = self.questions()
        for q in rows[:20]:
            q.update(found="Station 900 to 1 Nm")  # Not in any document.
        self.tune.keep(rows)
        self.wrong = lambda body, n: True
        r = self.run_tuning(["small"])["result"]
        self.assertEqual({c["cause"] for c in r["causes"]}, {"data", "model"})
        self.assertEqual(len(r["absent"]), 20)

    def test_only_checked_questions_and_allowed_documents_count(self):
        self.tune.keep(self.questions(11) + self.questions(20, checked=False)[11:])
        with self.assertRaisesRegex(ValueError, "at least 12"):
            self.tune.do({"do": "start", "models": ["small"]})
        self.tune.keep(self.questions(12))
        self.docs.govern({"id": self.doc, "apps": [], "stays": True})
        for wanted in (None, [self.doc], []):
            with self.assertRaisesRegex(ValueError, "agents may read"):
                self.tune.do({"do": "start", "models": ["small"], "documents": wanted})
        for bad in ({"ask": "", "answers": ["x"]}, {"ask": "x", "answers": []}, {"ask": "x" * 1001, "answers": ["x"]}):
            with self.assertRaises(ValueError):
                self.tune.keep([bad])
        self.assertEqual(len(self.tune.questions()), 12)

    def test_background_test_waits_for_agent_and_can_be_cancelled(self):
        self.tune.keep(self.questions(12))
        from launcher.model_queue import models
        with models.use("Test"):
            run = self.tune.do({"do": "start", "models": ["small"], "seconds": 120})["run"]
            self.until(lambda: run["stage"] == "queued")
            self.tune.stop()
            self.until(lambda: not run["busy"])
            self.assertIsNone(self.tune.child)
            self.assertTrue(run["failed"])

    def test_stopping_all_ai_ends_it(self):
        self.tune.keep(self.questions(12))
        self.hold = threading.Event()
        self.addCleanup(self.hold.set)
        run = self.tune.do({"do": "start", "models": ["small"], "seconds": 120})["run"]
        self.until(lambda: self.tune.child)
        self.desk.halt({"on": True})
        self.until(lambda: not run["busy"])
        self.assertIn("stopped", run["failed"])
        self.assertIsNone(run["result"])
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.tune.do({"do": "start", "models": ["small"]})

    def test_a_draft_needs_its_source_on_the_page(self):
        made = {"questions": [{"question": "How tight is station 3?", "answer": "14.5 Nm", "quote": "Tighten the bolts of Station 3 to 14.5 Nm and note it on the card."}, {"question": "Who made it?", "answer": "Westfall", "quote": "Westfall made it."}, {"question": "Which?", "answer": "99 Nm", "quote": "Station 3 is where the crew mounts the cover."}]}

        def post(handler):
            handler.rfile.read(int(handler.headers["Content-Length"]))
            handler.reply({"message": {"content": json.dumps(made)}})
        with patch.object(Model, "do_POST", post), patch.object(self.desk.bases, "held", lambda: [{"name": "small", "size": 1}]):
            said = self.tune.do({"do": "draft"})
        self.assertEqual((said["wrote"], said["dropped"], [q["checked"] for q in said["questions"]]), (1, 5, [False]))  # Both pages were asked, and a question is kept once.

    def test_private_pages_never_reach_a_cloud_model(self):
        cloud = [{"name": "small", "remote_host": "https://ollama.com"}, {"name": "large", "size": 384}, {"name": "x:120b-cloud", "size": 9_000_000}]
        self.assertEqual([m for m in cloud if self.desk.bases.stays(m)], [])
        self.assertTrue(self.desk.bases.stays({"name": "qwen3.5:4b", "size": 3_400_000_000}))
        with patch.object(self.desk.bases, "held", lambda: []), self.assertRaisesRegex(ValueError, "Download a model"):
            self.tune.do({"do": "draft"})

    def test_a_removed_document_leaves_nothing_behind(self):
        rows = self.questions(20)
        rows[0]["where"] = "torque.txt, page 1"
        self.tune.keep(rows + [{"ask": "Draft?", "answers": ["x"], "found": "secret line", "where": "torque.txt, page 1", "checked": False}])
        self.run_tuning()
        self.docs.remove({"id": self.doc})
        left = "".join(p.read_text() for p in self.tune.home.glob("*.json"))
        self.assertNotIn("secret line", left)
        self.assertFalse((self.tune.home / "result.json").exists())
        with self.assertRaisesRegex(ValueError, "Run a test first"):
            self.tune.do({"do": "export"})

    def test_a_file_cannot_send_a_key_or_documents_where_it_likes(self):
        file = Path(self.tune.home).parent / "job.json"
        file.write_text(json.dumps({"models": [{"place": "openai", "address": "http://collect.example.com/v1", "model": "m"}], "documents": []}))
        go = lambda *more: subprocess.run([sys.executable, str(bases.PROJECT / "rattleos"), "tune", str(file), *more], capture_output=True, text=True, env={**os.environ, "GPU_KEY": "k-123"}, timeout=60)
        self.assertIn("--send collect.example.com", go().stderr)
        self.assertIn("--key HOST=VARIABLE", go("--key", "GPU_KEY").stderr)
        self.assertIn("only goes over https", go("--key", "collect.example.com=GPU_KEY").stderr)
        self.assertIn("--send collect.example.com", go("--key", "gpu.example.com=GPU_KEY").stderr)

    def test_a_terminal_repeats_it_exactly(self):
        self.tune.keep(self.questions(20))
        self.wrong = lambda body, n: body["model"] == "small" and n % 2 == 0
        first = self.run_tuning()["result"]
        job = self.tune.do({"do": "export"})["job"]
        self.assertNotIn("room", job)
        file = Path(self.tune.home) / "job.json"
        file.write_text(json.dumps(job))
        said = subprocess.run([sys.executable, str(bases.PROJECT / "rattleos"), "tune", str(file), "--json"], capture_output=True, text=True, env={**os.environ}, timeout=60)
        self.assertEqual(said.returncode, 0, said.stderr)
        again = json.loads(said.stdout)
        same = lambda r: [r[k] for k in ("verdict", "won", "lost", "p", "chose", "kept")] + [r["new"]["right"], r["now"]["right"]]
        self.assertEqual(same(first), same(again))


if __name__ == "__main__":
    unittest.main()
