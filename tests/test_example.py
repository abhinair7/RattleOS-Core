"""The example that shows the gate without the desktop does what the README says."""

import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "examples/gate/try.py"


class Example(unittest.TestCase):
    def test_only_what_a_person_allowed_reaches_the_server(self):
        spec = importlib.util.spec_from_file_location("try_gate", FILE)
        example = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(example)
        self.assertEqual(example.main(), 1)

    def test_replay_matches_live_gate_and_shop(self):
        spec = importlib.util.spec_from_file_location("try_gate", FILE)
        example = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(example)
        source = FILE.with_name("receipts.js").read_text()
        receipts = json.loads(source.removeprefix("const receipts = ").strip().removesuffix(";"))
        for limit, prices in [(5, []), (10, [130]), (20, [130, 142])]:
            with self.subTest(limit=limit):
                report = example.run(limit)
                self.assertEqual([args["price"] for _, args in report["writes"]], prices)
                self.assertEqual(report["final"], prices[-1] if prices else 120)
                self.assertEqual(json.loads(json.dumps(report)), receipts[str(limit)])
        for bad in (0, 100, -1, True, "10", 10.5):
            with self.assertRaises(ValueError):
                example.run(bad)

    def test_it_also_works_on_a_plain_download(self):
        """A download has the kernel but not the proof checker, which comes with a full build. The gate has to hold there too."""
        host = ROOT / ".build/host/policy-host"
        if not host.is_file():
            self.skipTest("needs the policy host")
        with tempfile.TemporaryDirectory() as folder:
            there = Path(folder) / "RattleOS-Core"
            for name in ("infra", "examples", "launcher", "kernel/specs"):
                shutil.copytree(ROOT / name, there / name, ignore=shutil.ignore_patterns("__pycache__", "*.js", "*.html"))
            for name in ("launch.py", "mcp_gate.py", "gate.py"):
                shutil.copy(ROOT / name, there / name)
            (there / ".build/host").mkdir(parents=True)
            shutil.copy2(host, there / ".build/host/policy-host")
            run = lambda: subprocess.run([sys.executable, "examples/gate/try.py"], cwd=there, capture_output=True, text=True, timeout=60)  # noqa: E731
            done = run()
            # Where the checker was once, its absence is no plain download but a loss. Then nothing gets through.
            (there / ".build/checker-expected").touch()
            lost = run()
        self.assertEqual(done.returncode, 0, done.stderr[-600:])
        self.assertIn("4 changes. 1 reached the server.", done.stdout)
        self.assertIn("stopped  delete_everything()", done.stdout)
        self.assertNotEqual(lost.returncode, 0)
        self.assertNotIn("passed", lost.stdout)
        self.assertIn("Run make models", lost.stderr)


if __name__ == "__main__":
    unittest.main()
