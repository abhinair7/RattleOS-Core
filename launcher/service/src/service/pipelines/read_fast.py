"""Large files of lines, read with msgspec: it checks the types while it reads, and holds one line at a time."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import msgspec


class Row(msgspec.Struct, forbid_unknown_fields=True):
    paper: str
    page: int
    text: str


def rows(path: Path) -> Iterator[Row]:
    decode = msgspec.json.Decoder(Row).decode
    with path.open("rb") as lines:
        for n, line in enumerate(lines, 1):
            try:
                yield decode(line)
            except msgspec.DecodeError as error:  # A wrong type is one too.
                raise ValueError(f"{path.name}, line {n}: {error}") from error
