"""What belongs to what: a feeder supplies a transformer, and that one serves a customer. A question over several steps finds nothing by likeness, and here it is a
short walk through a table in the database that you have. Each link names where it stands, so an answer can too."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import re
import sqlite3
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence


class Link(NamedTuple):
    one: str
    how: str  # "supplies", as in: one supplies other
    other: str
    source: str


class Links:
    def __init__(self, file: Path) -> None:
        self.file = file
        with closing(sqlite3.connect(file)) as db, db:
            db.executescript("""CREATE TABLE IF NOT EXISTS links(one TEXT, how TEXT, other TEXT, source TEXT, PRIMARY KEY(one, how, other)) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS other_way ON links(other);""")

    def add(self, links: Iterable[Link]) -> None:
        with closing(sqlite3.connect(self.file)) as db, db:
            db.executemany("INSERT OR REPLACE INTO links VALUES(?, ?, ?, ?)", links)

    def named(self, text: str) -> List[str]:
        """The things that a text names."""
        with closing(sqlite3.connect(self.file)) as db:
            things = [t for t, in db.execute("SELECT one FROM links UNION SELECT other FROM links")]
        said = text.casefold()
        return [t for t in things if t.casefold() in said and re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text, re.I)]

    def around(self, things: Sequence[str], steps: int = 2, most: int = 40) -> List[Link]:
        """Every link within so many steps, the nearest first."""
        seen, edge, out = set(things), list(things), dict.fromkeys([])  # type: ignore[var-annotated]
        with closing(sqlite3.connect(self.file)) as db:
            for _ in range(steps):
                found: List[Link] = []
                for n in range(0, len(edge), 400):
                    part = edge[n:n + 400]
                    marks = ",".join("?" * len(part))
                    found += [Link(*r) for r in db.execute(f"SELECT * FROM links WHERE one IN ({marks}) UNION SELECT * FROM links WHERE other IN ({marks}) ORDER BY 1, 2, 3", part * 2)]
                out.update(dict.fromkeys(found))
                edge = sorted({t for link in found for t in (link.one, link.other)} - seen)
                seen.update(edge)
                if not edge or len(out) >= most:
                    break
        return list(out)[:most]

    def way(self, start: str, end: str, most: int = 8) -> Optional[List[Link]]:
        """The shortest way from one thing to another, or None. It says why the two have to do with each other."""
        came: Dict[str, Optional[Link]] = {start: None}
        edge = [start]
        for _ in range(most):
            if end in came or not edge:
                break
            fresh = []
            for link in self.around(edge, 1, 100_000):
                for here, there in ((link.one, link.other), (link.other, link.one)):
                    if here in edge and there not in came:
                        came[there] = link
                        fresh.append(there)
            edge = fresh
        if end not in came:
            return None
        out, at = [], end
        while (link := came[at]) is not None:
            out.append(link)
            at = link.one if link.other == at else link.other
        return out[::-1]


def said(links: Iterable[Link]) -> str:
    """For a model, beside the passages of the papers."""
    return "\n".join(f"{link.one} {link.how} {link.other} ({link.source})" for link in links)
