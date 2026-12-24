"""Recordings, photos and notes among the documents, and summaries that rest on what was said. No model and no Mac program runs here."""

from contextlib import closing
import time
from unittest.mock import patch

from apps import library
from launcher import documents, placement
from launcher.policy import HOST
from launcher.recordings import pasted
from tests.test_documents import Case
import unittest

SAID = "Next, the titanium. Calder raised the price by 6 percent. We order 200 bars from Norrholm today. Karen calls Kestrel by Wednesday."


def program(tool, what, place, *more, limit=600, each=None):
    """What the two Mac programs would print for a recording of 20 seconds, a film and a photo of gears."""
    words, at = [], 0
    for word in SAID.split(" "):
        words.append([at, at + len(word), len(words) * 0.5, len(words) * 0.5 + 0.4])
        at += len(word) + 1
    film = str(place).endswith(".mp4")
    return {"about": [{"seconds": 20.0, "made": "2026-12-14", "sound": True, "wide": 640 if film else 0, "high": 360, "languages": ["en-US"]}],
            "speech": [{"text": SAID, "from": 0.0, "to": 11.4, "words": words}], "screen": [{"at": 4, "text": "Titanium", "looks": [["metal", 0.9]]}],
            "loud": [{"loud": [0.5, 1.0]}], "frame": [{"image": "AAAA"}], "page": [{"image": "BBBB"}],
            "text": [{"page": 1, "text": "", "places": [], "looks": ["gears", "machine"], "made": "", "small": "CCCC"}]}[what]


@unittest.skipUnless(HOST.is_file(), "needs make host")
class Programs(Case):
    def setUp(self):
        super().setUp()
        for target, name, value in ((documents, "program", program), (documents.sys, "platform", "darwin")):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def row(self, ident):
        return next(r for r in self.docs.view()["rows"] if r["id"] == ident)


class Beside(Programs):
    def test_a_recording_is_found_by_what_was_said_and_when(self):
        ident = self.add("Monday.m4a", b"sound")
        self.assertEqual([self.row(ident)[k] for k in ("what", "seconds", "spoken", "made")], ["sound", 20.0, 1, "2026-12-14"])
        [hit] = self.docs.find({"text": "Norrholm bars"})
        self.assertEqual((hit["what"], hit["at"] <= 6 <= hit["to"]), ("sound", True))
        whole = self.docs.recording({"id": ident})
        # The day it was made says which Wednesday is meant.
        self.assertIn("2026-12-16", [t["day"] for t in whole["todo"]])
        self.assertEqual((whole["film"], whole["loud"], len(whole["spoken"])), (False, [0.5, 1.0], 1))
        file, kind = self.docs.player.file(whole["play"])
        self.assertEqual((file.read_bytes(), kind), (b"sound", "audio/mp4"))
        self.docs.remove({"id": ident})
        self.assertIsNone(self.docs.player.file(whole["play"]))
        with self.assertRaisesRegex(ValueError, "isn't here"):
            self.docs.recording({"id": ident})

    def test_a_film_is_found_by_what_it_shows(self):
        ident = self.add("Titanium.mp4", b"film")
        got = self.docs.recording({"id": ident})
        self.assertEqual((got["film"], [(s["at"], s["to"]) for s in got["shown"]]), (True, [(4, 20.0)]))
        self.assertIn(("film", 4), [(h["what"], h["at"]) for h in self.docs.find({"text": "metal"})])
        self.assertEqual(self.docs.smalls({"ids": [ident]}), {ident: "AAAA"})

    def test_a_photo_is_found_by_what_it_shows_and_by_its_caption(self):
        ident = self.add("IMG_1.jpg", b"photo")
        self.assertEqual([h["document"] for h in self.docs.find({"text": "gears"})], [ident])
        self.docs.caption({"id": ident, "text": "The worn pinion of mill 2"})
        self.assertEqual([h["document"] for h in self.docs.find({"text": "pinion"})], [ident])
        self.assertEqual([h["document"] for h in self.docs.find({"text": "gears"})], [ident])
        self.docs.caption({"id": ident, "text": ""})
        self.assertEqual(self.docs.find({"text": "pinion"}), [])
        self.assertEqual(self.row(ident)["looks"], ["gears", "machine"])

    def test_a_note_is_written_changed_and_kept_apart_from_files(self):
        ident = self.docs.note({"text": "Oven 1 needs a new seal.\nAsk Daniel."})["added"]
        self.assertEqual([self.row(ident)[k] for k in ("name", "what")], ["Oven 1 needs a new seal.", "note"])
        self.docs.note({"id": ident, "name": "Oven", "text": "The seal is ordered."})
        self.assertEqual((self.row(ident)["name"], [h["document"] for h in self.docs.find({"text": "ordered"})], self.docs.find({"text": "Daniel"})), ("Oven", [ident], []))
        with self.assertRaisesRegex(ValueError, "already here, as Oven"):
            self.docs.note({"text": "The seal is ordered."})
        file = self.add("alloy.txt")
        for bad, why in (({"id": file, "text": "x"}, "written here"), ({"text": " "}, "first"), ({"text": "x", "link": "javascript:1"}, "https")):
            with self.assertRaisesRegex(ValueError, why):
                self.docs.note(bad)

    def test_a_copied_transcript_keeps_its_times(self):
        text = "0:00\nWelcome to the workshop.\n0:07\nFirst, pull the plug.\n0:15\nThen open the door.\n1:02:03\nThat was all."
        ident = self.docs.note({"name": "Blade", "text": text, "link": "https://example.com/watch?v=1"})["added"]
        got = self.docs.recording({"id": ident})
        self.assertEqual((got["play"], got["link"], got["seconds"] > 3723), ("", "https://example.com/watch?v=1", True))
        self.assertEqual([h["at"] for h in self.docs.find({"text": "plug"})], [7])
        self.assertEqual([p["from"] for p in pasted("[0:01] a\n[0:05] b\n[0:09] c\n[0:12] d")], [1, 5, 9, 12])
        for other in ("8:00\nStart\n12:00\nLunch\n9:00\nx\n10:00\ny", "Call at 9:30\nand at 10:15", "8:30 first shift\n14:30 second\n22:30 third\n23:00 night"):
            self.assertEqual(pasted(other), [], other)


class Summed(Programs):
    def wait(self, ident, done):
        for _ in range(200):
            got = self.desk.summaries.view({"id": ident})
            if done(got):
                return got
            time.sleep(0.02)
        self.fail(got)

    def test_a_point_that_nobody_said_gives_way_to_the_text(self):
        ident, asked = self.add("Monday.m4a", b"sound"), []

        def ask(app, chosen, request, *_):
            asked.append((app, chosen["id"], request["messages"][0]["content"]))
            return "- Calder raised the price by 6%.\n- 300 bars are ordered from Norrholm.\n- Boeing is angry."
        with patch.object(self.desk.meter, "ask", ask):
            self.desk.summaries.start({"id": ident})
            got = self.wait(ident, lambda v: v["points"])
        self.assertEqual([(p["text"], p["own"]) for p in got["points"]], [("Calder raised the price by 6%.", False), ("We order 200 bars from Norrholm today.", True)])
        self.assertEqual((got["stopped"], got["running"], asked[0][:2]), (2, None, ("documents", "here")))
        self.assertIn(SAID, asked[0][2])
        self.assertEqual([round(p["places"][0]["at"], 1) for p in got["points"]], [1.5, 5.0])

    def test_a_caption_is_written_by_a_model_that_sees(self):
        ident = self.add("IMG_1.jpg", b"photo")
        with patch.object(placement, "held", list), self.assertRaisesRegex(ValueError, "look at pictures"):
            self.desk.summaries.start({"id": ident})
        with patch.object(placement, "held", lambda: [{"name": "here", "capabilities": ["vision"]}]), patch.object(self.desk.meter, "ask", lambda app, chosen, request, *_: f"A worn pinion. {request['messages'][0]['images'][0]}"):
            self.desk.summaries.start({"id": ident})
            self.wait(ident, lambda v: not v["running"])
        self.assertEqual((self.row(ident)["caption"], [h["document"] for h in self.docs.find({"text": "pinion"})]), ("A worn pinion. BBBB", [ident]))

    def test_it_says_why_it_failed_and_what_changed_meanwhile(self):
        ident = self.docs.note({"text": "We order 200 bars today."})["added"]

        def changed(*_):
            self.docs.note({"id": ident, "text": "We order nothing."})
            return "200 bars are ordered."
        for ask, why in ((changed, "changed while"), (lambda *_: "Thank you.", "wrote nothing"), (lambda *_: 1 / 0, "ZeroDivisionError")):
            with patch.object(self.desk.meter, "ask", ask):
                self.desk.summaries.running.clear()
                self.desk.summaries.start({"id": ident})
                got = self.wait(ident, lambda v: v["running"] and v["running"]["error"])
            self.assertIn(why, got["running"]["error"])
            self.assertEqual(got["points"], [])

    def test_a_summary_can_be_stopped_and_is_seen_while_it_is_written(self):
        ident = self.docs.note({"text": "We order 200 bars today."})["added"]

        def slow(app, chosen, request, seconds, what, wait, errand):
            for _ in range(500):
                if errand.get("left"):
                    raise ValueError("It was stopped.")
                time.sleep(0.01)
        with patch.object(self.desk.meter, "ask", slow):
            self.desk.summaries.start({"id": ident})
            self.wait(ident, lambda v: v["running"])
            self.assertEqual([r["kind"] for r in self.desk.summaries.under_way()], ["documents"])
            self.desk.summaries.stop({"id": ident})
            got = self.wait(ident, lambda v: not v["running"])
        self.assertEqual((got["points"], self.desk.summaries.under_way()), ([], []))

    def test_the_model_that_was_measured_quick_comes_first(self):
        local = lambda name: {"id": name, "label": name, "cloud": False, "place": "here"}
        with patch.object(self.desk, "every", lambda: [local("new"), {**local("cloud"), "place": "cloud"}, local("slow"), local("quick")]), \
                patch.object(self.desk.meter, "speeds", lambda: {"slow": 0.5, "quick": 7.0}):
            self.assertEqual([m["id"] for m in self.desk.choices()], ["quick", "cloud", "new", "slow"])


class Found(Programs):
    def test_an_answer_from_a_recording_knows_its_second(self):
        self.add("Monday.m4a", b"sound")
        got = self.docs.answer({"text": "Who calls Kestrel?"})
        self.assertIn("Karen calls Kestrel", got["near"][0]["quote"])
        self.assertAlmostEqual(got["near"][0]["at"], 8.5)  # "Karen" is the 18th word, half a second each.

    def test_a_result_begins_with_the_sentence_that_fits(self):
        self.add("long.md", "The oven is old. " * 6 + "Its door seal costs 380 dollars. " + "Nobody uses the lathe. " * 6)
        [hit] = self.docs.find({"text": "what does the door seal cost"})[:1]
        self.assertTrue(hit["lead"].startswith("Its door seal costs 380 dollars."))

    def test_one_long_document_leaves_room_for_the_others(self):
        self.add("hours.md", "\n\n".join(f"The spindle was checked on shift {n}, and the spindle was fine. " + "Then came the rest of the talk. " * 24 for n in range(40)))
        self.add("order.md", "One spindle is on order. The rest of this page is about something else, namely the weather and the canteen, and what is for lunch.")
        names = [h["name"] for h in self.docs.find({"text": "spindle", "many": 12})]
        self.assertEqual((names.count("hours.md"), "order.md" in names), (6, True))

    def test_a_note_can_be_changed_as_it_was_written(self):
        ident = self.docs.note({"name": "Oven", "text": "Seal **worn**.", "link": ""})["added"]
        self.assertEqual(self.docs.written({"id": ident}), {"text": "Seal **worn**.", "link": ""})
        with self.assertRaisesRegex(ValueError, "isn't here|note"):
            self.docs.written({"id": 999})

    def test_a_misspelled_word_finds_the_closest_one_and_says_so(self):
        self.add("seal.md", "The gasket of the furnace is worn. Part RX-4410 replaces it.")
        [hit] = self.docs.find({"text": "furnase gasket"})
        self.assertEqual((hit["name"], hit["instead"]), ("seal.md", [("furnase", "furnace")]))
        self.assertNotIn("instead", self.docs.find({"text": "furnace gasket"})[0])
        # A part number is never swapped for a similar one, and a word that is really missing stays missing.
        self.assertEqual((self.docs.find({"text": "RX-4411"}), self.docs.find({"text": "helicopter"})), ([], []))

    def test_every_answer_from_a_recording_names_its_second(self):
        ident = self.add("Monday.m4a", b"sound")
        [source] = self.docs.traced([{"number": 1, "document": ident, "name": "Monday.m4a", "page": 1, "text": "Karen calls Kestrel by Wednesday."}])
        self.assertEqual((source["what"], source["at"]), ("sound", 8.5))
        with closing(self.docs.open()) as db:
            [found] = library.run(db, [ident], "search_documents", {"query": "titanium"})["passages"]
        self.assertEqual(found["said_at"], "0:00")


if __name__ == "__main__":
    unittest.main()
