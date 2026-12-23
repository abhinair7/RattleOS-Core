from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from contextlib import closing

from apps import outline
from launcher.documents import Documents
from launcher.policy import Policy


class Outline(unittest.TestCase):
    def test_subsections_links_cycles_offsets_and_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            docs = Documents(Path(folder), Policy(True), lambda why: None)
            text = ("# 1 Terms\nSee Definitions and section 3.\n## 1.1 Returns\n" +
                    "Return the whole kit. " * 400 + "\n# 2 Definitions\nKit means all parts.\n" +
                    "# 3 Exclusions\nSee section 1 and § 9.\n# 4 Shipping\nOther material.").encode()
            ident = docs.add("manual.md", BytesIO(text), len(text))["added"]
            toc = docs.section({"document": ident})
            self.assertEqual(toc[1]["path"], ["1 Terms", "1.1 Returns"])
            request = {"document": ident, "passage": toc[0]["passage"]}
            result = docs.section(request)
            self.assertEqual(len(result["sections"]), 4)
            self.assertEqual(result["unresolved"], ["9"])
            joined = " ".join(p["text"] for s in result["sections"] for p in s["parts"])
            self.assertEqual(joined.count("whole kit"), 400)
            self.assertNotIn("Other material", str(result))
            with closing(docs.open()) as db:
                self.assertFalse(outline.headings(db, ident, []))
                with self.assertRaises(ValueError):
                    outline.section(db, ident, request["passage"], [])
