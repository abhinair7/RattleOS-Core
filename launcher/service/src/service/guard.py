"""What stands before and behind the model. Before it: personal data that has a form is taken out, and put back into the answer. Behind it: an answer
with a number, a link or an address that no passage holds isn't given out. That also stops a page that tells the model to send something away.

Names have no form, so they aren't found here. Where names may not leave either, run the model in the house."""

from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional, Tuple

from .model import Model


def luhn(text: str) -> bool:
    """Whether the digits can be a card number. One wrong digit, or most other long numbers, fail."""
    digits = [int(d) for d in re.sub(r"\D", "", text)][::-1]
    return 13 <= len(digits) <= 19 and sum(d if i % 2 == 0 else d * 2 - 9 * (d > 4) for i, d in enumerate(digits)) % 10 == 0


FORMS: Tuple[Tuple[str, str, Callable[[str], bool]], ...] = (
    ("EMAIL", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", lambda t: True),
    ("CARD", r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)", luhn),
    ("SSN", r"(?<!\d)(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?!\d)", lambda t: True),
    ("PHONE", r"(?<![\d\w])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)", lambda t: True),
)


def hide(text: str, held: Optional[Dict[str, str]] = None) -> Tuple[str, Dict[str, str]]:
    """The text with a mark in each place, such as [EMAIL 1], and what the marks stand for. The same value gets the same mark."""
    marks = {} if held is None else held
    for kind, form, right in FORMS:

        def put(m: "re.Match[str]", kind: str = kind, right: Callable[[str], bool] = right) -> str:
            if not right(m[0]):
                return m[0]
            for mark, value in marks.items():
                if value == m[0]:
                    return mark
            mark = f"[{kind} {sum(k.startswith(f'[{kind} ') for k in marks) + 1}]"
            marks[mark] = m[0]
            return mark

        text = re.sub(form, put, text)
    return text, marks


class Hidden:
    """A model that never sees personal data with a form. For any that runs outside the house."""

    def __init__(self, model: Model) -> None:
        self.model = model

    def __call__(self, system: str, text: str) -> str:
        sent, marks = hide(text)
        said = self.model(system, sent)
        for mark, value in marks.items():
            said = said.replace(mark, value)
        return said


def odd(said: str, shown: str) -> List[str]:
    """What an answer holds that was never shown to the model: numbers, links and personal data. Each is a reason not to give it out."""
    said = re.sub(r"\[\d+\]", "", said)
    known = {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", shown)}
    out = [f"the number {n}" for n in re.findall(r"\d[\d,.]*", said) if n.replace(",", "").rstrip(".,") not in known]
    out += [f"the link {link}" for link in re.findall(r"(?:https?:)?//[^\s)\]>\"']+", said) if link not in shown]
    return out + [f"personal data ({mark[1:].split()[0].lower()})" for mark, value in hide(said)[1].items() if value not in shown]
