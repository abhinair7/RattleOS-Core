"""Offline answers must cite current, accessible source material."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from launcher.documents import Documents
from launcher.policy import Policy


class Versions(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.events = []
        self.docs = Documents(Path(folder.name), Policy(True), self.events.append)

    def put(self, text, previous=None):
        data = text.encode()
        return self.docs.add("Spec.txt", BytesIO(data), len(data), previous)["added"]

    def test_replacement_and_deletion(self):
        d = self.docs
        first = self.put("Pump pressure is 20 bar.")
        q = {"text": "pump pressure"}
        old = d.answer(q)
        self.assertIn("20 bar", old["text"])
        citation, = old["sources"]
        self.assertEqual(citation["document"], first)
        d.govern({"id": first, "stays": True, "apps": []})
        newer = self.put("Pump pressure is 30 bar.", first)
        self.assertEqual(d.readable("assistant", False), [])
        self.assertEqual(d.answer(q)["sources"][0]["document"], newer)
        self.assertIn("30 bar", d.answer(q)["text"])
        self.assertNotIn("20 bar", str(d.find(q)))
        with self.assertRaises(ValueError):
            d.source({"passage": citation["passage"]})
        with self.assertRaises(ValueError):
            d.govern({"id": first, "stays": False, "apps": ["assistant"]})
        with self.assertRaises(ValueError):
            self.put("This is a stale replacement.", first)
        self.assertEqual(len(d.view()["rows"]), 2)
        d.remove({"id": newer})
        self.assertFalse(d.answer(q)["sources"])
        self.assertFalse(d.find(q))
        self.assertIn("20 bar", d.source({"document": first, "page": 1})["text"])

    def test_conflicting_sources_are_shown_together(self):
        a = self.put("Pump pressure is 20 bar.")
        b = self.put("Pump pressure is 30 bar.")
        result = self.docs.answer({"text": "pump pressure"})
        self.assertEqual({s["document"] for s in result["sources"]}, {a, b})
        self.assertNotIn("bar", result["text"])
        for s in result["sources"]:
            self.assertIn(s["quote"], self.docs.source({"passage": s["passage"]})["text"])

    def test_unknown_and_duplicate(self):
        d = self.docs
        self.assertFalse(d.answer({"text": "pump"})["sources"])
        doc = self.put("Pump pressure is 20 bar.")
        with self.assertRaises(ValueError):
            self.put("Pump pressure is 20 bar.", doc)
        self.assertFalse(d.answer({"text": "pump delivery cost"})["sources"])
        self.assertTrue(d.find({"text": "pressure"}))
        self.assertFalse(self.events)
