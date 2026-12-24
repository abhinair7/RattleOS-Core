"""Folders that are read along: what changes in them, what stays outside, and that nothing in them is ever changed."""

import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from launcher import folders
from launcher.policy import HOST
from tests.test_documents import Case


@unittest.skipUnless(HOST.is_file(), "needs make host")
class Along(Case):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.notes = Path(folder.name).resolve() / "Notes"
        self.notes.mkdir()
        self.write("Oven.md", "The oven tripped at 240 degrees.")
        self.write("Mill/Spindle.md", "The spindle bearing is loud.")

    def write(self, name, text):
        file = self.notes / name
        file.parent.mkdir(exist_ok=True)
        file.write_text(text)
        return file

    def found(self, text):
        self.docs.folders.looked = -folders.REST  # As if a few seconds had passed.
        got = [h["name"] for h in self.docs.find({"text": text})]
        self.docs.folders.busy.join(10)
        return got

    def take(self):
        return self.docs.folders.add(str(self.notes))["folders"][0]

    def test_a_folder_is_read_where_it_is_and_kept_up_with(self):
        before = {f: f.stat().st_mtime_ns for f in self.notes.rglob("*")}
        self.assertEqual((self.take()["files"], self.found("bearing")), (2, ["Spindle.md"]))
        [ident] = [r["id"] for r in self.docs.view()["rows"] if r["name"] == "Spindle.md"]
        # Changed: the same document, with its new words and without the old ones.
        self.write("Mill/Spindle.md", "The spindle got a new belt.")
        self.assertEqual((self.found("belt"), self.found("bearing")), (["Spindle.md"], []))
        self.assertEqual([r["id"] for r in self.docs.view()["rows"] if r["name"] == "Spindle.md"], [ident])
        # New, and gone.
        self.write("Coolant.md", "Coolant is changed every 3 months.")
        self.assertEqual(self.found("coolant"), ["Coolant.md"])
        (self.notes / "Oven.md").unlink()
        self.assertEqual(self.found("oven"), [])
        # Nothing was copied, and nothing in the folder was touched.
        self.assertEqual(list(self.docs.kept.glob("*")) if self.docs.kept.exists() else [], [])
        self.assertEqual({f for f, at in before.items() if f.is_file() and f.stat().st_mtime_ns == at}, set())  # The one that stayed was changed by this test.
        self.assertEqual(sorted(f.name for f in self.notes.rglob("*.md")), ["Coolant.md", "Spindle.md"])
        self.docs.folders.do({"do": "leave", "id": self.docs.view()["folders"][0]["id"]})
        self.assertEqual((self.docs.view()["rows"], self.docs.view()["folders"], self.found("belt")), ([], [], []))
        self.assertEqual(sorted(f.name for f in self.notes.rglob("*.md")), ["Coolant.md", "Spindle.md"])

    def test_what_lies_outside_and_what_programs_keep_stays_unread(self):
        outside = self.notes.parent / "private.md"
        outside.write_text("The salary list is private.")
        (self.notes / "link.md").symlink_to(outside)
        (self.notes / "all").symlink_to(self.notes.parent)
        self.write(".hidden.md", "salary")
        self.write(".git/config.md", "salary")
        self.write("node_modules/read.md", "salary")
        self.write("Photos.photoslibrary/one.md", "salary")
        self.assertEqual((self.take()["files"], self.found("salary")), (2, []))
        # A file that is swapped for a link later isn't opened either.
        [ident] = [r["id"] for r in self.docs.view()["rows"] if r["name"] == "Oven.md"]
        (self.notes / "Oven.md").unlink()
        (self.notes / "Oven.md").symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "isn't where it was"):
            self.docs.original(ident, ".md")
        self.assertEqual((self.found("salary"), self.found("oven")), ([], []))

    def test_a_file_that_cannot_be_read_is_named_with_the_reason(self):
        broken = self.write("Order.pdf", "not a pdf at all")
        seen = self.take()
        self.assertEqual([p["name"] for p in seen["passed"]], ["Order.pdf"])
        self.assertTrue(seen["passed"][0]["why"].endswith("."))
        with patch.object(self.docs, "read", side_effect=AssertionError("read again")):
            self.found("oven")  # What failed isn't tried again until it changes.
        broken.unlink()
        self.found("oven")
        self.assertEqual(self.docs.view()["folders"][0]["passed"], [])

    def test_the_rules_of_a_folder_hold_for_everything_in_it(self):
        ident = self.take()["id"]
        self.assertEqual(self.docs.readable("assistant", True), [])  # It stays on this computer until a person says otherwise.
        self.assertEqual(len(self.docs.readable("assistant", False)), 2)
        self.docs.folders.do({"do": "rule", "id": ident, "apps": [], "stays": True})
        self.write("Coolant.md", "Coolant is changed every 3 months.")
        self.assertEqual(self.found("coolant"), ["Coolant.md"])  # A person finds it.
        self.assertEqual(self.docs.readable("assistant", False), [])  # An assistant doesn't, though the file is new.
        with self.assertRaisesRegex(ValueError, "folder's rules"):  # A file of its own rule would lose it when it goes and comes back.
            self.docs.govern({"id": self.docs.view()["rows"][0]["id"], "apps": ["assistant"], "stays": False})
        with self.assertRaisesRegex(ValueError, "which apps"):
            self.docs.folders.do({"do": "rule", "id": ident, "apps": ["nobody"], "stays": True})

    def test_some_folders_are_refused(self):
        self.take()
        for path, why in ((Path.home(), "everything on this computer"), (Path("/"), "everything on this computer"), (self.docs.home, "its own files"), (self.docs.home.parent, "its own files|everything"),
                          (self.notes / "Mill", "one lies in the other"), (self.notes.parent, "one lies in the other"), (self.notes / "none", "isn't there")):
            with self.subTest(path=str(path)), self.assertRaisesRegex(ValueError, why):
                self.docs.folders.add(str(path))
        with patch.object(folders, "FILES", 1), self.assertRaisesRegex(ValueError, "more than 1 files"):
            folders.files(self.notes, {".md"})
        # A single file of it can't be removed here, since it would be back at the next look.
        with self.assertRaisesRegex(ValueError, "stop reading the folder"):
            self.docs.remove({"id": self.docs.view()["rows"][0]["id"]})

    def test_a_folder_that_is_away_keeps_what_was_read(self):
        self.take()
        away = self.notes.rename(self.notes.parent / "Away")
        self.assertEqual(self.found("oven"), ["Oven.md"])
        self.assertIn("isn't there right now", self.docs.view()["folders"][0]["trouble"])
        away.rename(self.notes)
        self.found("oven")
        self.assertIsNone(self.docs.view()["folders"][0]["trouble"])

    def test_the_folder_comes_from_the_dialog_and_never_from_a_page(self):
        said = lambda code, out="", err="": SimpleNamespace(returncode=code, stdout=out, stderr=err)
        with patch.object(folders.sys, "platform", "darwin"):
            with patch.object(folders.subprocess, "run", return_value=said(1, err="execution error: User canceled. (-128)")):
                self.assertEqual(self.docs.folders.do({"do": "choose", "path": str(self.notes)})["folders"], [])
            with patch.object(folders.subprocess, "run", return_value=said(0, f"{self.notes}/\n")):
                self.assertEqual([f["name"] for f in self.docs.folders.do({"do": "choose"})["folders"]], ["Notes"])

    def test_a_question_right_after_a_change_finds_it(self):
        self.take()
        self.docs.folders.looked = -folders.REST
        self.write("Coolant.md", "Coolant is changed every 3 months.")
        began = time.monotonic()
        self.assertIn("3 months", self.docs.answer({"text": "How often is the coolant changed?"})["near"][0]["quote"])
        self.assertLess(time.monotonic() - began, 2)
