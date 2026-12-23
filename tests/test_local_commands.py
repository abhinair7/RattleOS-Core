"""Keyboard and voice share a local, read-only route for these commands."""
import unittest

from launcher.voice import understand


class Commands(unittest.TestCase):
    def test_documents(self):
        for words in ("Search manuals for SP-007", "Look in the documents for SP-007",
                      "Rattle, search my files for SP-007."):
            a = understand(words, {})
            self.assertEqual((a["kind"], a["app"], a["find"]), ("open", "documents", "sp-007"))

    def test_pair(self):
        for words in ("Open orders beside stock", "Show orders and stock side by side",
                      "Put the orders next to the stock"):
            a = understand(words, {})
            self.assertEqual((a["kind"], a["apps"]), ("pair", ["orders", "stock"]))

    def test_no_chained_changes(self):
        for words in ("Open orders beside orders", "Open stock beside ship order 2",
                      "Search documents for yes", "Do not open orders beside stock",
                      "Open orders beside stock then ship order 2"):
            self.assertIn(understand(words, {}, {"waiting": True})["kind"], ("stop", "more", "help"))
