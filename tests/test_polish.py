"""What somebody says and what they meant to write. The second list was written before the rules were tried on it: 12 of 16 were right the first
time, and the other four showed mistakes in the rules."""

import re
import unittest

from launcher.polish import polish

NAMES = ["Polar Ground Stations", "Calder Titanium", "Star tracker", "Mill 2", "Halcyon Orbital"]
FIRST = (
    ("Um, can we meet on Tuesday, no wait, Wednesday at 3 p.m.?", "Can we meet on Wednesday at 3 p.m.?"),
    ("Please send 40, sorry, 50 units to the the warehouse.", "Please send 50 units to the warehouse."),
    ("The price is $1,200, no sorry, $1,350 for each.", "The price is $1,350 for each."),
    ("Tell Maria, I mean Marcus, that it shipped.", "Tell Marcus, that it shipped."),
    ("We lost the order. Scratch that. We won the order.", "We won the order."),
    ("Hi Ruth new paragraph the parts are here new line best Ana", "Hi Ruth\n\nThe parts are here\nBest Ana"),
    ("We need bullet point steel bullet point screws bullet point glass", "We need\n- Steel\n- Screws\n- Glass"),
    ("Write to ruth at cobalt dot com about it today", "Write to ruth@cobalt.com about it today."),
    ("The call with polar ground stations is at noon", "The call with Polar Ground Stations is at noon."),
    ("It was, you know, late, uh, again.", "It was late again."),
    ("I had had enough of that that day", "I had had enough of that that day."),
    ("Call extension 5 5 5 0 1", "Call extension 5 5 5 0 1."),
)
UNSEEN = (
    ("Let's ship it on March 3, no make that March 5.", "Let's ship it on March 5."),
    ("Uh I think we should wait until Friday.", "I think we should wait until Friday."),
    ("Move the review to 2:30, sorry, 3:30 tomorrow.", "Move the review to 3:30 tomorrow."),
    ("I'm sorry about the delay.", "I'm sorry about the delay."),
    ("I mean what I say.", "I mean what I say."),
    ("We can't, um, promise 30 pieces by Monday.", "We can't promise 30 pieces by Monday."),
    ("Three things: number one, call Ana. Number two, pay the bill. Number three, go home.", "Three things:\n1. Call Ana\n2. Pay the bill\n3. Go home."),
    ("He said no wait for the train is long.", "He said no wait for the train is long."),
    ("Order twelve, correction, fourteen star trackers from Calder titanium.", "Order fourteen star trackers from Calder Titanium."),
    ("Send it to Halcyon, no wait, Tern by Thursday.", "Send it to Tern by Thursday."),
    ("The answer is no. Sorry, we are full until June 4.", "The answer is no. Sorry, we are full until June 4."),
    ("It is like twenty degrees and I like it", "It is like twenty degrees and I like it."),
    ("Our site is orion dot com", "Our site is orion.com."),
    ("Not 15, 50.", "Not 15, 50."),
    ("They paid on time, which is, basically, new.", "They paid on time, which is new."),
    ("We meet Monday at 9 a.m., scratch that, Tuesday at 9 a.m.", "We meet Tuesday at 9 a.m."),
)


class Polish(unittest.TestCase):
    def test_what_was_meant(self):
        for said, meant in FIRST:
            self.assertEqual(polish(said, NAMES), meant)

    def test_sentences_that_came_later(self):
        wrong = [(s, polish(s, NAMES)) for s, meant in UNSEEN if polish(s, NAMES) != meant]
        self.assertEqual(wrong, [])

    def test_a_clean_sentence_stays_as_it_is(self):
        for text in ("We ship 12 units on Friday, March 5, 2027, for $4,500.", "Don’t pay invoice 31 before Tom says so.", "Is it 5 or 6? Nobody knows.", "No, wait for me at the gate.", "Ana, Tom and Ruth are off. Ben isn’t."):
            self.assertEqual(polish(text, NAMES), text)

    def test_a_name_by_sound_takes_no_word_from_the_sentence(self):
        for said, meant in (("We sold 11 thermal blankets last week.", None), ("Buy star trackers from Calder titanium.", "Buy star trackers from Calder Titanium."),
                            ("I spoke with Cal de Titanium today.", "I spoke with Calder Titanium today."), ("Put titanium from the store on the table.", None), ("The orbital path is stable now.", None)):
            self.assertEqual(polish(said, [*NAMES, "Thermal blanket"]), meant or said)

    def test_no_number_and_no_not_is_lost_without_a_correction(self):
        for said, _ in FIRST + UNSEEN:
            if not re.search(r"(?i)sorry|wait|scratch|mean|correction|make that|number", said):
                keep = lambda t: re.findall(r"\d[\d,.]*\d|\d|\bnot?\b|n't\b", t.lower())  # noqa: E731
                self.assertEqual(keep(said), keep(polish(said, NAMES)), said)


if __name__ == "__main__":
    unittest.main()
