"""Synthetic export failures never print or persist a credential."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from infra import export_guard, kit


class ExportGuard(unittest.TestCase):
    def test_archive_rejects_before_writing(self):
        with tempfile.TemporaryDirectory() as folder, ZipFile(io.BytesIO(), "w") as archive:
            root = Path(folder).resolve()
            source = root / "sample.txt"
            source.write_bytes(b"postgresql://" + b"user:synthetic@db.invalid")
            with self.assertRaisesRegex(ValueError, "Export blocked"):
                export_guard.archive_entry(archive, root, source.name, source)
            source.write_text("ordinary example")
            for name in [".env.local", "keys/client.p12", "../escape", ".aws/config"]:
                with self.assertRaisesRegex(ValueError, "Export blocked"):
                    export_guard.archive_entry(archive, root, name, source)
            link = root / "alias"
            link.symlink_to(source)
            with self.assertRaisesRegex(ValueError, "Export blocked"):
                export_guard.archive_entry(archive, root, link.name, link)
            self.assertEqual(archive.namelist(), [])
            export_guard.archive_entry(archive, root, source.name, source)
            self.assertEqual(archive.read("RattleOS-Core/sample.txt"), source.read_bytes())

    def test_failed_kit_keeps_old_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            source = root / "info.txt"
            source.write_bytes(b"ghp_" + b"a" * 36)
            output = root / "stick"
            old = output / "RattleOS kit/RattleOS.zip"
            old.parent.mkdir(parents=True)
            old.write_bytes(b"previous")
            with patch.object(kit, "ROOT", root), patch.object(kit, "shipped", return_value={source.name: source}):
                with self.assertRaisesRegex(ValueError, "Export blocked"):
                    kit.make(output, app=False)
            self.assertEqual(old.read_bytes(), b"previous")
            self.assertEqual(list(old.parent.iterdir()), [old])

    def test_download_only_repackages_inventory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            with patch.object(kit, "ROOT", root):
                (root / "private-notes.txt").write_text("not part of the application")
                with self.assertRaisesRegex(ValueError, "inventory"):
                    kit.shipped()
                (root / kit.INVENTORY).write_text(json.dumps(["launch.py", kit.CHECKER]))
                self.assertEqual(set(kit.shipped()), {"launch.py", kit.CHECKER})
