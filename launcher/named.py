"""The company's own names, put right in what was heard. A speech model never saw them, so "Halgrim Steele" is what it makes of Hallgrim Steel.

Only a phrase that is close to one name and to no other is changed. Numbers, and words that decide something, are never touched.
"""

import re

from .voice import NUM, compact

WORD = re.compile(r"[^\W_]+(?:['’&.-][^\W_]+)*")
KEEP = re.compile(r"\d|\b(?:no|yes|ok|okay|confirm|not|never|without|except|and|or|but|if|cancel|stop|start|restart|resume|ship|send|approve|delete|set|change|add|new|order|orders|to|for|from|the|a|an|" + "|".join(NUM) + r")\b", re.I)
FIRST = re.compile(r"\s*(?:please )?(?:add|create|register|enter|set up|new)\b", re.I)  # A new name is spelled as it was heard.


def apart(a, b, most):
    """How many letters have to change, or None if it is more than `most`."""
    if abs(len(a) - len(b)) > most:
        return None
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        before, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (x != y))
        if min(row) > most:
            return None
    return row[-1] if row[-1] <= most else None


def closest(phrase, one, names):
    """(how far, the name as it should stand) for the only name that this can be, else None."""
    found, key = [], compact(phrase)
    for name in names:
        for ending in ("", "s") if key.endswith("s") else ("",):  # "torque sensors" is more than one torque sensor.
            whole = compact(name) + ending
            far = apart(key, whole, int(len(whole) * (0.15 if one else 0.25)))
            if far is not None:
                found.append((far / len(whole), name + ending, name))
    found.sort()
    if not found or any(f[2] != found[0][2] and f[0] - found[0][0] < 0.1 for f in found):
        return None
    return found[0][:2]


def named(text, names):
    if len(text) > 2000 or FIRST.match(text):
        return text
    known = [n for n in dict.fromkeys(names) if len(compact(n)) >= 6 and not re.search(r"\d", n)]
    exact, words, picks = {n.casefold() for n in known}, list(WORD.finditer(text)), []
    longest = max((len(WORD.findall(n)) for n in known), default=0) + 1
    for size in range(1, longest + 1):
        for i in range(len(words) - size + 1):
            start, end = words[i].start(), words[i + size - 1].end()
            if words[i + size - 1][0][-2:] in ("'s", "’s"):  # What belongs to Hallgrim Steel keeps its ending.
                end -= 2
            phrase = text[start:end]
            if KEEP.search(phrase) or re.search(r"[,;:!?]|\.\s", phrase):
                continue
            # One word alone is a name only if it was heard as one: it has a capital letter in the middle of a sentence.
            fits = [n for n in known if abs(len(WORD.findall(n)) - size) <= 1 and (size > 1 or len(WORD.findall(n)) > 1 or phrase[0].isupper() and i)]
            if fits and (best := closest(phrase, size == 1, fits)):
                picks.append((best[0], -size, start, end, best[1]))
    out, taken = text, []
    for far, _, start, end, name in sorted(picks):
        if any(start < b and a < end for a, b, _ in taken):
            continue
        # "Torque sensor" is a thing and "Hallgrim Steel" a name, which keeps its capitals.
        proper = all(w[0].isupper() for w in name.split())
        taken.append((start, end, name if proper or not start else name[0].lower() + name[1:]))
    for start, end, name in sorted(taken, reverse=True):
        if out[start:end].casefold() not in exact or name.casefold() in exact and all(w[0].isupper() for w in name.split()):
            out = out[:start] + name + out[end:]
    return out
