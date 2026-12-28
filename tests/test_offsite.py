"""Copies in another place: encrypted, fetched back before they count, and restored on a computer that has only the recovery key."""

import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from apps import business, store
from infra import install, vault
from launcher.offsite import Offsite

TOOLS = os.environ.get("RATTLEOS_TEST_TOOLS")


class Address(unittest.TestCase):
    def test_addresses_that_could_do_something_else_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            place = Offsite(Path(folder) / "company/company.sqlite", folder)
            (Path(folder) / "company/in").mkdir(parents=True)
            for kind, said in (("sftp", "-oProxyCommand=x:/a"), ("sftp", "host"), ("rest", "http://a/b"), ("rest", "https://me:" + "secret@a/b"), ("s3", "a"), ("folder", "/no/such"), ("folder", f"{folder}/company/in"), ("folder", "."), ("x", "a"), ("s3", "")):
                with self.subTest(said), self.assertRaises(ValueError):
                    place.address({"kind": kind, "address": said})
            self.assertEqual(place.address({"kind": "sftp", "address": "me@nas:/copies"}), ("sftp", "me@nas:/copies"))

    def test_a_changed_download_is_refused(self):
        with tempfile.TemporaryDirectory() as folder, patch("urllib.request.urlopen") as web:
            web.return_value.__enter__.return_value.read.return_value = b"something else"
            with self.assertRaisesRegex(RuntimeError, "thrown away|isn't available"):
                install.install(folder, "restic")
            self.assertFalse(install.installed(folder, "restic"))


@unittest.skipUnless(TOOLS and install.installed(TOOLS, "restic"), "needs restic: set RATTLEOS_TEST_TOOLS")
class Real(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base, self.keys = Path(folder.name), {}
        for name, work in (("put", self.keys.__setitem__), ("get", self.keys.__getitem__)):
            patcher = patch.object(vault, name, work)
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.base / "drive").mkdir()

    def computer(self, name):
        (self.base / name).mkdir()
        return Offsite(self.base / name / "company.sqlite", TOOLS)

    def test_a_lost_computer_comes_back_with_the_recovery_key(self):
        one = self.computer("one")
        business.start(one.records, "Orion", sample=False)
        business.run(one.records, "add_customer", {"name": "Ada Secret"})
        there = {"do": "set", "kind": "folder", "address": str(self.base / "drive")}
        key = one.do(there)["recovery"]
        store.backup(one.records)
        said = one.do({"do": "copy"})
        self.assertTrue(said["place"]["checked"] and said["place"]["same"])
        held = b"".join(p.read_bytes() for p in (self.base / "drive").rglob("*") if p.is_file())
        self.assertNotIn(b"Ada Secret", held)
        self.assertNotIn(key.encode(), held + one.file.read_bytes())

        two = self.computer("two")
        for wrong in ({}, {"recovery": "WRONG"}):
            with self.assertRaisesRegex(ValueError, "recovery key"):
                two.do({**there, **wrong})
        self.assertNotIn("recovery", two.do({**there, "recovery": key.lower()}))
        copy, = two.do({"do": "list"})["copies"]
        two.do({"do": "restore", "id": copy["id"]})
        self.assertEqual([c["name"] for c in business.run(two.records, "customers", {})], ["Ada Secret"])

    def test_a_copy_that_is_not_clean_is_sent_and_labelled(self):
        """Nothing in the other place is ever replaced, so sending it loses nothing, and the clean one there stays."""
        one = self.computer("one")
        business.start(one.records, "Orion", sample=True)
        one.do({"do": "set", "kind": "folder", "address": str(self.base / "drive")})
        store.backup(one.records)
        one.due()
        with sqlite3.connect(one.records) as db:
            db.execute("UPDATE customers SET name='x' || id")
        db.close()
        time.sleep(1.1)  # Copies are named by the second.
        store.backup(one.records)
        one.due()
        self.assertEqual([c["odd"] for c in one.do({"do": "list"})["copies"]], [True, False])

    def test_a_damaged_copy_is_noticed_and_shown(self):
        one = self.computer("one")
        business.start(one.records, "Orion", sample=False)
        one.do({"do": "set", "kind": "folder", "address": str(self.base / "drive")})
        store.backup(one.records)
        with patch.object(one, "fetch", lambda place, ident, target: target.write_bytes(b"other")):
            one.due()
        self.assertIn("isn't the one", one.trouble)
        self.assertIsNone(one.view()["place"]["checked"])
        one.due()
        self.assertIsNone(one.trouble)


if __name__ == "__main__":
    unittest.main()
