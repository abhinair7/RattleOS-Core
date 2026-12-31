"""Formulas of its own. It guesses hundreds, keeps the plainest that fits, and then tries to break that one on rows it hasn't seen.

The guesses have the shape that laws of nature often have: a number is others multiplied, each to some power, with or without a part that is always
there. They are fitted and chosen on the first two thirds of the rows, and the one that is chosen is judged once, on the last third. It has to beat the
usual value and a straight line there. Then the whole search runs again on shuffled numbers, which shows how often chance alone would look as good.
"""

from itertools import combinations, product
from math import exp, isfinite, log
import random
import re

POWERS = (-3, -2, -1.5, -1, -2 / 3, -.5, -1 / 3, 1 / 3, .5, 2 / 3, 1, 1.5, 2, 3)
PAIRS = (-1, .5, 1, 2)
LEAST, MOST, WIDE, SHUFFLES, SURE = 8, 400, 7, 59, .05  # The fewest and most rows, the most columns, and how often chance gets a try.
ASKS = re.compile(r"(?is)\b(?:formula|equation|law|rule of thumb)\b")


def solve(a, b):
    """The numbers x for which a·x = b, or None. Small tables only."""
    n, m = len(b), [[*row, b[i]] for i, row in enumerate(a)]
    for i in range(n):
        top = max(range(i, n), key=lambda r: abs(m[r][i]))
        if abs(m[top][i]) < 1e-12:
            return None
        m[i], m[top] = m[top], m[i]
        for r in range(n):
            if r != i and m[r][i]:
                f = m[r][i] / m[i][i]
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def fitted(rows, y):
    """Least squares: how much of each column adds up to y."""
    k = range(len(rows[0]))
    return solve([[sum(r[i] * r[j] for r in rows) for j in k] for i in k], [sum(r[i] * v for r, v in zip(rows, y)) for i in k])


def times(cols, powers, i):
    out = 1.0
    for name, p in powers:
        out *= cols[name][i] ** p
    return out


def shapes(cols, n):
    """Everything that can be multiplied before y is looked at, for the formulas with a part that is always there."""
    good = [c for c in cols if all(v > 0 for v in cols[c])]
    each = [((c, p),) for c in good for p in POWERS] + [((c, 1),) for c in cols if c not in good]
    each += [((a, p), (b, q)) for a, b in combinations(good, 2) for p, q in product(PAIRS, PAIRS)]
    return good, [(powers, [times(cols, powers, i) for i in range(n)]) for powers in each]


def guesses(cols, y, known, cut):
    """(always there, how much, powers) for every guess, fitted on the first `cut` rows."""
    good, ready = known
    if all(v > 0 for v in y[:cut]):
        logs, ly = {c: [log(v) for v in cols[c][:cut]] for c in good}, [log(v) for v in y[:cut]]
        for size in (1, 2, 3):
            for some in combinations(good, size):
                if cut < size + 3 or not (got := fitted([[1, *(logs[c][i] for c in some)] for i in range(cut)], ly)):
                    continue
                powers = tuple((c, min(POWERS, key=lambda p: abs(p - g))) for c, g in zip(some, got[1:]) if abs(g) > 1 / 6)
                if len(powers) == size:
                    yield 0.0, exp(sum(v - sum(p * logs[c][i] for c, p in powers) for i, v in enumerate(ly)) / cut), powers
    mid = sum(y[:cut]) / cut
    for powers, z in ready:
        zm = sum(z[:cut]) / cut
        if spread := sum((v - zm) ** 2 for v in z[:cut]):
            much = sum((v - zm) * w for v, w in zip(z, y[:cut])) / spread
            yield mid - much * zm, much, powers


def off(formula, cols, y, rows):
    """How far a formula is from the truth on these rows, on average."""
    base, much, powers = formula
    return sum(abs(base + much * times(cols, powers, i) - y[i]) for i in rows) / len(rows)


def chosen(cols, y, known, cut):
    """The plainest formula within a hair of the best, seen from the first rows only."""
    ranked = []
    for f in guesses(cols, y, known, cut):
        parts = 1 + len(f[2]) + bool(f[0]) + .5 * sum(p not in (-1, 1, 2, .5) for _, p in f[2])
        if cut > parts + 1 and isfinite(miss := off(f, cols, y, range(cut))):
            ranked.append((miss * (cut + parts) / (cut - parts), parts, f))
    if not ranked:
        return None, 0
    best = min(ranked)[0] * 1.05 + .002 * sum(map(abs, y[:cut])) / cut  # A part that changes next to nothing isn't worth having.
    return min((r for r in ranked if r[0] <= best), key=lambda r: (r[1], r[0]))[2], len(ranked)


def find(cols, y, seed=1):
    """{formula, guessed, unseen, usual, line, chance, held}, or None if there is too little to go on."""
    n = min(len(y), MOST)
    cols = {c: v[-n:] for c, v in list(cols.items())[:WIDE] if len(set(v[-n:])) > 2}
    y, cut = y[-n:], -(-2 * n // 3) if n > 9 else n - 3
    if n < LEAST or not cols or len(set(y)) < 3:
        return None
    known, rest = shapes(cols, n), range(cut, n)
    best, guessed = chosen(cols, y, known, cut)
    if not best:
        return None
    middle = sorted(y[:cut])[cut // 2]
    unseen, usual = off(best, cols, y, rest), sum(abs(y[i] - middle) for i in rest) / len(rest)
    names = [c for c, _ in best[2]]
    flat = fitted([[1, *(cols[c][i] for c in names)] for i in range(cut)], y[:cut]) if cut > len(names) + 1 else None
    line = sum(abs(flat[0] + sum(w * cols[c][i] for w, c in zip(flat[1:], names)) - y[i]) for i in rest) / len(rest) if flat else usual
    straight = len(best[2]) == 1 and best[2][0][1] == 1
    lucky, dice, mixed = 0, random.Random(seed), list(y)
    if good := usual and unseen < .6 * usual and (straight or unseen < .9 * line):
        for _ in range(SHUFFLES):
            dice.shuffle(mixed)
            other, _ = chosen(cols, mixed, known, cut)
            plain = sorted(mixed[:cut])[cut // 2]
            level = sum(abs(mixed[i] - plain) for i in rest) / len(rest)
            lucky += bool(other and level and off(other, cols, mixed, rest) / level <= unseen / usual)
    chance = (1 + lucky) / (1 + SHUFFLES) if good else 1
    return {"formula": best, "guessed": guessed, "unseen": unseen, "usual": usual, "line": line, "chance": chance, "held": chance <= SURE, "seen": cut, "rest": n - cut, "size": sum(abs(y[i]) for i in rest) / len(rest)}


def short(x):
    return f"{x:,.0f}" if abs(x) >= 1000 else f"{float(f'{x:.3g}'):g}"


def power(name, p):
    whole = {1: "", 2: "²", 3: "³"}
    return f"√{name}" if p == .5 else f"{name}{whole[p]}" if p in whole else f"{name}^{short(p) if p * 2 == int(p * 2) else f'({round(p * 3)}/3)'}"


def written(formula, target):
    base, much, powers = formula
    over, under = [power(c, p) for c, p in powers if p > 0], [power(c, -p) for c, p in powers if p < 0]
    lead = [] if abs(abs(much) - 1) < .01 and over else [short(abs(much))]
    main = " × ".join([*lead, *over]) + "".join(f" / {u}" for u in under)
    if not base:
        return f"{target} = {'-' if much < 0 else ''}{main}"
    return f"{target} = {short(base)} {'-' if much < 0 else '+'} {main}"


def table(text):
    """(columns of numbers, the line above them that asks) of a table that was pasted, in the order in which they stand."""
    lines = [line for line in str(text).splitlines() if line.strip()]
    mark = max("\t;|,", key=lambda m: sum(m in line for line in lines))
    rows = [[c.strip() for c in line.strip().strip("|").split(mark)] for line in lines if mark in line]
    wide = max(map(len, rows), default=0)
    rows = [r for r in rows if len(r) == wide]
    if wide < 2 or len(rows) <= LEAST:
        return {}
    out = {}
    for i, name in enumerate(rows[0]):
        try:
            got = [float(re.sub(r"[$€£%\s]", "", r[i]).replace(",", "" if mark != "," else ",")) for r in rows[1:]]
        except ValueError:
            continue
        if name and all(map(isfinite, got)):
            out[name] = got
    return out


def answer(text):
    """What somebody hears who pastes a table and asks for the formula behind it."""
    if not ASKS.search(str(text)[:400]) or len(cols := table(text)) < 2:
        return None
    asked = str(text).splitlines()[0].lower()
    target = max(cols, key=lambda c: (c.lower() in asked, list(cols).index(c)))
    y, base = cols.pop(target), {"id": "formula", "drawer": None, "asks": []}
    if not (got := find(cols, y)):
        return {**base, "say": "That is too little to go on.", "more": f"I need at least {LEAST} rows with numbers that differ.", "rows": [], "how": ""}
    said, share = written(got["formula"], target), got["unseen"] / got["size"] if got["size"] else 0
    how = (f"I tried {got['guessed']:,} formulas on the first {got['seen']} rows, kept the plainest that fits, and judged it once on the last {got['rest']}, which I hadn’t looked at. "
           "On shuffled numbers the same search shows how often chance looks as good.")
    rows = [["This formula is off by", short(got["unseen"])], ["A straight line is off by", short(got["line"])], ["The usual value is off by", short(got["usual"])]]
    if got["held"]:
        return {**base, "say": f"{said}.", "more": f"I found it in {got['seen']} rows, and on the {got['rest']} I hadn’t seen it is off by {share:.1%}. "
                f"One new case that is off by more than {max(3 * share, .01):.0%} would prove me wrong, so give me the odd ones.", "rows": rows, "how": how, "copy": said, "press": ["Copy the formula", "Copied."]}
    why = "chance finds one as good too often" if got["chance"] < 1 else "it doesn’t beat what you would guess without it"
    return {**base, "say": "No formula here holds up, so I wouldn’t plan with one.", "more": f"My best was {said}. It broke on the rows I hadn’t seen: {why}.", "rows": rows, "how": how}
