# Notes, pictures, recordings and videos

**Documents** takes anything with words in it, and finds it by what it says, shows or when. A PDF, a Word file, a note, a photo, a voice memo, a video, or a transcript copied from a page. Reading, listening and searching need no model and no network. A summary needs a model, and it can be one on this computer.

## What happens to a file

| What | How it is read | What is found |
| --- | --- | --- |
| PDF, Word, text | its own text, or recognised from the scan | the page, with the place marked |
| Photo | its text and what macOS says it shows, with the day from the camera | the photo. A caption from a person or a model counts too |
| Recording | macOS writes down what is said, on this computer, with the second of each word | the second, and it plays from there |
| Video | the same, and each picture that stays long enough to be read | the second at which something was said or shown |
| Captions, or a transcript copied with its times | the words with their times | the second |
| A folder | read where it is and never changed. It is looked through again before each search, at most every 5 seconds | the same as above |

YouTube's terms don't allow a program to fetch videos or texts, so Rattle OS doesn't. Add the recording that you have, or copy the transcript from the page.

A person picks a folder in the computer's own dialog, so no page and no AI can name one. Links that lead out of it, hidden files and what programs keep are left out. A file that can't be read is named with its reason. One rule for who may read it holds for the whole folder, also for files that come later.

## A summary that is held against what was said

The model writes. Then `engine/src/rests.rs` looks for each point in the text, without a model:

1. The lines that share its words are found.
2. Every number, day and name has to stand there, and near the same words. "200 bars" doesn't rest on a line with 200 computers.
3. "Isn't" can't become "is", and "raised" can't become "reduced".
4. A point that says less than half of its words in the same way as the text isn't counted as said.

A point that fails gives way to the text's own words. Each point leads to its second.

### Four recordings that neither way had seen

Made-up talks (a dental office, an outage, an orchard, a saw blade), spoken by a computer voice and written down by macOS. 40 facts were listed before. One run each with `qwen2.5:7b` on an M4 with 16 GB. The usual way gives the model the whole text with [LangChain's prompt](https://github.com/langchain-ai/langchain).

| | Facts found | Words | Time | Wrong statements, read by hand |
| --- | --- | --- | --- | --- |
| The usual way | 23 of 40 | 399 | 120 s | 2: "26 pickers, down from 19 last year" and a limit on planting that nobody mentioned |
| Rattle OS | 25 of 40 | 484 | 134 s | none found |

Two facts more is no real difference. Two wrong statements fewer is the point, though four recordings are few.

### How strict the check is

True sentences, and the same sentences falsified by a program, all from the four unseen recordings:

| | Let through or stopped |
| --- | --- |
| True sentences let through | 27 of 29 |
| A number that nobody said | 24 of 24 stopped |
| A number that was said about something else | 21 of 25 |
| Something made up | 22 of 24 |
| Another name | 4 of 4 |
| Another day | 1 of 2 |
| "Is" turned into "is not" | 3 of 5 |

So a wrong sentence can still get through, above all one that only turns the meaning around. The rule for up and down came after a real mistake ("Calder raised the price" became "reduced"). On the six recordings that the rules were built on, it stops 7 of 14. The two in the unseen ones weren't about a change ("pointing up"), and it passes them.

## What didn't work

- **A summary without a model.** Picking the sentences that carry most looked good on the recordings it was built on (13 of 19 facts) and found 6 of 27 on others, where chance finds 5 to 6. It was dropped.
- **Naming the subjects of a talk without a model:** 4 of 17 on unseen ones. They aren't shown. What was agreed is: 9 of 12 found, 7 of them with the right day, and 4 more that nobody had agreed.
- **What a photo shows, without a model.** macOS names about 10 of our 45 workshop photographs, such as the gear, the crate and the clock, and calls the wheat "food". A turbine or a micrometer stays unnamed until a person or a model writes a caption.

## A word that was misspelled

If no document has a word, the closest one is searched and the window says so. Of 288 words with one letter wrong, 254 led to the right word, 15 to another and 19 to none. A part number is never swapped.

## Doing it again

```bash
python3 ci/recordings.py                       # what was agreed, without a model
```

```bash
python3 ci/recordings.py check -v              # true and falsified sentences, with every miss
```

```bash
python3 ci/recordings.py qwen2.5:7b fresh -v   # both ways of summing up, side by side
```

```bash
python3 ci/search_manual.py typos -v           # misspelled words, in the manual of this computer
```

The talks and their facts are in `tests/recordings.json`, what macOS heard in `tests/heard.json`, the sentences of the check in `tests/held.json`. Tests: `tests/test_recordings.py`, `tests/test_summary.py`, `tests/test_folders.py`.
