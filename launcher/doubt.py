"""Whether a local model keeps to a number it gave when it is asked again. What it made up often comes back different.

Measured with qwen3.5:4b on number questions written for the test. The cutoff was picked on 257 of them and scored on the other 256, of which
2 gave no single number to check. Fewer than 8 of 8 agreeing caught 68 of 75 wrong answers and doubted 20 of 179 right ones.
`python3 ci/doubt.py` works it out again from the kept replies, and with a model's name it asks the model again.

A model that is wrong the same way every time is not caught, and facts are caught less often than sums. The model was asked directly, not
through the whole assistant. Only short answers that add one number to a question are checked, since only numbers were measured."""

import re

ASKED = re.compile(r"(?i)\W*(?:how (?:many|much|long|old|far|tall|high|heavy|fast|big|hot)|what|when|which year|in (?:what|which) year)\b")
NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
MANY, NEED = 8, 8
SAID = "I’m not sure of this number. Asked again, I didn’t keep to it."


def numbers(text):
    return [round(float(found.replace(",", "")), 2) for found in NUMBER.findall(text)]


def given(question, answer):
    """The one number that an answer adds to its question, or None if it isn't that kind of answer."""
    new = set(numbers(answer)) - set(numbers(question))
    return new.pop() if len(new) == 1 and len(answer) <= 200 and ASKED.match(question) else None


def kept(ask, asked, number):
    """Whether the number comes back often enough. `ask` answers a text, and differently by `turn`. It stops once the outcome is certain."""
    same = 0
    for turn in range(MANY):
        said = numbers(ask(f"{asked}\n\nAnswer with the number only.", turn))
        same += bool(said) and said[-1] == number
        if same >= NEED or same + MANY - turn - 1 < NEED:
            break
    return same >= NEED
