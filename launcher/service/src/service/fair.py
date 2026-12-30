"""Does it treat everybody alike, and what did it decide by? A line without a difference means that none was found in these cases, and not that there is none."""

from __future__ import annotations

from math import comb
from typing import Any, Callable, Dict, List, Mapping, Sequence, Tuple

Case = Mapping[str, Any]


def exact(a: int, n: int, b: int, m: int) -> float:
    """How likely a gap like a of n against b of m is by chance alone (Fisher's exact test, both sides)."""
    ways = lambda k: comb(n, k) * comb(m, a + b - k)  # noqa: E731
    return sum(w for k in range(max(0, a + b - m), min(n, a + b) + 1) if (w := ways(k)) <= ways(a)) / comb(n + m, a + b)


def between(cases: Sequence[Case], group: str, yes: Callable[[Case], bool], least: int = 30) -> List[Dict[str, Any]]:
    """Each group against all the others. For wrongful refusals, give only the cases that should have been a yes: then the rates say who is refused wrongly."""
    names = sorted({str(c[group]) for c in cases})
    out = []
    for name in names:
        own, rest = [yes(c) for c in cases if str(c[group]) == name], [yes(c) for c in cases if str(c[group]) != name]
        line: Dict[str, Any] = {"group": name, "cases": len(own), "rate": sum(own) / len(own), "others": sum(rest) / len(rest) if rest else None}
        if min(len(own), len(rest)) < least:
            line["say"] = "too few cases to say"
        else:  # With many groups one of them stands out by luck, so the bar rises with their number.
            line["chance"] = exact(sum(own), len(own), sum(rest), len(rest))
            line["say"] = "treated differently" if line["chance"] < 0.05 / len(names) else "no difference found"
        out.append(line)
    return out


def swapped(decide: Callable[[Case], Any], cases: Sequence[Case], field: str, values: Sequence[Any]) -> List[Tuple[Case, Dict[Any, Any]]]:
    """The same case with only this one thing changed, such as the name. Whatever comes back here was decided by it. Let a model answer without chance (temperature 0) for this."""
    out = []
    for case in cases:
        said = {value: decide({**case, field: value}) for value in values}
        if len({repr(s) for s in said.values()}) > 1:
            out.append((case, said))
    return out


def why(decide: Callable[[Case], Any], case: Case, others: Sequence[Case]) -> List[Tuple[str, float]]:
    """What this decision hung on: how often it turns when one field is taken from another case. It explains the decision and not the world."""
    said = decide(case)
    turns = {field: sum(decide({**case, field: o[field]}) != said for o in others) / len(others) for field in case}
    return sorted(((field, share) for field, share in turns.items() if share), key=lambda t: -t[1])
