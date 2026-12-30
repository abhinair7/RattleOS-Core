"""A comparison of two groups that says no where the numbers can't carry it. An agent may call it, and gets a refusal in words instead of a result that only looks
like one. For your own tools: wrap each as a Tool, refuse with Unsound, and give one that computes for hours a `dear`."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from math import comb
import random
from statistics import mean
from typing import Any, Dict, List, Mapping, Sequence, Set


class Unsound(ValueError):
    """This comparison wouldn't mean what somebody would read in it."""


def compare(rows: Sequence[Mapping[str, Any]], value: str, group: str, unit: str, batch: str = "", least: int = 3) -> Dict[str, Any]:
    """`unit` is what was really repeated: the patient, the animal, the shop. A thousand cells of one mouse are one mouse, so they are averaged first. `batch` is the
    run or the day. The chance is worked out by dealing the units into the groups anew (permutation), so it takes no bell curve for granted."""
    names = sorted({str(r[group]) for r in rows})
    if len(names) != 2:
        raise Unsound(f"It takes two groups, and here are {len(names)}: {', '.join(names[:6])}.")
    held: Dict[str, Dict[str, List[float]]] = {n: defaultdict(list) for n in names}
    runs: Dict[str, Set[str]] = defaultdict(set)
    for r in rows:
        held[str(r[group])][str(r[unit])].append(float(r[value]))
        if batch:
            runs[str(r[batch])].add(str(r[group]))
    one, two = ([mean(v) for v in held[n].values()] for n in names)
    if min(len(one), len(two)) < least:
        raise Unsound(f"{names[0]} has {len(one)} and {names[1]} has {len(two)} of {unit}. It takes at least {least} in each. More rows of the same {unit} don't help.")
    if batch and not any(len(g) == 2 for g in runs.values()):
        raise Unsound(f"No {batch} holds both groups, so nobody can tell the group from the {batch}.")
    if set(held[names[0]]) & set(held[names[1]]):
        raise Unsound(f"Some {unit} are in both groups. Compare each with itself instead.")
    both, n, gap = one + two, len(one), mean(two) - mean(one)
    total = sum(both)

    def apart(first: Sequence[int]) -> bool:
        part = sum(both[i] for i in first)
        return abs((total - part) / (len(both) - n) - part / n) >= abs(gap) - 1e-12

    ways = comb(len(both), n)
    if ways <= 50_000:
        p = sum(map(apart, combinations(range(len(both)), n))) / ways
    else:
        deal = random.Random(1)
        p = (1 + sum(apart(deal.sample(range(len(both)), n)) for _ in range(20_000))) / 20_001
    lowest = (2 if len(one) == len(two) else 1) / ways
    note = f"With so few {unit} it can't get below {lowest:.2f}, whatever the difference." if lowest > .05 else ""
    return {"groups": {names[0]: {"n": len(one), "mean": mean(one)}, names[1]: {"n": len(two), "mean": mean(two)}}, "difference": gap, "chance": p, "note": note}


def among_many(chances: Sequence[float]) -> List[float]:
    """The same after asking many questions at once (Benjamini and Hochberg). Of all that stay below .05, about one in twenty is still luck."""
    order, out, low = sorted(range(len(chances)), key=lambda i: -chances[i]), [0.0] * len(chances), 1.0
    for back, i in enumerate(order):
        low = min(low, chances[i] * len(chances) / (len(chances) - back))
        out[i] = low
    return out
