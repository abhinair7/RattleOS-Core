"""Nothing that is said to an AI, or by it, is written to the disk. A stand-in plays the model, and every byte of every file is read."""

import os
from pathlib import Path
import unittest
from unittest.mock import patch

from launcher import bases
from launcher.traces import Traces
from tests import test_agents, test_documents

Model = test_agents.Model
ASKED, ANSWERED, LOOKED = "quillwort", "marmalade", "zephyrine"  # Words that no program writes by itself.


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class NothingIsKept(test_agents.Stage, test_documents.Case):
    def setUp(self):
        super().setUp()
        self.stage()
        nothing = patch.dict(os.environ, {"PATH": "/usr/bin:/bin"})
        nothing.start()
        self.addCleanup(nothing.stop)

    def written(self):
        """Which of the words are in any file that Rattle OS wrote, also in what SQLite had deleted."""
        found = set()
        for place in {Path(self.desk.home), Path(self.desk.profile)}:
            for file in (f for f in place.rglob("*") if f.is_file()):
                raw = file.read_bytes().lower()
                found |= {(word, file.name) for word in (ASKED, ANSWERED, LOOKED) if word.encode() in raw or word.encode("utf-16-le") in raw}
        return found

    def talk(self):
        Model.script = [[("business__orders", {"search": LOOKED})], f"None is late, says {ANSWERED}."]
        self.desk.ask({"text": f"Is the {ASKED} order late?", "model": "here"})
        self.until(lambda: not self.desk.busy)
        return self.desk.chat[-1]

    def test_the_assistant_leaves_only_times(self):
        said = self.talk()
        self.assertIn(ANSWERED, said["text"])
        self.assertEqual(self.written(), set())
        ident = said["trace"]["id"]
        # While Rattle OS runs, the person can still look at it.
        one = self.desk.traces.one({"id": ident})
        self.assertEqual((one["held"], ASKED in one["question"], LOOKED in str(one["spans"])), ("now", True, True))
        # Another start of Rattle OS knows the times and not one word.
        later = Traces(self.desk.home).one({"id": ident})
        self.assertEqual((later["held"], later["question"], later["answer"], later["total"]), ("", "", "", one["total"]))
        self.assertNotIn(LOOKED, str(later))

    def test_a_person_can_keep_one_answer_and_take_that_back(self):
        first, second = self.talk()["trace"]["id"], self.talk()["trace"]["id"]
        self.assertEqual(self.desk.traces.keep({"id": first, "yes": True})["kept"], 1)
        self.assertEqual({w for w, _ in self.written()}, {ASKED, ANSWERED, LOOKED})
        fresh = Traces(self.desk.home)
        self.assertEqual([fresh.one({"id": i})["held"] for i in (first, second)], ["kept", ""])
        with self.assertRaisesRegex(ValueError, "gone"):
            fresh.keep({"id": second, "yes": True})
        with self.assertRaises(ValueError):
            fresh.keep({"all": True, "yes": True})
        fresh.keep({"all": True, "yes": False})
        self.assertEqual(self.written(), set())

    def test_an_agent_leaves_nothing_but_what_a_person_approved(self):
        base = self.desk.bases.do({"do": "create", "name": "Parts", "tables": [{"name": "Stock", "columns": [{"name": "Part", "kind": "text"}]}]})["id"]
        run = self.go([[("find_rows", {"table": "Stock", "search": LOOKED})], [("add_row", {"table": "Stock", "values": {"Part": "bolt"}})], f"Done, {ANSWERED}."],
                      ask=f"Add the {ASKED} part", tables={base: {"Stock": ["find", "add"]}})
        self.assertTrue(run["waiting"], run.get("answer"))
        self.decide(run, True)
        self.assertIn(ANSWERED, run["answer"])
        self.assertEqual(self.written(), set())
        self.assertEqual(len(self.desk.bases.do({"do": "rows", "id": base, "table": "Stock"})["rows"]), 1)
        self.assertIn(ASKED, self.desk.tower.done()[0]["what"])


if __name__ == "__main__":
    unittest.main()
