import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ci import verification as collector
from launcher import verification as reports


class VerificationTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.out = root / ".build/evidence"
        for module, key, value in [
            (collector, "OUT", self.out),
            (reports, "PROJECT", root),
        ]:
            override = patch.object(module, key, value)
            override.start()
            self.addCleanup(override.stop)

    def test_separate_reports(self):
        collector.publish("local-checks", {"checks": [{"ok": True}]})
        self.assertIsNone(reports.verification()["native"])
        for status, conclusion, active in [
            ("queued", "", True),
            ("completed", "failure", False),
            ("completed", "success", False),
        ]:
            run = {"status": status, "conclusion": conclusion}
            with patch.object(
                collector.subprocess, "check_output", return_value=json.dumps([run])
            ):
                self.assertEqual(collector.github(), active)
            self.assertEqual(reports.verification()["native"]["run"], run)

    def test_refuse_invalid_reports(self):
        self.out.mkdir(parents=True)
        path = self.out / "native-run.json"
        for bad in ["{", "[]", "{}" + " " * 16384]:
            path.write_text(bad)
            self.assertIsNone(reports.verification()["native"])
        other = self.out / "other.json"
        other.write_text('{"run": {}}')
        path.unlink()
        path.symlink_to(other)
        self.assertIsNone(reports.verification()["native"])
