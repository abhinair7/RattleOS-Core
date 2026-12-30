"""A pasted log of steps, such as devices being put into service, claims or tickets: which step holds everything up, and what those that fail have in common.
One line for each step of each case, with when it began and ended."""

from collections import defaultdict
import csv
from datetime import datetime
import re

from .colleagues import count
from .reckon import fisher

COLUMNS = {"case": r"(?:device|case|ticket|order|claim|job|request|asset|unit)(?:[ _]?(?:id|no|number))?|id|imei|iccid|serial(?:[ _]?(?:no|number))?", "step": r"step|stage|phase|activity|task",
           "began": r"(?:start|begin|begun|began|started|created)(?:[ _]?(?:at|time|date))?|from", "ended": r"(?:end|ended|finished|completed|done)(?:[ _]?(?:at|time|date))?|to|until", "how": r"result|outcome|status|state|error"}
FAILED = re.compile(r"(?i)fail|error|time[ds]?[ -]?out|reject|refus|denied|abort|unreachable")


def when(text):
    said = str(text).strip().replace("Z", "+00:00")
    for read in (datetime.fromisoformat, lambda s: datetime.strptime(s, "%m/%d/%Y %H:%M"), lambda s: datetime.strptime(s, "%m/%d/%Y %H:%M:%S")):
        try:
            return read(said).replace(tzinfo=None)
        except ValueError:
            pass
    return None


def table(text):
    """[{case, step, seconds or None while it is open, failed, about}] of a pasted log, or None if it isn't one."""
    lines = [line for line in str(text).splitlines() if line.strip()]
    for at, line in enumerate(lines[:8]):
        mark = next((m for m in "\t;,|" if line.count(m) >= 3), None)
        head = [c.strip().casefold() for c in next(csv.reader([line], delimiter=mark))] if mark else []
        where = {k: next((i for i, c in enumerate(head) if re.fullmatch(words, c)), None) for k, words in COLUMNS.items()}
        if any(where[k] is None for k in ("case", "step", "began", "ended")):
            continue
        out = []
        for row in csv.reader(lines[at + 1:], delimiter=mark):
            if len(row) < len(head) or not (began := when(row[where["began"]])):
                continue
            ended = when(row[where["ended"]])
            if ended and ended < began:
                continue
            out.append({"case": row[where["case"]].strip(), "step": row[where["step"]].strip(), "seconds": (ended - began).total_seconds() if ended else None,
                        "failed": bool(where["how"] is not None and FAILED.search(row[where["how"]])), "about": {h: row[i].strip() for i, h in enumerate(head) if i not in where.values() and row[i].strip()}})
        return out if len(out) >= 10 else None
    return None


def spoken(seconds):
    for size, name in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= 2 * size:
            return count(round(seconds / size), name)
    return count(round(seconds), "second")


def common(rows):
    """What the failures of one step share: (column, value, failed there, cases there, failed elsewhere, cases elsewhere), if it is more than chance."""
    values, found = defaultdict(set), []
    for r in rows:
        for k, v in r["about"].items():
            values[k].add(v)
    pairs = [(k, v) for k, all_ in values.items() if 2 <= len(all_) <= 20 for v in all_]
    for k, v in pairs:
        there, rest = [r["failed"] for r in rows if r["about"].get(k) == v], [r["failed"] for r in rows if r["about"].get(k) != v]
        if there and rest and sum(there) / len(there) > sum(rest) / len(rest):
            found.append((fisher(sum(there), len(there), sum(rest), len(rest)), k, v, sum(there), len(there), sum(rest), len(rest)))
    best = min(found, default=None)
    return best[1:] if best and best[0] * len(pairs) < .05 else None  # With many columns one of them fits by luck, so the bar rises with their number.


def answer(text):
    rows = table(text)
    if not rows:
        return None
    steps = defaultdict(list)
    for r in rows:
        steps[r["step"]].append(r)
    if len(steps) < 2:
        return None
    seen = []
    for name, held in steps.items():
        times = sorted(r["seconds"] for r in held if r["seconds"] is not None)
        seen.append((sum(times), name, times, sum(r["failed"] for r in held), sum(r["seconds"] is None for r in held), held))
    seen.sort(key=lambda s: -s[0])
    whole, lines = sum(s[0] for s in seen) or 1, []
    for total, name, times, failed, still, held in seen[:10]:
        said = [f"half take under {spoken(times[len(times) // 2])}, and one in twenty over {spoken(times[min(len(times) - 1, int(.95 * len(times)))])}"] if times else []
        lines.append([name, ", ".join(said + ([f"{failed} of {len(held)} failed"] if failed else []) + ([f"{count(still, 'case')} still open"] if still else []))])
    worst = max(seen, key=lambda s: s[3] / len(s[5]))
    shared, slow = common(worst[5]) if worst[3] else None, seen[0]
    say = f"{slow[1]} holds it up: {slow[0] / whole:.0%} of all the time goes there."
    if shared:
        column, value, a, n, b, m = shared
        more = f"Look at {column} {value} first. {worst[1]} failed there {a} times out of {n}, and {b} out of {m} everywhere else. That is more than chance."
    elif worst[3]:
        more = f"{worst[1]} fails most, {worst[3]} times out of {len(worst[5])}, and nothing in this table explains it. Add a column, such as the version, the provider or the place."
    else:
        more = f"Begin with the slowest one in twenty there. They share a cause more often than the usual ones do."
    return {"id": "steps", "drawer": None, "say": say, "more": more, "rows": lines, "asks": [],
            "how": f"Worked out from the {len(rows):,} lines that you pasted, of {len({r['case'] for r in rows}):,} cases. What goes together isn’t always the cause, so try one repair on ten cases before you do it for all."}
