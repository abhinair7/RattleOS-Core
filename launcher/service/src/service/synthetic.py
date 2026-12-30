"""Questions made from your own papers, for the time before real ones come in. A model writes them, and only those are kept whose answer stands word
for word in the passage. A person reads them before they count, and they are scored apart from real questions."""

from __future__ import annotations

import json
import random
import re
from typing import Iterable, List, Sequence

from .model import Model
from .shapes import Case, Passage

ASK = (
    "Write one question that somebody at work would ask and that this passage answers. Use other words than the passage does. "
    'Reply with JSON only: {"question": "...", "answer": "..."}. The answer is copied from the passage, word for word, and has at most twelve words.'
)


def made(model: Model, passages: Sequence[Passage], most: int = 50, seed: int = 0) -> List[Case]:
    out: List[Case] = []
    asked = set()
    for passage in random.Random(seed).sample(list(passages), min(most, len(passages))):
        found = re.search(r"\{.*\}", model(ASK, passage.text), re.S)
        try:
            given = json.loads(found[0]) if found else {}
            question, answer = str(given["question"]).strip(), str(given["answer"]).strip()
        except (ValueError, KeyError, TypeError):
            continue
        if not answer or answer.casefold() not in passage.text.casefold() or answer.casefold() in question.casefold() or question.casefold() in asked:
            continue
        asked.add(question.casefold())
        out.append(Case(question=question, answer=answer, source=f"{passage.paper}, page {passage.page}"))
    return out


def split(cases: Iterable[Case], share: float = 0.2, seed: int = 0) -> "tuple[List[Case], List[Case]]":
    """Training and test, apart by paper, so that no paper stands on both sides."""
    all_ = list(cases)
    names = sorted({c.source.rsplit(", page", 1)[0] for c in all_})
    random.Random(seed).shuffle(names)
    held = set(names[: max(1, round(share * len(names)))]) if len(names) > 1 else set()
    test = [c for c in all_ if c.source.rsplit(", page", 1)[0] in held]
    return [c for c in all_ if c not in test], test
