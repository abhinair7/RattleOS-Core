"""Papers become passages: whole paragraphs, up to a size, and never across two pages, so that each answer can name its page."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Iterable, Iterator, List

from .shapes import Page, Passage


def load(path: Path) -> List[Page]:
    with path.open(encoding="utf-8") as lines:
        return [Page(**json.loads(line)) for line in lines if line.strip()]


def pieces(text: str, most: int) -> Iterator[str]:
    """Paragraphs, joined while they fit. One that is too long alone is cut at the ends of its sentences, or by words if it has none."""
    held: List[str] = []
    size = 0
    for paragraph in filter(None, (p.strip() for p in re.split(r"\n\s*\n", text))):
        parts = [paragraph] if len(paragraph.split()) <= most else re.split(r"(?<=[.!?])\s+", paragraph)
        for part in parts:
            words = part.split()
            for start in range(0, len(words), most):
                run = words[start : start + most]
                if held and size + len(run) > most:
                    yield "\n".join(held)
                    held, size = [], 0
                held.append(part if len(words) <= most else " ".join(run))
                size += len(run)
    if held:
        yield "\n".join(held)


def cut(pages: Iterable[Page], most: int = 220) -> List[Passage]:
    if most < 1:
        raise ValueError("A passage needs at least one word.")
    found = ((page, piece) for page in pages for piece in pieces(page.text, most))
    return [Passage(id=i, paper=page.paper, page=page.page, text=piece) for i, (page, piece) in enumerate(found)]


def ready(folder: Path) -> List[Passage]:
    """The passages that the night put in place, or else the papers, cut now."""
    done = folder / "passages.jsonl"
    if done.is_file():
        return [Passage.model_validate_json(line) for line in done.read_text(encoding="utf-8").splitlines() if line.strip()]
    return cut(load(folder / "papers.jsonl"))
