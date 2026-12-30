"""Whether it still behaves as it did. The state of a good week is kept, and each new week is held against it. What is watched costs nothing to
measure: how often it doesn't know, how long its answers are, how many it had to hold back."""

from __future__ import annotations

from math import erfc, sqrt
from typing import List, Sequence, Tuple

import numpy as np


def moved(before: Sequence[float], now: Sequence[float], parts: int = 10) -> float:
    """Population stability index. Below .1 nothing happened, above .25 the numbers come from somewhere else. It needs some hundred on each side."""
    if min(len(before), len(now)) < 5 * parts:
        raise ValueError(f"That takes at least {5 * parts} on each side.")
    edges = np.unique(np.quantile(before, np.linspace(0, 1, parts + 1)[1:-1]))
    a, b = (np.bincount(np.searchsorted(edges, x, side="right"), minlength=len(edges) + 1) / len(x) for x in (before, now))
    a, b = np.maximum(a, 1e-4), np.maximum(b, 1e-4)
    return float(((b - a) * np.log(b / a)).sum())


def share(before: Tuple[int, int], now: Tuple[int, int]) -> float:
    """How likely such a change in a share is by luck, for (how many, of how many) then and now."""
    (a, n), (b, m) = before, now
    both = (a + b) / (n + m)
    spread = sqrt(both * (1 - both) * (1 / n + 1 / m))
    return 1.0 if spread == 0 else erfc(abs(a / n - b / m) / spread / sqrt(2))


def alarms(before: Sequence[Tuple[bool, int]], now: Sequence[Tuple[bool, int]]) -> List[str]:
    """What changed, for answers given as (known, words). Nothing is said for a change that luck explains."""
    out = []
    known = [(sum(k for k, _ in x), len(x)) for x in (before, now)]
    if share(known[0], known[1]) < 0.01:
        out.append(f"It knows {known[1][0] / known[1][1]:.0%} of the answers now, and {known[0][0] / known[0][1]:.0%} before.")
    if moved([w for _, w in before], [w for _, w in now]) > 0.25:
        out.append(f"Its answers have {np.median([w for _, w in now]):.0f} words now, and {np.median([w for _, w in before]):.0f} before.")
    return out
