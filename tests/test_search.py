"""Local retrieval, literal evidence and the fixed shop manual evaluation."""

import json
from pathlib import Path
import sqlite3
from statistics import median
from time import perf_counter
import unittest

from apps import search

TABLES = """
CREATE TABLE documents(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE pages(document INTEGER NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY(document,page));
"""
CASES = json.loads(Path(__file__).with_name("search_cases.json").read_text())


class Library(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(TABLES + search.SCHEMA)
        self.db.executescript(search.SCHEMA)

    def add(self, ident, name, pages):
        self.db.execute("INSERT INTO documents VALUES(?,?)", (ident, name))
        self.db.executemany("INSERT INTO pages VALUES(?,?,?)",
                            ((ident, page, text) for page, text in enumerate(pages, 1)))
        search.index(self.db, ident)

    def test_only_the_matching_passage_is_returned_by_sqlite(self):
        page = ("⚙ Café sensors and archived returns. " * 180) + "Refunds need approval."
        self.add(1, "Handbook", [page])
        self.add(2, "Import", ["Head " * 250 + "\x00" + page])
        for ident, original in [(1, page), (2, "Head " * 250 + "\x00" + page)]:
            key = self.db.execute("SELECT max(id) FROM passages WHERE document=?", (ident,)).fetchone()[0]
            lengths = []
            def capture(cursor, row):
                lengths.extend(len(v) for v in row if isinstance(v, str))
                return row
            self.db.row_factory = capture
            hit = search.passage(self.db, key, [ident])
            self.db.row_factory = None
            self.assertEqual(original[hit["start"]:hit["end"]], hit["text"])
            self.assertIn("Refunds need approval.", hit["text"])
            if ident == 1:
                self.assertLess(max(lengths), len(original))
            self.assertIsNone(search.passage(self.db, key, []))

    def test_lexical_contenders_count_only_visible_words(self):
        self.add(1, "public", ["shaft pump", "pump bearing inspection", "other words"])
        for method in ("bm25", "likelihood"):
            with self.subTest(method=method):
                before = search.search(self.db, "shaft pump", [1], method=method)
                self.assertEqual([p["page"] for p in before], [1, 2])
                self.assertFalse(search.search(self.db, "shaft", [], method=method))
                self.assertFalse(search.search(self.db, "unknown", [1], method=method))
                self.add(2, "hidden", ["shaft shaft"] * 100)
                self.assertEqual(before, search.search(self.db, "shaft pump", [1], method=method))
                search.forget(self.db, 2)
                self.db.execute("DELETE FROM pages WHERE document=2")
                self.db.execute("DELETE FROM documents WHERE id=2")

    def test_visibility(self):
        self.db.row_factory = sqlite3.Row
        self.add(1, "public", ["Rotate the pump collar left.", "Replace the pump collar after service.",
                               "Rotate the pump coupling after service."])
        query = "rotate pump collar"
        expected = search.search(self.db, query, [1])
        self.assertEqual(len(expected), 3)
        self.add(2, "private", ["PUMP COLLAR\nRotate pump collar every month."] + ["Rotate pump"] * 70)
        self.assertEqual(search.search(self.db, query, [1]), expected)
        self.assertEqual(search.search(self.db, query, [1], limit=1), expected[:1])
        self.assertEqual(search.search(self.db, query, []), [])
        self.assertEqual(search.search(self.db, query, [1], limit=0), [])
        hidden = search.search(self.db, query, [2])[0]
        self.assertIsNone(search.passage(self.db, hidden["passage"], [1]))
        self.assertIsNone(search.passage(self.db, hidden["passage"], []))

    def test_forget_and_reindex_in_the_callers_transaction(self):
        self.add(1, "old", ["SECRET\nManufacture zephyrglass here."])
        self.add(2, "safe", ["Brass fittings"])
        old = search.search(self.db, "zephyrglass", [1])[0]["passage"]
        self.db.commit()
        self.db.execute("UPDATE pages SET text='new wording' WHERE document=1")
        search.index(self.db, 1)
        self.assertIsNone(search.passage(self.db, old, [1]))
        self.assertFalse(search.search(self.db, "zephyrglass", [1]))
        self.assertTrue(search.search(self.db, "wording", [1]))
        self.db.rollback()
        self.assertTrue(search.passage(self.db, old, [1]))
        search.forget(self.db, 1)
        self.assertTrue(self.db.in_transaction)
        self.assertFalse(search.search(self.db, "zephyrglass", [1]))
        self.assertIsNone(search.passage(self.db, old, [1]))
        self.assertTrue(search.search(self.db, "brass", [2]))
        self.assertFalse(self.db.execute("SELECT rowid FROM passage_words WHERE passage_words MATCH 'secret'").fetchall())
        self.assertEqual(self.db.execute("SELECT count(*) FROM passage_words").fetchone()[0], 1)
        self.db.rollback()
        self.assertTrue(search.passage(self.db, old, [1]))

    def test_offsets_and_headings(self):
        row = "spigot | " + " ".join(f"slot{i}" for i in range(235)) + "| 高"
        text = "  # Rotor trimming\r\n\r\n" + " 🛠 Check each slot, then measure it. " * 80
        text += "\n\n" + row + "\n\n# Bearings\nGrease the thrust race."
        self.add(3, "shop", [text])
        items = [search.passage(self.db, i, [3]) for i, in self.db.execute("SELECT id FROM passages ORDER BY start")]
        self.assertGreaterEqual(len(items), 5)
        last = 0
        for item in items:
            self.assertFalse(text[last:item["start"]].strip())
            last = item["end"]
            self.assertEqual(text[item["start"]:last], item["text"])
            self.assertTrue(last == len(text) or text[last].isspace())
            self.assertIsInstance(item["score"], float)
            if item["heading"] == "# Rotor trimming" and "spigot" not in item["text"]:
                self.assertTrue(80 <= len(item["text"].split()) <= 220)
        self.assertEqual(last, len(text))
        hit = search.search(self.db, "rotor spigot", [3])[0]
        self.assertIn(row, hit["text"])
        self.assertEqual(hit["heading"], "# Rotor trimming")
        self.assertEqual(search.passage(self.db, hit["passage"], [3]), dict(hit, score=0.0))
        self.assertEqual(items[-1]["heading"], "# Bearings")

    def test_hostile_query_is_data(self):
        self.add(1, "tools", ["Wrench and driver"])
        for query in ['"', '") OR 1=1; DROP TABLE pages;--', 'NEAR("wrench"*,', 'NOT -title:foo',
                      'wrench\0"OR', "🧰", "\ud800", " !? ", " ", "a " * 4000, " ".join(map(str, range(2000)))]:
            self.assertIsInstance(search.search(self.db, query, [1]), list)
        self.assertEqual(search.search(self.db, "spanner*", [1]), [])
        self.assertEqual(search.search(self.db, "wren*", [1]), [])
        self.assertTrue(search.search(self.db, '"wrench"', [1]))

    def test_one_content_word_is_enough_but_ranks_below_both(self):
        self.add(1, "shipping", ["Close the lid.", "Close the open order.", "Close the gate."])
        hits = search.search(self.db, "close gate", [1])
        self.assertEqual([p["page"] for p in hits], [3, 1, 2])
        self.assertGreater(hits[0]["score"], hits[1]["score"])
        self.assertTrue(search.search(self.db, "gate maintenance schedule", [1]))
        for query in ("who is the CEO", "how many of these are there", "please show me the"):
            self.assertEqual(search.search(self.db, query, [1]), [])

    def test_pdf_sections_wraps_and_scan(self):
        contract = ("4 Delivery terms\nFor each full week of delay, Meridian may\ndeduct 1.5% of the order value."
                    "\n7 Ending the agreement\nEither party may give written notice."
                    "\n8 Warranty\nOrion repairs or replaces a defective unit\nfor 24 months after delivery.")
        certificate = ("Certificate of conformity\nHeat number K7741.\nProperty Required Measured\n"
                       "Tensile strength 895 MPa 957 MPa\nYield strength 828 MPa 881 MPa\n"
                       "The bars were annealed at 705 °C for two hours.")
        self.add(1, "contract", [contract])
        self.add(2, "scan", [certificate])
        self.add(3, "test", ["Reject if bearing temperature exceeds 65 °C."])
        for query, heading, evidence in [
            ("late delivery penalty", "4 Delivery terms", "may\ndeduct 1.5%"),
            ("notice to end the agreement", "7 Ending the agreement", "written notice"),
            ("warranty period", "8 Warranty", "24 months"),
            ("annealing temperature", "Certificate of conformity", "705 °C"),
            ("heat K7741 tensile strength", "Certificate of conformity", "957 MPa"),
        ]:
            with self.subTest(query=query):
                hit = search.search(self.db, query, [1, 2, 3])[0]
                self.assertEqual(hit["heading"], heading)
                self.assertIn(evidence, hit["text"])

    def test_related_words_are_secondary_and_visible_only(self):
        self.add(1, "terms", ["Delay deductions apply.", "Late orders."])
        # A related word is worth less than the word itself. Both halves of the question in other words are worth more than one half.
        self.assertEqual([p["page"] for p in search.search(self.db, "late", [1])], [2, 1])
        expected = search.search(self.db, "late penalty", [1])
        self.assertEqual([p["page"] for p in expected], [1, 2])
        self.add(2, "private", ["Late penalty.", "Delay deductions apply."] * 50)
        self.assertEqual(search.search(self.db, "late penalty", [1]), expected)
        self.assertEqual(search.search(self.db, "late penalty", [1, 2])[0]["document"], 2)

    def test_endings_and_hyphenated_line_wrap(self):
        self.add(1, "process", ["Annealed in air.", "Operators stopped the press.",
                                "Coatings were applied.", "Inspect the insu-\nlation."])
        for page, forms in enumerate([("anneal", "annealed", "annealing"), ("stop", "stopping"),
                                      ("apply", "applies", "applying"), ("insulation",)], 1):
            for query in forms:
                self.assertEqual(search.search(self.db, query, [1])[0]["page"], page, query)

    def test_codes_endings_and_stuffing(self):
        self.add(1, "fasteners", [
            "Bolt torque, zinc plate, washer, collar. SP-070 is the short bolt.",
            "SP-007 clamp bolt. Use the clean socket.",
            "SP-007 bolt torque zinc plate washer collar " * 30,
            "AMS 4928 is specified for Ti-6Al-4V blocks.",
            "M6x1.0 gauges are stored in the tool crib.",
            "M6x10 long screw with thread lock."])
        for query, page in [("SP007 bolt torque zinc plate", 2), ("sp-070", 1), ("AMS4928", 4),
                            ("Ti-6Al-4V", 4), ("Gauge", 5), ("M6x1.0", 5), ("M6x10", 6)]:
            self.assertEqual(search.search(self.db, query, [1])[0]["page"], page, query)
        self.assertFalse(search.search(self.db, "SP-077 bolt torque", [1]))

    def test_exact_code_beats_any_number_of_descriptive_words(self):
        self.add(1, "manual", ["Clamp bolt torque zinc plate washer collar pressure safety manual.",
                               "Use ZX-404."])
        query = "ZX404 clamp bolt torque zinc plate washer collar pressure safety manual"
        hits = search.search(self.db, query, [1])
        self.assertEqual([p["page"] for p in hits], [2, 1])
        self.assertGreater(hits[0]["score"], hits[1]["score"])

    def test_revisions(self):
        text = ("3 Housing screws\nFit eight screws. Tighten in two passes using a star pattern."
                "\nScrew First pass Final torque\nHousing M4 1.2 N·m 2.0 N·m\nBearing cap M3 0.5 N·m 1.1 N·m"
                "\n4 Curing\nLeave for 12 hours before any vibration test.")
        self.add(1, "revision C", [text])
        self.add(2, "revision D", [text.replace("2.0", "2.4").replace("12 hours", "24 hours")])
        for query, values in [("torque for the housing screws", ("2.0 N·m", "2.4 N·m")),
                              ("bearing cap final torque", ("1.1 N·m", "1.1 N·m")),
                              ("how long to cure before vibration", ("12 hours", "24 hours"))]:
            hits = search.search(self.db, query, [1, 2])
            self.assertEqual({h["document"] for h in hits[:2]}, {1, 2})
            for hit in hits[:2]:
                self.assertIn(values[hit["document"] - 1], hit["text"])

    def test_a_unit_answers_the_question_for_a_quantity(self):
        self.add(1, "oven", ["The oven door is checked by the operator.", "Set the oven to 180 °C.", "The oven runs for 4 hours.", "A new oven costs $12,400.",
                             "The oven has 3 shelves.", "Oven 6 stands next to the press."])
        for query, page in (("how hot is the oven", 2), ("how long does the oven run", 3), ("oven price", 4), ("how much is an oven", 4)):
            self.assertEqual(search.search(self.db, query, [1])[0]["page"], page, query)

    def test_a_document_is_known_by_its_beginning(self):
        self.add(1, "pump", ["Changing the pump seal\nClose the valve and drain the line.", "Put the cover back and note the date."])
        self.add(2, "valve", ["Setting the relief valve\nTurn the screw until it opens at the pressure on the plate.", "Afterwards look at the pump: its seal must not drip, or the pump has to be stopped and the seal changed."])
        self.assertEqual(search.search(self.db, "changing pump seal", [1, 2])[0]["document"], 1)

    def test_only_exact_copies_merge(self):
        base = ("Check the pump on the bench with the cover in place and record both readings. "
                "A-17 2 mA, B-18 3 mA, 2026-04-05.")
        variants = [base, base.replace("mA", "MA"), base.replace("04-05", "05-04"),
                    base.replace("A-17", "A17"), base.replace("2 mA, B-18 3", "3 mA, B-18 2"),
                    base.replace("2 mA", "-2 mA"), base.replace("2 mA", "2.0 mA")]
        self.add(1, "copies", variants + variants)
        hits = search.search(self.db, "pump bench", [1], limit=20)
        self.assertCountEqual([h["text"] for h in hits], variants)

    def test_latency(self):
        template = ("Pump service for station {}. Check the inlet filter and record the differential pressure. "
                    "Remove the cover to inspect the drive belt. Replace the guards and drain the drip tray. "
                    "Return the tools to the cabinet and write the time in the log. ")
        self.add(1, "stations", [(template.format(i) + CASES["documents"][i % 14][2][i % 3]) for i in range(2000)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM passages").fetchone()[0], 2000)
        times = []
        for _ in range(11):
            start = perf_counter()
            hits = search.search(self.db, "pump service inlet filter", [1])
            times.append(1000 * (perf_counter() - start))
            self.assertEqual(len(hits), 6)
        print(f"2,000 passages, common query median {median(times):.2f} ms")
        self.assertLess(median(times), 50)

    def measure(self, split, floors):
        visible = []
        for ident, name, pages in CASES["documents"]:
            self.add(ident, name, pages)
            visible.append(ident)
        ranks, misses = [], []
        for query, ident, page, *evidence in CASES[split]:
            required = evidence[0] if evidence else ""
            if split.startswith("field_"):
                self.assertTrue(required)
                source = self.db.execute("SELECT text FROM pages WHERE document=? AND page=?", (ident, page))
                self.assertIn(required, source.fetchone()[0], query)
            hits = search.search(self.db, query, visible, limit=100)
            rank = next((i for i, p in enumerate(hits, 1)
                         if (p["document"], p["page"]) == (ident, page) and required in p["text"]), 0)
            ranks.append(rank)
            if rank != 1:
                misses.append((query, rank))
        negatives = CASES.get(split + "_negative", [])
        empty, caught = 0, 0
        for query, answer in negatives:
            hits = search.search(self.db, query, visible)
            if not hits:
                empty += 1
                continue
            claim = answer.rstrip(".") + f' [{hits[0]["passage"]}].'
            if search.check(claim, hits)["sentences"][0]["state"] == "missing":
                caught += 1
            else:
                misses.append((query, "not flagged"))
        scores = [ranks.count(1) / len(ranks), sum(1 <= r <= 5 for r in ranks) / len(ranks),
                  sum(1 / r for r in ranks if r) / len(ranks)]
        print(f"{split} ({len(ranks)} positive) "
              f"R@1 {scores[0]:.3f}, R@5 {scores[1]:.3f}, MRR {scores[2]:.3f}")
        if negatives:
            scores.append((empty + caught) / len(negatives))
            print(f"empty or flagged {scores[3]:.3f} ({empty} empty, {caught} flagged)")
        print("Misses (0 = not returned)", misses)
        for score, floor in zip(scores, floors):
            self.assertGreaterEqual(score, floor)

    def test_tuning(self):
        self.measure("tuning", (.85, .90, .88, .85))

    def test_holdout(self):
        self.measure("holdout", (.75, .80, .77, .75))

    def test_field_tuning(self):
        self.assertEqual(len(CASES["field_tuning"]), 20)
        self.measure("field_tuning", (.55, .75))

    def test_field_holdout(self):
        self.assertEqual(len(CASES["field_holdout"]), 20)
        self.measure("field_holdout", (.25, .50))


class Citations(unittest.TestCase):
    evidence = [
        dict(passage=12, heading="SP-007", text="Torque 12 N·m. Gap 0.5 mm. Speed 1,200 rpm. Mark HOLD FOR REVIEW."),
        dict(passage=14, text="Valid 2026-03-09. Store at 2–8 °C. Set 4 mm to 6 mm. Proof on March 19, 2026."),
        dict(passage=15, text="Use Ti-6Al-4V per AMS 4928. Inspect the M6x1.0 and M6x0.75 gauges."),
    ]

    def states(self, text):
        return [s["state"] for s in search.check(text, self.evidence)["sentences"]]

    def test_citations_are_local(self):
        result = search.check("Check SP-007 at 12 Nm [12]. It needs 15 Nm [12][99]. "
                              "Inspect it [99]. Then wait 4 days. Use 12 Nm [14].", self.evidence)
        self.assertEqual(result["unknown"], [99])
        lines = result["sentences"]
        self.assertEqual([s["state"] for s in lines], ["found", "missing", "plain", "uncited", "missing"])
        self.assertEqual(lines[1]["text"], "It needs 15 Nm [12][99].")
        self.assertEqual(lines[1]["cited"], [12, 99])
        self.assertIn("15 Nm", lines[1]["why"])
        self.assertEqual(self.states("12 Nm [42]. Ask for help [1]."), ["missing", "plain"])

    def test_lists_dates_ranges_and_multiple_sources(self):
        self.assertEqual(self.states("1. Check the housing.\n2) Set .5 mm and 1200 rpm. [12]\n"
                                     "(3) On 9 Mar. 2026 use 12 Nm [12] [14].\n"
                                     "Store at 2 to 8°C [14]. 4-6 mm [14]. 2026-03-19 [14]."),
                         ["plain"] + ["found"] * 5)
        self.assertEqual(self.states("9th March 2026 [14]. March 9, 2025 [14]. 2–9 °C [14]."),
                         ["found", "missing", "missing"])
        self.assertEqual(self.states("Use 2–6 mm [14]."), ["missing"])

    def test_part_codes_quotes_and_units(self):
        for fact in ["SP-007", "12 Nm", "“HOLD FOR REVIEW”", "'HOLD FOR REVIEW'", '"12 Nm"', "rpm"]:
            self.assertEqual(self.states(f"{fact} [12]."), ["found"], fact)
        self.assertEqual(self.states("Ti-6Al-4V AMS4928 M6x1.0 [15]."), ["found"])
        for fact in ["SP-07", "Ti-6Al-5V", "AMS 4927", "M6x1.5", "12 mm", "120 rpm",
                     "1,200 Nm", "2 Nm", "0.5 kg", "“RELEASE”", "kHz"]:
            result = search.check(f"{fact} [12] [15].", self.evidence)["sentences"][0]
            self.assertEqual(result["state"], "missing", fact)
            self.assertIn(fact, result["why"])

    def test_literal_only(self):
        self.assertEqual(self.states("Do not use 12 Nm [12]. The fan takes 12 Nm [12]."), ["found", "found"])
        self.assertEqual(self.states("Check the fan. [12]"), ["plain"])
        self.assertEqual(self.states("“HOLD FOR REVIEW”. SP-007. 0.5 mm. 2026-03-09."), ["uncited"] * 4)

    def test_quoted_sentences_and_signed_ranges(self):
        sources = [dict(passage=1, text="Unsafe. No chips. No dust. Store at -8 to -2 °C. Count 12.")]
        result = search.check('1. “No chips. No dust.” [1]. "safe" [1]. −8–−2°C [1]. 12. [1]', sources)
        self.assertEqual([s["state"] for s in result["sentences"]], ["found", "missing", "found", "found"])


if __name__ == "__main__":
    unittest.main()
