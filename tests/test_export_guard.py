"""Synthetic export failures never print or persist a credential."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from apps import mcpdraft
from infra import export_guard, kit


class ExportGuard(unittest.TestCase):
    def test_nested_credentials_stop_before_generation(self):
        sentinel = "synthetic-value"
        values = [{"service": [{"accessToken": sentinel}]}, {"API_KEY": sentinel},
                  {"uri": "mongodb+srv://" + "test:" + sentinel + "@db.example.invalid"},
                  {"header": "Authorization: Bearer " + "x" * 32}]
        with patch.object(mcpdraft.subprocess, "run") as run, patch.object(mcpdraft.tempfile, "TemporaryDirectory") as tmp:
            for value in values:
                with self.subTest(field=next(iter(value))), self.assertRaises(ValueError) as caught:
                    mcpdraft.build(dict(name="get_sample", description="Inventory", data=json.dumps(value)))
                self.assertEqual(str(caught.exception), export_guard.WARNING)
                self.assertNotIn(sentinel, str(caught.exception))
            run.assert_not_called()
            tmp.assert_not_called()

    def test_description_and_escaped_json(self):
        token = "ghp_" + "a" * 36
        for desc, raw in [(token, "{}"), ("Sample", json.dumps([token]).replace("ghp", r"\u0067hp"))]:
            with self.assertRaisesRegex(ValueError, "Export blocked"):
                mcpdraft.build(dict(name="get_sample", description=desc, data=raw))
        export_guard.snapshot("get_stock", "Status", {"token_count": 24, "password_required": True})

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
