"""A failed server must explain startup failure without weakening its isolation."""
import sys
import unittest

from launcher.connections import Session


class SessionErrors(unittest.TestCase):
    def test_silent_startup_failure_reports_exit_status(self):
        with self.assertRaisesRegex(RuntimeError, "exited with status 71"):
            with Session([sys.executable, "-c", "import sys; sys.exit(71)"], seconds=5):
                self.fail("A server that did not initialize was admitted")

    def test_diagnostic_reports_stderr_without_admitting_server(self):
        with self.assertRaisesRegex(RuntimeError, "isolated test startup failure"):
            with Session([sys.executable, "-c", "import sys; print('isolated test startup failure', file=sys.stderr); sys.exit(1)"], seconds=5):
                self.fail("A server that did not initialize was admitted")
