"""A prebuilt program is used only if it is intact and from these sources."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import launch


class PrebuiltTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.shipped = self.root / "prebuilt/test-cpu/policy-host"
        self.shipped.parent.mkdir(parents=True)
        self.shipped.write_text("program")
        self.installed = self.root / ".build/host/policy-host"
        for name, value in [
            ("ROOT", self.root),
            ("PREBUILT", self.root / "prebuilt"),
            ("PLATFORM", "test-cpu"),
            ("sources_digest", lambda: "now"),
        ]:
            p = patch.object(launch, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.manifest(sources="now")

    def manifest(self, sources):
        programs = {"policy-host": launch.digest(self.shipped)}
        (self.root / "prebuilt/manifest.json").write_text(
            json.dumps({"sources": sources, "platforms": {"test-cpu": programs}})
        )

    def test_installs_a_match(self):
        self.assertTrue(launch.install_prebuilt())
        self.assertEqual(self.installed.read_text(), "program")
        self.assertTrue(self.installed.stat().st_mode & 0o100)
        self.assertEqual([p.name for p in self.installed.parent.iterdir()], ["policy-host"])

    def test_refuses_stale_damaged_and_foreign(self):
        self.manifest(sources="before")
        self.assertFalse(launch.install_prebuilt())
        self.manifest(sources="now")
        with patch.object(launch, "PLATFORM", "other-cpu"):
            self.assertFalse(launch.install_prebuilt())
        self.shipped.write_text("tampered")
        self.assertFalse(launch.install_prebuilt())
        self.assertFalse(self.installed.exists())

    def test_says_what_is_missing(self):
        self.manifest(sources="before")
        with patch.object(launch.sys, "argv", ["launch.py"]), patch.object(
            launch, "has_rust", return_value=None
        ), patch.object(launch.os, "chdir"), self.assertRaisesRegex(SystemExit, "needs Rust"):
            launch.main()
