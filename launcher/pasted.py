"""A pasted table, read by the names of its columns. Whatever judges one begins here."""

import csv
from datetime import datetime
import re

DATES = ("%m/%d/%Y %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y")


def rows(text, columns, may=(), least=2):
    """[{key: text, ..., "about": {the other columns}}] for a table that has all `columns` ({key: how its head may read}), or None. Those in `may` can be missing, and are then ""."""
    lines = [line for line in str(text).splitlines() if line.strip()]
    for at, line in enumerate(lines[:8]):
        mark = next((m for m in "\t;,|" if line.count(m) >= len(columns) - len(may) - 1), None)
        head = [re.sub(r"\s*\([^)]*\)", "", c).strip(" *").casefold() for c in next(csv.reader([line], delimiter=mark))] if mark else []
        where = {k: next((i for i, c in enumerate(head) if re.fullmatch(words, c)), None) for k, words in columns.items()}
        if not head or any(i is None and k not in may for k, i in where.items()):
            continue
        out = []
        for row in csv.reader(lines[at + 1:], delimiter=mark):
            if len(row) > max(i for i in where.values() if i is not None):
                out.append({**{k: row[i].strip(" *") if i is not None else "" for k, i in where.items()}, "about": {h: row[i].strip() for i, h in enumerate(head) if h and i < len(row) and i not in where.values() and row[i].strip()}})
        return out if len(out) >= least else None
    return None


def when(text):
    said = re.sub(r"\.\d+", "", str(text).strip().replace("Z", "+00:00"))
    for read in (datetime.fromisoformat, *(lambda s, how=how: datetime.strptime(s, how) for how in DATES)):
        try:
            return read(said).replace(tzinfo=None)
        except ValueError:
            pass
    return None
