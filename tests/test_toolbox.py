"""The tools that people run themselves: only fixed commands, and nothing from the page can add to them."""

from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest import mock

from launcher import toolbox


class ToolboxTest(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.home, self.ran = Path(held.name).resolve(), []
        self.box = toolbox.Toolbox(self.home / "it's.sqlite", lambda words, folder=None, stay=False: self.ran.append((list(words), folder)))
        found = mock.patch.object(toolbox, "find", lambda command: f"/bin/{command}")
        found.start()
        self.addCleanup(found.stop)

    def test_every_tool_is_complete(self):
        self.assertEqual(len(toolbox.BY_ID), len(toolbox.TOOLS))
        for t in toolbox.TOOLS:
            self.assertTrue(t["run"] and t["page"].startswith("https://") and set(t["jobs"]) <= set(toolbox.JOBS), t["id"])
            for words in [*t["run"].values(), t["sign_in"], t["check"], t["install"]]:
                self.assertTrue(words is None or all(isinstance(w, str) and w for w in words), t["id"])

    def test_the_page_picks_only_fixed_commands(self):
        folder = self.home / "a $(touch gone); 'b'"
        folder.mkdir()
        self.box.do({"id": "tofu", "do": "run", "what": "Show changes", "folder": str(folder)})
        self.assertEqual(self.ran, [(["tofu", "plan"], folder)])
        for bad in ({"id": "rm"}, {"id": "tofu"}, {"id": "tofu", "do": "run", "what": "plan; id", "folder": "~"}, {"id": "tofu", "do": "sign in"},
                    {"id": "tofu", "do": "run", "what": "Show changes", "folder": "nowhere"}, {"id": "cursor", "do": "install"}):
            with self.assertRaises(ValueError, msg=bad):
                self.box.do(bad)
        self.assertEqual(len(self.ran), 1)

    def test_records_open_read_only_with_their_name_quoted(self):
        ask = {"id": "duckdb", "do": "run", "what": "Open records", "folder": str(self.home)}
        with self.assertRaisesRegex(ValueError, "no records"):
            self.box.do(ask)
        self.box.records.touch()
        self.box.do(ask)
        self.assertIn("it''s.sqlite' AS company (TYPE sqlite, READ_ONLY)", self.ran[0][0][2])

    def test_the_script_runs_in_the_folder_and_leaves_nothing_behind(self):
        folder, made = self.home / "it's $(id) here", []
        folder.mkdir()
        with mock.patch.object(toolbox.sys, "platform", "darwin"), mock.patch.object(toolbox.subprocess, "run", lambda words, **_: made.append(Path(words[-1]))):
            toolbox.terminal(["pwd"], folder)
        said = subprocess.run([str(made[0])], capture_output=True, text=True, check=True).stdout
        self.assertIn(str(folder), said.splitlines())
        self.assertIn(shlex.join(["pwd"]), said)
        self.assertFalse(made[0].parent.exists())


if __name__ == "__main__":
    unittest.main()
