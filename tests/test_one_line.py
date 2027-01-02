"""install.sh puts the program in one folder, starts it, updates it, and leaves everything else alone. No network is used."""
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "install.sh"


class OneLine(unittest.TestCase):
    def setUp(self):
        hold = tempfile.TemporaryDirectory()
        self.addCleanup(hold.cleanup)
        self.at = Path(hold.name).resolve()
        self.home, self.app = self.at / "a home", self.at / "a home/.rattleos"
        self.home.mkdir()
        tools = self.at / "tools"  # Where the programs aren't ready-made, Rust must be there.
        tools.mkdir()
        (tools / "cargo").write_text("#!/bin/sh\n")
        (tools / "cargo").chmod(0o755)
        self.path = f"{tools}{os.pathsep}{os.environ['PATH']}"

    def release(self, name, files):
        top = self.at / name / "RattleOS-Core-main"
        top.mkdir(parents=True)
        for path, text in files.items():
            (top / path).write_text(text)
        with tarfile.open(self.at / f"{name}.tar.gz", "w:gz") as out:
            out.add(top, arcname=top.name)
        return (self.at / f"{name}.tar.gz").as_uri()

    def install(self, source, *args, **more):
        env = {"HOME": str(self.home), "PATH": self.path, "RATTLEOS_FROM": source, **more}
        # Fed through a pipe, as "curl ... | sh" does it.
        return subprocess.run(["sh", "-s", "--", *args], input=SCRIPT.read_text(), env=env, capture_output=True, text=True, timeout=60)

    def left(self):
        return sorted(p.name for p in self.home.iterdir() if p.name != "Library")  # macOS makes that for any Python.

    def test_it_installs_and_starts_and_updates(self):
        first = self.release("one", {"launch.py": "import sys\nprint('started', sys.argv[1:])\n", "old.py": ""})
        done = self.install(first, "--no-open")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("started ['--no-open']", done.stdout)
        again = self.home / ".local/bin/mello"
        self.assertIn("started ['x']", subprocess.run([str(again), "x"], capture_output=True, text=True).stdout)
        (self.app / ".build").mkdir()
        (self.app / ".build/made").write_text("kept")
        (self.home / "RattleOS").mkdir()
        (self.home / "RattleOS/company").write_text("theirs")
        done = self.install(self.release("two", {"launch.py": "print('newer')\n"}))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("newer", done.stdout)
        self.assertFalse((self.app / "old.py").exists())
        self.assertEqual((self.app / ".build/made").read_text(), "kept")
        self.assertEqual((self.home / "RattleOS/company").read_text(), "theirs")
        self.assertEqual(self.left(), [".local", ".rattleos", "RattleOS"])

    def test_it_leaves_alone_what_it_did_not_make(self):
        source = self.release("one", {"launch.py": "print('started')\n"})
        self.app.mkdir()
        (self.app / "letters").write_text("mine")
        done = self.install(source)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("didn't make", done.stderr)
        self.assertEqual([p.name for p in self.app.iterdir()], ["letters"])
        own = self.home / ".local/bin/mello"
        own.parent.mkdir(parents=True)
        own.write_text("another program")
        done = self.install(source, RATTLEOS_APP=str(self.at / "elsewhere"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(own.read_text(), "another program")

    def test_a_bad_download_changes_nothing(self):
        good = self.release("one", {"launch.py": "print('started')\n"})
        self.assertEqual(self.install(good, RATTLEOS_NO_START="1").returncode, 0)
        for bad in ((self.at / "missing").as_uri(), self.release("other", {"readme": "not it"})):
            done = self.install(bad)
            self.assertNotEqual(done.returncode, 0)
            self.assertEqual((self.app / "launch.py").read_text(), "print('started')\n")
            self.assertEqual(self.left(), [".local", ".rattleos"])


if __name__ == "__main__":
    unittest.main()
