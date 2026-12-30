"""Two things that a model fills in, and how well. Fields from a document: what is right, wrong, missing, and what it invented where nothing stood, which is the
worst of them. And SQL: it is right if it gives the same rows as yours, however it is written."""

from __future__ import annotations

from collections import Counter
from contextlib import closing
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, Mapping, Sequence


def plain(value: Any) -> Any:
    """1,200.00 and 1200 are the same, and so are two texts that differ only in capitals or spaces."""
    if value is None or str(value).strip() == "":
        return None
    text = " ".join(str(value).split()).casefold()
    number = text.replace(",", "").lstrip("$€£")
    if re.fullmatch(r"-?\d+(\.\d+)?", number) and not re.match(r"-?0\d", number):  # 007 is a name and not a number.
        return round(float(number), 6)
    return text


def fields(got: Sequence[Mapping[str, Any]], right: Sequence[Mapping[str, Any]]) -> Dict[str, Dict[str, int]]:
    """For each field, over all documents. Look at `invented` first, and at the field that is worst, and not at the average."""
    if len(got) != len(right):
        raise ValueError("Each document needs both.")
    out: Dict[str, Dict[str, int]] = {}
    for said, true in zip(got, right):
        for name in {**true, **said}:
            a, b = plain(said.get(name)), plain(true.get(name))
            how = "right" if a == b else "missing" if a is None else "invented" if b is None else "wrong"
            out.setdefault(name, {"right": 0, "wrong": 0, "missing": 0, "invented": 0})[how] += 1
    return out


def only_reads(action: int, *_: Any) -> int:
    """For SQL that a model wrote: it reads this one database, and opens no other file and changes no setting."""
    return sqlite3.SQLITE_OK if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE) else sqlite3.SQLITE_DENY


def sql(file: Path, said: str, right: str, ordered: bool = False, most: int = 5_000_000) -> str:
    """Why this SQL isn't as good as yours, or nothing if it is. Both only read, and one that runs too long is stopped."""
    with closing(sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True)) as db:
        db.set_authorizer(only_reads)
        def rows(query: str) -> Any:
            left = [most // 1000]

            def tick() -> int:
                left[0] -= 1
                return int(left[0] < 0)

            db.set_progress_handler(tick, 1000)
            found = [tuple(plain(v) for v in row) for row in db.execute(query)]
            return found if ordered else Counter(found)

        wanted = rows(right)
        try:
            found = rows(said)
        except sqlite3.Error as error:
            return f"It fails: {error}"
    if found == wanted:
        return ""
    size = [sum(x.values()) if isinstance(x, Counter) else len(x) for x in (found, wanted)]
    return f"It gives {size[0]} rows instead of {size[1]}." if size[0] != size[1] else "It gives other values."
