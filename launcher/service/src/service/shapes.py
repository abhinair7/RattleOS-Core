"""What goes in and out. Everything that crosses a border of this service is checked against one of these."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Page(Shape):
    paper: str
    page: int = Field(ge=1)
    text: str


class Passage(Shape):
    id: int
    paper: str
    page: int
    text: str


class Found(Shape):
    passage: Passage
    score: float


class Question(Shape):
    text: str = Field(min_length=3, max_length=2000)


class Answer(Shape):
    text: str
    sources: List[Found] = []
    known: bool = True
    held: bool = False  # An answer came, and the guard held it back.


class Case(Shape):
    """A question with its right answer."""

    question: str
    answer: str = ""  # Empty if the papers don't hold it. Then the right thing is to say so.
    source: str = ""
    kind: Literal["records", "papers"] = "papers"


class Mark(Shape):
    case: Case
    said: str
    right: bool
    fault: Optional[Literal["not found", "found and ignored", "refused", "held back", "made up"]] = None
