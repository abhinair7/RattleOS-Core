"""The editable session model and the old README placeholder."""
import unittest
from unittest.mock import patch

import gate
from launcher.bases import ENGINE, ask


class CompanyModel(unittest.TestCase):
    def test_old_example_cannot_start_npx(self):
        with patch.object(gate.subprocess, "Popen") as start:
            with self.assertRaisesRegex(ValueError, "placeholder"):
                gate.tools(["npx", "-y", "some-server"], {})
            start.assert_not_called()

    @unittest.skipUnless(ENGINE.is_file(), "Requires the desktop engine")
    def test_session(self):
        data = dict(events=["stock", "orders"] * 10, depth=2, support=2, query="Review stock",
                    approved="Review stock before confirming delivery.\nReview stock before quoting availability.")
        result = ask("company", data)
        self.assertEqual(result["word"], ["before", 2])
        self.assertEqual(result["next"][0], "stock")
        self.assertGreater(result["hits"], result["baseline"])
        self.assertEqual([i for i, _ in result["sources"]], [1, 2])
        self.assertIsNone(ask("company", dict(data, support=3))["word"])
        self.assertIsNone(ask("company", dict(data, approved=""))["word"])
        with self.assertRaises(ValueError):
            ask("company", dict(data, events=["stock"] * 161))
