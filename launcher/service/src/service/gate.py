"""May this version go out? python -m service.gate good.json new.json: 0 lets it through, 1 stops it, in GitHub Actions, Azure DevOps or CodePipeline.

Each file holds {"cases": [{"id": "...", "right": true, "must": false, "cost": 0.002, "seconds": 1.4}], "judge": null}. Where a model marks free text, "judge"
holds its agreement with people (evaluate.agreement), because a judge that nobody checked can't stop or pass anything."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict, List

from .evaluate import chance


def slow(cases: List[Dict[str, Any]]) -> float:
    """The time that 19 of 20 answers stay under."""
    held = sorted(float(c["seconds"]) for c in cases)
    return held[min(len(held) - 1, int(0.95 * len(held)))]


def reasons(good: Dict[str, Any], new: Dict[str, Any], cost: float = 1.2, seconds: float = 1.2) -> List[str]:
    """Why it has to stay. Nothing means that it may go out."""
    before, now = ({c["id"]: c for c in x["cases"]} for x in (good, new))
    if not now or len(now) != len(new["cases"]):
        return ["There are no cases, or one stands there twice."]
    out = [f"These cases are gone: {', '.join(sorted(set(before) - set(now))[:5])}."] if set(before) - set(now) else []  # Leaving out a hard case is the easiest way to a better score.
    if new.get("judge") is not None and new["judge"] < 0.6:
        out.append(f"The judge agrees too little with people ({new['judge']:.2f}). Mark these by hand.")
    out += [f"{c['id']} has to be right every time, and isn't." for c in now.values() if c.get("must") and not c["right"]]
    both = [i for i in before if i in now]
    lost, won = ([i for i in both if a[i]["right"] and not b[i]["right"]] for a, b in ((before, now), (now, before)))
    if len(lost) > len(won) and chance([before[i]["right"] for i in both], [now[i]["right"] for i in both]) < 0.1:
        out.append(f"It lost {len(lost)} cases and won {len(won)}, such as {', '.join(lost[:3])}. That is more than chance.")
    if both:
        old, fresh = [before[i] for i in both], [now[i] for i in both]
        if sum(c["cost"] for c in fresh) > cost * sum(c["cost"] for c in old):
            out.append(f"The same cases cost {sum(c['cost'] for c in fresh):.4f} now, and {sum(c['cost'] for c in old):.4f} before.")
        if slow(fresh) > seconds * slow(old):
            out.append(f"It takes up to {slow(fresh):.1f} seconds now, and {slow(old):.1f} before.")
    return out


def main(good: Path, new: Path) -> int:
    try:
        why = reasons(*(json.loads(p.read_text(encoding="utf-8")) for p in (good, new)))
    except (OSError, ValueError, KeyError, TypeError) as error:
        why = [f"It couldn't be compared: {error}"]  # What can't be checked doesn't go out.
    print("\n".join(why) or "It may go out.")
    return int(bool(why))


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
