"""Recordings: captions, what was heard as parts with their seconds, names spelled right, and the player's address. No sound is read here."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from launcher import recordings

VTT = """WEBVTT
Kind: captions

NOTE made by hand

1
00:00:01.000 --> 00:00:03.500 align:start position:0%
<v Dana>We ship the <c.loud>housings</c> on&nbsp;Friday.

00:00:03.500 --> 00:00:06.000
We ship the housings on Friday.
Two boards wait &amp; need a test.

00:01:10.000 --> 00:01:12.000

"""
SRT = "1\r\n00:00:01,000 --> 00:00:03,500\r\nThe oven is hot.\r\n\r\n2\r\n01:00:04,250 --> 01:00:06,000\r\nIt gets a new seal.\r\n"


def said(text, start, each=0.5):
    """A phrase as the Mac program gives it, with a time for each word."""
    words, at = [], 0
    for i, word in enumerate(text.split(" ")):
        words.append([at, at + len(word), start + i * each, start + (i + 1) * each])
        at += len(word) + 1
    return {"from": start, "to": words[-1][3], "text": text, "words": words}


class Recordings(unittest.TestCase):
    def test_captions_lose_their_marks_and_lines_that_roll_count_once(self):
        got = recordings.captions(VTT)
        self.assertEqual([(p["from"], p["to"], p["text"]) for p in got], [(1.0, 3.5, "We ship the housings on Friday."), (3.5, 6.0, "Two boards wait & need a test.")])
        self.assertEqual([(p["from"], p["text"]) for p in recordings.captions(SRT)], [(1.0, "The oven is hot."), (3604.25, "It gets a new seal.")])
        with self.assertRaisesRegex(ValueError, "no captions"):
            recordings.captions("A letter.\n\nWith two paragraphs.")

    def test_every_word_keeps_its_second(self):
        text, places = recordings.parts([said(" The oven is hot.", 2), said("It gets a new seal.", 5), said("Second subject.", 12)])[0]
        # A breath doesn't begin a paragraph. A long pause after a full stop does.
        self.assertEqual(text, "The oven is hot. It gets a new seal.\n\nSecond subject.")
        for start, end, *_ in places:
            self.assertEqual(text[start:end], text[start:end].strip())
        self.assertEqual(recordings.when(places, text.index("seal")), (7.0, 13.0))
        self.assertEqual(recordings.when(places, text.index("gets"), text.index(" a new")), (5.5, 6.0))
        self.assertEqual(recordings.when([], 0), (None, None))

    def test_a_long_recording_is_cut_at_sentences(self):
        parts = recordings.parts([said(f"This is sentence number {i} of a long talk.", i * 5) for i in range(200)])
        self.assertGreater(len(parts), 2)
        for text, places in parts:
            self.assertTrue(text.startswith("This is") and text.endswith("talk."))
            self.assertLess(len(text), recordings.PART + 100)
            self.assertEqual(text[places[-1][0]:places[-1][1]], "talk.")
        self.assertEqual(sum(text.count("sentence number") for text, _ in parts), 200)
        # Somebody who never ends a sentence is cut all the same.
        self.assertTrue(all(len(text) < 2.1 * recordings.PART for text, _ in recordings.parts([said("and then and then", i) for i in range(2000)])))

    def test_the_company_s_names_are_spelled_right(self):
        with tempfile.TemporaryDirectory() as folder:
            words = Path(folder) / "words"
            words.write_text("steel\norder\nwe\nbars\nfrom\ncalled\nagain\ncolder\n")
            got = recordings.mended([said("We order bars from Norholm again, colder steel.", 0)], ["Norrholm Steel", "Calder Bearings"], words)[0]
            self.assertEqual(got["text"], "We order bars from Norrholm again, colder steel.")
            self.assertEqual([got["text"][p[0]:p[1]] for p in got["words"]], ["We", "order", "bars", "from", "Norrholm", "again,", "colder", "steel."])
            self.assertEqual([p[4:] for p in got["words"]], [[], [], [], [], ["Norholm"], [], [], []])
            # Two names that sound the same: nobody can know which one was meant.
            same = [said("We called Norholm again.", 0)]
            self.assertEqual(recordings.mended(same, ["Norrholm Steel", "Norholmm Ltd"], words)[0]["text"], "We called Norholm again.")
            # Without a dictionary nothing is changed.
            self.assertEqual(recordings.mended([said("We called Norholm again.", 0)], ["Norrholm Steel"], Path(folder) / "none")[0]["text"], "We called Norholm again.")

    def test_a_picture_lasts_until_the_next_one(self):
        got = recordings.pictures([{"at": 0, "text": "Torque plan", "looks": [["gears", .9], ["machine", .7]]}, {"at": 8, "text": "", "looks": []}, {"at": 20, "text": "Page 2", "looks": []}], 31.5)
        self.assertEqual(got, [("Torque plan\n\nShows gears, machine.", [[0, 34, 0, 8]]), ("Page 2", [[0, 6, 20, 31.5]])])

    def test_what_can_be_had_from_a_file(self):
        facts = {"seconds": 9, "high": 0, "languages": ["en-US"]}

        def program(**facts):
            def run(tool, what, *rest, **_):
                return {"about": [{"seconds": 9, "sound": True, "wide": 0, "high": 0, "languages": ["en-US"], **facts}], "speech": [said("The oven is hot.", 1)],
                        "screen": [{"at": 0, "text": "Oven 1", "looks": []}]}[what]
            return run
        self.assertEqual(recordings.heard("x", program(), "en-US")[1:], (1, {**facts, "sound": True, "wide": 0}, ""))
        both = recordings.heard("x", program(wide=640), "en-US")
        self.assertEqual(([t for t, _ in both[0]], both[1]), (["The oven is hot.", "Oven 1"], 1))
        # A film without sound still has its pictures, and one that can't be heard here says why.
        self.assertEqual(recordings.heard("x", program(sound=False, wide=640), "en-US")[1:], (0, {**facts, "sound": False, "wide": 640}, ""))
        self.assertIn("Dictation", recordings.heard("x", program(languages=[], wide=640), "en-US")[3])
        with self.assertRaisesRegex(ValueError, "Dictation"):
            recordings.heard("x", program(languages=[]), "en-US")
        with self.assertRaisesRegex(ValueError, "Nothing is said"):
            recordings.heard("x", program(sound=False), "en-US")
        with self.assertRaisesRegex(ValueError, "8 hours"):
            recordings.heard("x", program(seconds=9 * 3600), "en-US")

    def test_the_player_s_address_can_t_be_guessed_and_ends(self):
        player = recordings.Player()
        first = player.address("/a.mp3", ".mp3")
        self.assertEqual(player.address("/a.mp3", ".mp3"), first)
        self.assertNotEqual(player.address("/b.mov", ".mov"), first)
        self.assertGreater(len(first), 35)
        self.assertEqual(player.file(first), ("/a.mp3", "audio/mpeg"))
        self.assertIsNone(player.file("/play/" + "a" * 32))
        player.forget("/a.mp3")
        self.assertIsNone(player.file(first))
        again = player.address("/a.mp3", ".mp3")
        self.assertNotEqual(again, first)
        with patch("launcher.recordings.time.monotonic", return_value=recordings.time.monotonic() + player.KEPT + 5):
            self.assertIsNone(player.file(again))


if __name__ == "__main__":
    unittest.main()
