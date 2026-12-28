import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from apps import monthly


class Monthly(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for part in ("cur", "new"):
            (self.root / part).mkdir()
        self.raw = b"From: Alex <a@example.com>\nDate: Tue, 1 Dec 2026 12:00:00 +0000\nSubject: Inventory\n\nShort by seven"
        (self.root / "new/a").write_bytes(self.raw)

    def read(self):
        return monthly.collect(self.root, ["a@example.com"], "2026-12")

    def test_month_and_scope(self):
        self.assertEqual(monthly.previous(date(2027, 1, 2)), "2026-12")
        (self.root / "cur/b").write_bytes(self.raw.replace(b"12:00", b"13:00"))
        (self.root / "cur/c").write_bytes(self.raw.replace(b"a@", b"b@").replace(b"seven", b"private"))
        (self.root / "new/d").write_bytes(self.raw.replace(b"Dec", b"Nov").replace(b"seven", b"private"))
        result = self.read()
        self.assertEqual(result["matched"], 2)
        self.assertNotIn("private", str(result))
        path = monthly.publish(result, self.root / "out")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(path.read_text()), result)
        with self.assertRaises(FileExistsError):
            monthly.publish(result, self.root / "out")

    def test_fail_closed(self):
        (self.root / "cur/link").symlink_to(self.root / "new/a")
        (self.root / "new/b").write_bytes(b"From: b@example.com\n" + self.raw)
        (self.root / "new/c").write_bytes(b"Content-Type: text/html\n" + self.raw)
        result = self.read()
        self.assertEqual((result["skipped_files"], result["missing_findings"]), (2, 1))
        with self.assertRaises(ValueError):
            monthly.publish(result, self.root / "out")
        for invalid in ["a@example.com, b@example.com", "a@example.com\nBcc: b@example.com"]:
            with self.assertRaises(ValueError):
                monthly.address(invalid)
