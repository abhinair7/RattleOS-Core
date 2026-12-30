"""How good are the answers? Each question has a known right answer, so most of it is comparing and not opinion.

    python -m service.evaluate company/cases.jsonl company/papers.jsonl [--model]

Without --model only the search is marked, which costs nothing. A judge is for free text alone, and is itself checked against people first."""

from __future__ import annotations

from collections import Counter
from math import comb
from pathlib import Path
import re
import sys
from typing import List, Optional, Sequence, Tuple

from . import chunks, rag
from .model import Model, Silent, chosen
from .shapes import Case, Mark

JUDGE = (
    "You compare two answers to one question with the right answer. Which one says what the right answer says, and adds nothing wrong? "
    "Length and style don't count. Reply with one letter: A, B, or N if neither is better."
)


def plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def same(said: str, right: str) -> bool:
    """A number has to stand there as a whole, so 12 isn't found in 1,200 or 12.5."""
    if re.fullmatch(r"-?[\d,.]*\d", right.strip()):
        return right.replace(",", "") in [n.replace(",", "").rstrip(".") for n in re.findall(r"-?\d[\d,.]*", said)]
    return f" {plain(right)} " in f" {plain(said)} "


def mark(papers: rag.Papers, model: Optional[Model], case: Case, most: int = 4) -> Mark:
    """Whether it is right and, if not, whose fault it is: the search's, or the model's."""
    found = papers.find(case.question, most)
    there = any(same(f"{f.passage.paper} {f.passage.text}", case.answer) for f in found)
    if model is None:
        return Mark(case=case, said=found[0].passage.paper if found else "", right=there, fault=None if there else "not found")
    answer = rag.ask(papers, model, case.question, most)
    if not case.answer:
        return Mark(case=case, said=answer.text, right=not answer.known, fault="made up" if answer.known else None)
    said = answer.text + " " + " ".join(f.passage.paper for f in answer.sources if answer.known)
    if answer.known and same(said, case.answer):
        return Mark(case=case, said=said, right=True)
    return Mark(case=case, said=said, right=False, fault="not found" if not there else "held back" if answer.held else "found and ignored" if answer.known else "refused")


def chance(before: Sequence[bool], after: Sequence[bool]) -> float:
    """How likely such a gap is if both are equally good (exact sign test on the questions where they differ). Below .05 it's more than luck."""
    if len(before) != len(after):
        raise ValueError("Both have to answer the same questions.")
    up, down = sum(b and not a for a, b in zip(before, after)), sum(a and not b for a, b in zip(before, after))
    n = up + down
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(up, down) + 1)) / 2**n) if n else 1.0


def judged(model: Model, question: str, right: str, one: str, two: str) -> int:
    """1 or 2 for the better answer, 0 for neither. It's asked twice with the places swapped, because judges favor a place, and only counts if both agree."""

    def first(a: str, b: str) -> str:
        letter = re.search(r"\b([ABN])\b", model(JUDGE, f"Question: {question}\nRight answer: {right}\nA: {a}\nB: {b}"))
        return letter[1] if letter else "N"

    return {("A", "B"): 1, ("B", "A"): 2}.get((first(one, two), first(two, one)), 0)


def agreement(judge: Sequence[int], people: Sequence[int]) -> float:
    """Cohen's kappa: how far a judge agrees with people beyond what guessing would give. Below about .6, don't use it."""
    if len(judge) != len(people) or not judge:
        raise ValueError("Give both marks for the same answers.")
    n, a, b = len(judge), Counter(judge), Counter(people)
    seen, luck = sum(x == y for x, y in zip(judge, people)) / n, sum(a[k] * b[k] for k in a) / n**2
    return 1.0 if luck == 1 else (seen - luck) / (1 - luck)


def heaps(marks: Sequence[Mark]) -> List[Tuple[str, int]]:
    """What went wrong, the largest heap first. That is where to work next."""
    return Counter(m.fault for m in marks if m.fault).most_common()


def main(cases: Path, pages: Path, model: Optional[Model]) -> int:
    papers = rag.Papers(chunks.cut(chunks.load(pages)))
    asked = [c for c in (Case.model_validate_json(line) for line in cases.read_text(encoding="utf-8").splitlines() if line.strip()) if c.kind == "papers"]
    try:
        marks = [mark(papers, model, c) for c in asked if model or c.answer]  # Whether it knows its limits, only a model can show.
    except Silent as error:
        print(error)
        return 2
    for word, part in (("right", [m for m in marks if m.case.answer]), ("rightly left open, for the papers don't hold them", [m for m in marks if not m.case.answer])):
        if part:
            print(f"{sum(m.right for m in part)} of {len(part)} {word}")
    for fault, n in heaps(marks):
        print(f"{n} {fault}, such as: {next(m.case.question for m in marks if m.fault == fault)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]), chosen() if "--model" in sys.argv else None))
