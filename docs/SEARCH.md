# How search ranks

`apps/search.py` looks through documents, notes, pictures and recordings on this computer. It uses SQLite's word index and arithmetic, no model and no download. Agents search their own knowledge with the same rules in Rust (`engine/src/words.rs`).

A text is cut into passages of about 180 words. A passage alone often doesn't say what it is about, so four things count:

- **The words of the passage** (BM25). How rare a word is, is counted only among what this reader may see. Otherwise a hidden document would shift the order and give itself away.
- **The whole document** has the words, at 0.7 of their weight, and once more if it begins with them.
- **Neighbours.** Words that stand together in the question count more where they stand together in the text.
- **The kind of answer.** "How hot" prefers a place with a temperature, "how long" one with a time, "what does it cost" one with an amount.

A related word ("late" for "overdue") counts 0.6 of the word itself, and only where the word is missing. A part number is never exchanged for another: SP-070 doesn't answer a question about SP-007.

## What was measured

Each manual page of a Mac says in one line what it is about. That line is the question, and is taken out of the page. The page has to be found again. The weights were set on 250 other questions, and these 400 were asked once, at the end.

| 1,566 pages, 400 questions | Right page first | Among the first ten | Half the answers within |
| --- | --- | --- | --- |
| The release before | 40% | 74% | 63 ms on average |
| Now | 57% | 82% | 28 ms |

A word that no document has gives way to the closest one that some document has, and the window says so. Of 288 words with one letter wrong, 254 led to the right word (`python3 ci/search_manual.py typos`).

`python3 ci/search_manual.py` repeats it with the manual of the computer that it runs on. On this Mac, with more pages and another draw of questions:

| 1,768 pages, 400 questions | Right page first | Among the first ten |
| --- | --- | --- |
| Rattle OS | 52% | 82% |
| BM25 on the same passages | 40% | 79% |
| Dirichlet on the same passages | 30% | 70% |

On the kept-back questions of the shop floor (`tests/search_cases.json`), nothing got better: 11 of 20 have the right place first, one fewer than before, and 17 of 20 within the first five, as before.

## What didn't help

- The language model that comes with macOS, by the distance between a question and a passage, alone or joined with the words.
- Words that keep the same company in the texts themselves (a singular value decomposition): 6 to 10% right first by itself, and no gain when joined.
- Asking again with the words of the best hits.

So about four in ten questions still don't get the right page first. A model of word meanings could close part of that gap. It would have to be downloaded, so it isn't in here.
