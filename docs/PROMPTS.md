# Is the new prompt better?

**Prompt tests** answers that on your own cases. Paste a prompt, add cases with the right answer (by hand, or from Excel or CSV), change the prompt, and see both versions on a pair of scales. A case that only one version got right is a weight on its pan. The plate behind the needle shows how far chance alone would move it.

It works with any model that Rattle OS may use, also one on this computer with no network. No model marks the replies.

## Four rules that keep it honest

1. **The same cases for both.** Only cases that one version got right and the other didn't say anything about the difference.
2. **A verdict only when it is more than chance.** Otherwise it says "too close to call", and how many cases would settle it.
3. **A third of the cases is kept back.** What went wrong there isn't shown, only counted.
4. **A version isn't judged by mistakes that you saw first.** Once you have looked at what went wrong in a case, a version that you write afterwards isn't counted on it.

The fourth is the one that is usually missing. Whoever mends a prompt for the mistakes on the screen and tests it on the same cases gets a better number every time, whether or not the prompt got better.

## How often a wrong winner is named

Made-up versions whose real quality is known, 300 tests in each row. The usual way asks both versions once and takes the higher share of right answers. The table shows how often each way says "the new one is better", or "worse".

| What is true | Cases | Usual way: better / worse | RattleOS: better / worse |
| --- | --- | --- | --- |
| The new version is no better | 20 | 42% / 43% | 0% / 1% |
| | 50 | 48% / 41% | 3% / 2% |
| | 200 | 51% / 44% | 2% / 1% |
| No better, but mended twice for the mistakes that were seen | 20 | 99% / 0% | 0% / 0% |
| | 50 | 100% / 0% | 0% / 1% |
| | 200 | 100% / 0% | 2% / 1% |
| 10 points better | 20 | 65% / 21% | 2% / 0% |
| | 50 | 83% / 13% | 11% / 0% |
| | 200 | 96% / 3% | 46% / 0% |
| 20 points better | 20 | 81% / 9% | 9% / 0% |
| | 50 | 95% / 4% | 34% / 0% |
| | 200 | 100% / 0% | 91% / 0% |

The caution has its price: with 50 cases, a real gain of 10 points is seen in one test out of nine. Then the answer is "too close to call", with the number of cases that it takes. The usual way also calls a version that is 10 points better "worse" in 13% of the tests with 50 cases.

## Marking without a model

A label, a number, a few words or the fields of a JSON are held against the right answer by rules (`engine/src/mark.rs`). They know "eleven" and 11, "$1,200.00" and 1200, "It isn't billing", "billing or shipping?", and a reply that says one thing and ends with another.

Others wrote replies with a verdict for each, without seeing the rules. These are the first runs, before anybody looked at the misses:

| Replies | Marked as a person would | "Is the right answer somewhere in it?" |
| --- | --- | --- |
| Labels | 20 of 20 | 13 |
| Numbers | 19 of 20 | 12 |
| Fields of a JSON | 20 of 20 | 15 |
| A few words, three sets | 13 of 20, 48 of 60, 69 of 80 | 11, 44, 63 |

**Free words are the weak place.** There, the rules are only a little better than looking whether the answer is somewhere in the reply. So a person can turn any mark around with a click, and that holds for the same reply in later tests. Where there is no right answer, two replies are shown side by side in random order, without their names, and a person picks the better one.

## Do it again

```bash
python3 ci/prompts.py
```

```bash
python3 ci/prompts.py marks -v
```

```bash
python3 ci/prompts.py qwen2.5:7b
```

The replies are in `tests/marks.json`. All of them have been looked at since, so today's numbers are higher and prove nothing new.
