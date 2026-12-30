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

    def test_missing_sender_blocks_scheduled_output(self):
        (self.root / "cur/b").write_bytes(self.raw.replace(b"a@", b"b@").replace(b"Dec", b"Nov"))
        result = monthly.collect(self.root, ["a@example.com", "b@example.com"], "2026-12")
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["missing_senders"], ["b@example.com"])
        with self.assertRaisesRegex(ValueError, "missing senders"):
            monthly.publish(result, self.root / "out")
        self.assertFalse((self.root / "out" / "2026-12.json").exists())

    def test_saved_messages_are_bounded_and_ignore_attachments(self):
        from base64 import b64encode
        from email.message import EmailMessage
        from apps.mailreport import report

        message = EmailMessage()
        message["From"] = "Analyst <b@example.com>"
        message["Date"] = "Tue, 1 Dec 2026 23:00:00 -0800"
        message["Subject"] = "Quality, December"
        message.set_content('Café check, sample "A"\nTwo units delayed.')
        message.add_alternative("<b>Hidden HTML</b>", subtype="html")
        message.add_attachment("Hidden attachment", filename="private.txt")
        files = [b64encode(raw).decode() for raw in (self.raw, message.as_bytes(), self.raw)]
        data = monthly.import_messages({"messages": files})
        self.assertNotIn("Hidden", data["csv"])
        result = report(dict(data, month="2026-12", senders=["b@example.com", "a@example.com"]))
        self.assertEqual((result["matched"], result["duplicates"], result["missing_senders"]), (2, 1, []))
        finding = result["groups"][1]["messages"][0]
        self.assertIn("Café check", finding["findings"])
        self.assertEqual(finding["subject"], "Quality, December")
        self.assertEqual(finding["row"], 3)
        for bad in ([], [None], ["abc*"], files * 34, files + [b64encode(b"no headers").decode()],
                    [b64encode(b"From: other@example.com\n" + self.raw).decode()], ["a" * 1333337]):
            with self.subTest(length=len(bad)), self.assertRaises(ValueError):
                monthly.import_messages({"messages": bad})
        with self.assertRaises(ValueError):
            monthly.import_messages({"messages": files, "path": str(self.root)})
