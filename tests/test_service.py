"""The project that is handed over: only what a request needs, nothing of a person's own changes is lost, and its own tests pass."""

import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from launcher import office, stack
from launcher.desk import Desk
from launcher.policy import Policy

HERE = Path(__file__).parent


class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.desk = Desk(Path(cls.folder.name).resolve(), Policy(True), lambda: [], lambda model, consent: None)
        cls.desk.start({"name": "Orion", "sample": True, "papers": True})

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_the_project_is_handed_over_and_what_somebody_changed_stays(self):
        first = office.do(self.desk, {"do": "project"})
        place = Path(first["folder"])
        self.assertEqual((first["kept"], first["papers"]), ([], 6))
        self.assertEqual((place / "company").stat().st_mode & 0o777, 0o700)
        (place / "README.md").write_text("ours")
        self.assertEqual(office.do(self.desk, {"do": "project"})["kept"], ["README.md"])
        self.assertEqual((place / "README.md").read_text(), "ours")
        for file in place.rglob("*.py"):
            ast.parse(file.read_text(), str(file))
        for line in (place / "company/cases.jsonl").read_text().splitlines():
            self.assertEqual(set(json.loads(line)), {"question", "answer", "source", "kind"})

    def test_nobody_gets_a_file_that_they_dont_need(self):
        whole = stack.needed_all()
        lean = stack.needed("Give me the code for LoRA")
        self.assertLess(len(lean), 12)
        self.assertNotIn("Dockerfile", lean)
        for t in stack.TOOLS:
            files = stack.needed(t["name"])
            self.assertLess(len(files), len(whole) * .75, t["name"])
            for f in files:  # Whatever a file takes from another one is there.
                self.assertLessEqual(stack.uses(stack.SOURCE / f), set(files), f)
            read = stack.fitted("README.md", (stack.SOURCE / "README.md").read_text(encoding="utf-8"), files)
            for named in re.findall(r"(?m)^\| `([^`]+)`", read):
                self.assertTrue(any(f in (named, f"src/service/{named}") for f in files), named)
        self.assertEqual(set(whole), set(stack.needed(" ".join(t["name"] for t in stack.TOOLS) + " Pub/Sub")) | {".DS_Store"} & set(whole))

    def test_the_project_passes_its_own_tests(self):
        heavy = ["test_lora", "test_embed"]  # They load PyTorch, so the others needn't wait for them.
        rest = [f.stem for f in sorted((stack.SOURCE / "tests").glob("test_*.py")) if f.stem not in heavy]
        runs = [subprocess.Popen([sys.executable, "-W", "ignore", str(HERE / "service_runner.py"), str(stack.SOURCE), *names], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for names in (heavy, rest)]
        for run in runs:
            said = run.communicate(timeout=300)[0]
            self.assertEqual(run.returncode, 0, said[-3000:])
            self.assertIn(" 0 failed", said)


if __name__ == "__main__":
    unittest.main()
