"""Records and programs from a mainframe. `Layout` reads a COBOL copybook and turns the bytes of its records into plain values: EBCDIC text, packed and
binary numbers with their point in the right place. `outline` shows what a program calls and which files it opens, and which parts nobody seems to use,
before anybody rewrites a line of it.

Not read: REDEFINES (the first description counts, and the second is named in `skipped`), OCCURS DEPENDING ON, and floating point (COMP-1 and COMP-2)."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
import re
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Set

WORD = r"[A-Z0-9][A-Z0-9-]*"


class Field(NamedTuple):
    name: str
    at: int
    size: int
    kind: str  # text, digits, packed or binary
    digits: int
    point: int
    signed: bool


def lines(source: str) -> List[str]:
    """Without the numbers in columns 1 to 6, comments, and what stands behind column 72."""
    out = []
    for raw in source.splitlines():
        if re.match(r"^(?:\d{6}|\s{6})[ *\-/D]", raw):
            if raw[6] in "*/":
                continue
            raw = raw[7:72]
        if not raw.lstrip().startswith("*"):
            out.append(raw.rstrip())
    return out


class Layout:
    def __init__(self, copybook: str) -> None:
        self.fields: List[Field] = []
        self.skipped: List[str] = []
        rows = []
        for text in re.split(r"\.(?=\s|$)", "\n".join(lines(copybook)).upper()):
            if m := re.match(rf"\s*(\d\d)\s+({WORD})?\s*(.*)$", " ".join(text.split())):
                if m[1] not in ("66", "88"):  # Names for values, which take no room.
                    rows.append((int(m[1]), m[2] or "FILLER", m[3]))
        self.size = self._read(rows, 0, len(rows), 0, "")

    def _read(self, rows: List[Any], start: int, end: int, at: int, more: str) -> int:
        i = start
        while i < end:
            level, name, how = rows[i]
            until = next((j for j in range(i + 1, end) if rows[j][0] <= level), end)
            if name == "REDEFINES" or "REDEFINES " in how:
                self.skipped.append(name)
                i = until
                continue
            if "DEPENDING" in how or re.search(r"\bCOMP(?:UTATIONAL)?-[12]\b", how):
                raise ValueError(f"{name} has a size or a kind that this can't read: {how}")
            times = int(m[1]) if (m := re.search(r"\bOCCURS (\d+)", how)) else 1
            for n in range(times):
                mark = f"{more}-{n + 1}" if times > 1 else more
                at = self._read(rows, i + 1, until, at, mark) if until > i + 1 else self._one(name + mark, how, at)
            i = until
        return at

    def _one(self, name: str, how: str, at: int) -> int:
        m = re.search(r"\bPIC(?:TURE)?(?: IS)? (\S+)", how)
        if not m:
            raise ValueError(f"{name} has no picture.")
        picture = re.sub(r"(.)\((\d+)\)", lambda x: x[1] * int(x[2]), m[1])
        if "SEPARATE" in how or not re.fullmatch(r"S?9*V?9*|[XA]+", picture):
            raise ValueError(f"{name} has a picture that this can't read: {m[1]}")
        digits, point, signed = picture.count("9"), len(picture.split("V")[1]) if "V" in picture else 0, picture.startswith("S")
        if not digits:
            kind, size = "text", len(picture)
        elif re.search(r"\b(?:COMP(?:UTATIONAL)?-3|PACKED-DECIMAL)\b", how):
            kind, size = "packed", digits // 2 + 1
        elif re.search(r"\b(?:COMP(?:UTATIONAL)?(?:-[45])?|BINARY)\b", how):
            kind, size = "binary", 2 if digits < 5 else 4 if digits < 10 else 8
        else:
            kind, size = "digits", digits
        if not name.startswith("FILLER"):
            self.fields.append(Field(name, at, size, kind, digits, point, signed))
        return at + size

    def read(self, raw: bytes, code: str = "cp037") -> Dict[str, Any]:
        if len(raw) != self.size:
            raise ValueError(f"The record has {len(raw)} bytes, and the copybook describes {self.size}.")
        return {f.name: self._value(f, raw[f.at : f.at + f.size], code) for f in self.fields}

    def rows(self, raw: bytes, code: str = "cp037") -> Iterator[Dict[str, Any]]:
        """All records of a file whose records are equally long, as it comes from a binary transfer."""
        if len(raw) % self.size:
            raise ValueError(f"{len(raw)} bytes aren't a whole number of records of {self.size}. Was it sent as text? Then the numbers in it are broken.")
        for at in range(0, len(raw), self.size):
            yield self.read(raw[at : at + self.size], code)

    @staticmethod
    def _value(f: Field, raw: bytes, code: str) -> Any:
        if f.kind == "text":
            return raw.decode(code).rstrip(" \0")
        if f.kind == "binary":
            whole = int.from_bytes(raw, "big", signed=f.signed)
        else:
            if f.kind == "packed":
                text, sign = raw.hex()[:-1], raw.hex()[-1]
            else:  # The sign sits in the first half of the last byte.
                text, sign = "".join(b.to_bytes(1, "big").hex()[1] for b in raw), raw[-1:].hex()[0]
                if any(b >> 4 != 15 for b in raw[:-1]):
                    raise ValueError(f"{f.name} holds no number: {raw.hex()}")
            if not text.isdigit() or sign not in "abcdef":
                raise ValueError(f"{f.name} holds no number: {raw.hex()}")
            whole = -int(text) if sign in "bd" else int(text)
        return Decimal(whole).scaleb(-f.point) if f.point else whole


def outline(source: str) -> Dict[str, Any]:
    """What a program is made of. `unused` is a place to look and no order to delete: a name can also be reached in ways that no reader sees."""
    text = re.sub(r"\"[^\"\n]*\"|'[^'\n]*'", lambda m: m[0] if re.fullmatch(rf"[\"']{WORD}[\"']", m[0]) else '""', "\n".join(lines(source)).upper())
    name = m[1] if (m := re.search(rf"\bPROGRAM-ID\.\s+({WORD})", text)) else "?"
    body = re.split(r"\bPROCEDURE DIVISION\b[^.]*\.", text, maxsplit=1)
    steps = [m[1] for m in re.finditer(rf"(?m)^ ?({WORD})(?: SECTION)?\.\s*$", body[-1])] if len(body) > 1 else []
    steps = [s for s in steps if s not in ("EXIT", "GOBACK", "CONTINUE", "END-IF", "END-PERFORM", "END-EVALUATE", "END-EXEC")]
    used: Set[str] = set()
    for m in re.finditer(rf"\b(?:PERFORM|GO TO|THRU|THROUGH)\s+({WORD})", body[-1]):
        used.add(m[1])
    for m in re.finditer(rf"\bPERFORM\s+({WORD})\s+(?:THRU|THROUGH)\s+({WORD})", body[-1]):
        if m[1] in steps and m[2] in steps:
            used.update(steps[steps.index(m[1]) : steps.index(m[2]) + 1])
    return {
        "program": name, "lines": len([x for x in text.splitlines() if x.strip()]), "steps": steps,
        "calls": sorted(set(re.findall(rf"\bCALL\s+[\"']({WORD})[\"']", text))), "files": sorted(set(re.findall(rf"\bSELECT\s+(?:OPTIONAL\s+)?({WORD})", body[0]))), "copybooks": sorted(set(re.findall(rf"\bCOPY\s+({WORD})", text))),
        "database": dict(Counter(re.findall(r"\bEXEC\s+(SQL|CICS)\b", text))), "unused": [s for s in steps[1:] if s not in used],
    }  # fmt: skip
