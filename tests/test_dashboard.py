"""Keep the read-only inspector aligned with the kernel source."""

import html
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DashboardTest(unittest.TestCase):
    def test_rattle_contract_matches_kernel(self):
        page = (ROOT / "launcher/preview.html").read_text()
        gate = (ROOT / "kernel/sys_gate.rt").read_text()
        shown = re.search(r'<code id="contract">(.*?)</code>', page, re.S)
        self.assertIsNotNone(shown)
        source = re.search(r"#\[total\]\npub fn sys_mcp_call\(.*?\n\}", gate, re.S)
        self.assertIsNotNone(source)
        self.assertEqual(html.unescape(shown.group(1)), source.group(0))
