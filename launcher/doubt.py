"""Whether a local model keeps to a number it gave when it is asked again. What it made up rarely comes back the same.

Tested on 80 number questions with qwen3.5:4b: fewer than 7 of 8 agreeing caught 21 of 26 wrong answers and doubted 2 of 54 right ones.
Only short answers that add one number to a question are checked, since only numbers were measured. A model that is wrong the same way
every time is not caught."""

import re

ASKED = re.compile(r"(?i)\W*(?:how (?:many|much|long|old|far|tall|high|heavy|fast|big|hot)|what|when|which year|in (?:what|which) year)\b")
NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
MANY, NEED = 8, 7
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
