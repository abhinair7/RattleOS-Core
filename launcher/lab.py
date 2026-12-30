"""Pasted results of a laboratory beside the limits that hold for them: what is over, and where "not detected" says nothing, since the laboratory couldn't see as
low as the limit. Units are brought together first, for a milligram beside a microgram is the oldest mistake there is."""

import re

from . import pasted
from .colleagues import count

LIMIT = r"(?:limit|criteri(?:a|on)|standard|(?:screening|action|cleanup|regulatory) (?:level|limit|value|standard|goal)|rsl|mcl|guideline|threshold)"
COLUMNS = {"sample": r"sample(?:[ _]?(?:id|name|no|number|location))?|location|well|boring|station", "what": r"analyte|parameter|compound|substance|constituent|chemical|contaminant", "result": r"result|value|concentration", "limit": LIMIT,
           "unit": r"units?", "limit_unit": LIMIT + r"[ _]units?", "low": r"rl|pql|loq|mrl|lod|mdl|(?:reporting|quantitation|detection) limit", "flag": r"q|qual(?:ifier)?s?|flags?|lab (?:flag|qualifier)"}
SIZES = {"ng/l": ("l", .001), "ug/l": ("l", 1), "mg/l": ("l", 1e3), "g/l": ("l", 1e6), "ng/kg": ("kg", .001), "ug/kg": ("kg", 1), "ug/g": ("kg", 1e3), "mg/kg": ("kg", 1e3), "g/kg": ("kg", 1e6), "ppt": ("", .001), "ppb": ("", 1), "ppm": ("", 1e3)}


def factor(one, other):
    """What a number in `one` is multiplied by to stand in `other`, or None if the two can't be compared."""
    one, other = (u.casefold().replace("µ", "u").replace("μ", "u").replace(" ", "") for u in (one, other))
    if one == other or not one or not other:
        return 1.0
    a, b = SIZES.get(one), SIZES.get(other)
    return a[1] / b[1] if a and b and (a[0] == b[0] or not a[0] or not b[0]) else None  # ppm is mg/kg in soil and mg/l in water.


def number(text):
    m = re.search(r"\d[\d,]*(?:\.\d+)?(?:e[+-]?\d+)?|\.\d+", str(text), re.I)
    return float(m[0].replace(",", "")) if m else None


def judge(r):
    """(what: over, blind, odd or fine; how many times the limit; why)"""
    size, least = factor(r["unit"], r["limit_unit"] or r["unit"]), None
    if span := re.fullmatch(r"\s*([\d.]+)\s*(?:-|–|to)\s*([\d.]+)\s*", r["limit"]):  # Such as the pH of water
        least, most = float(span[1]), float(span[2])
    else:
        most = number(r["limit"])
    value, flags = number(r["result"]), f"{r['flag']} {re.sub(r'[^A-Za-z ]', ' ', r['result'])}".upper().split()
    if most is None:
        return "odd", 0, "It has no limit beside it"
    if size is None:
        return "odd", 0, f"{r['unit']} can’t be held against {r['limit_unit']}"
    if "U" in flags or "ND" in flags or "<" in r["result"] or re.search(r"(?i)not detected|non.?detect", r["result"]):
        low = value if value is not None else number(r["low"])
        if low is None:
            return "blind", 0, "Not detected, and nobody says how low the laboratory could see"
        return ("blind", 0, f"Not detected, but the laboratory only sees from {low:g} {r['unit']} up, and the limit is {most:g} {r['limit_unit'] or r['unit']}") if low * size > most else ("fine", 0, "")
    if value is None:
        return "odd", 0, "It has no number"
    if value * size > most or least is not None and value * size < least:
        more = "".join(f", {why}" for flag, why in (("J", "which the laboratory only estimated"), ("B", "and the laboratory found it in its own blank too")) if flag in flags)
        return "over", value * size / most if most else 0, f"{value:g} {r['unit']}, and the limit is {r['limit']} {r['limit_unit'] or r['unit']}{more}"
    return "fine", 0, ""


def answer(text):
    rows = pasted.rows(text, COLUMNS, may=("unit", "limit_unit", "low", "flag"), least=1)
    if not rows:
        return None
    said = [(*judge(r), f"{r['what']} in {r['sample']}") for r in rows]
    over, blind, odd = (sorted((s for s in said if s[0] == kind), key=lambda s: -s[1]) for kind in ("over", "blind", "odd"))
    if over:
        say = f"{count(len(over), 'result')} of {len(rows)} {'is' if len(over) == 1 else 'are'} outside the limit." + (f" The worst is {over[0][3]}, at {over[0][1]:.1f} times the limit." if over[0][1] > 1 else "")
    else:
        say = f"None of the {count(len(rows), 'result')} is over its limit." if not blind and not odd else f"Nothing is over its limit, but {len(blind) + len(odd)} of {len(rows)} can’t be judged."
    more = f"For {count(len(blind), 'result')}, “not detected” says nothing. Ask the laboratory to repeat {'it' if len(blind) == 1 else 'them'} with a lower reporting limit, before the samples are too old." if blind else \
        "Look next at the blank and the double sample. If they are off, so are these." if over else "Keep this beside the report of the laboratory."
    return {"id": "lab", "drawer": None, "say": say, "more": more, "rows": [[f"{word}: {s[3]}", s[2]] for word, part in (("Over", over), ("Can’t say", blind), ("Look at", odd)) for s in part][:14], "asks": ["How do I read lab results from soil samples?"],
            "how": "Each line is held against the limit that you pasted, in the same unit. Whether these are the right limits for this place and its use, the licensed professional decides."}
