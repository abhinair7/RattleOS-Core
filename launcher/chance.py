"""The questions that trading firms ask in their exams: games, chances, bets, options, number series and mental arithmetic.

Every answer is worked out exactly, with whole fractions wherever that is possible. No model takes part and nothing is looked up, so a question
with other numbers is as easy as the known one. tests/test_chance.py plays the games or counts every case to check.
"""

from fractions import Fraction as Q
import ast
from functools import lru_cache
from math import ceil, comb, exp, factorial, isqrt, log, perm, pi, sqrt
import operator
import re
from statistics import NormalDist

NORMAL = NormalDist()
SMALL = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
SMALL.update(thirty="30", forty="40", fifty="50", hundred="100", thousand="1000", once="1 time", twice="2 times", thrice="3 times", half="50%", ones="1s", twos="2s", threes="3s", fours="4s", fives="5s", sixes="6s")
RANKS = {"ace": 4, "king": 4, "queen": 4, "jack": 4, "heart": 13, "spade": 13, "diamond": 13, "club": 13, "red": 26, "black": 26, "face card": 12, "picture card": 12}
ASKED = r"chance|probab|odds|likel|how often"
EXPECT = r"expect|average|on average|mean number|how many|how long"


def plain(text):
    text = " ".join(str(text).lower().replace("’", "'").replace("−", "-").split())
    text = re.sub(r"\b(?:" + "|".join(SMALL) + r")\b", lambda m: SMALL[m[0]], text)
    text = re.sub(r"\ban? (?=(?:fair |biased |normal |standard |regular |\d+-sided |6-sided )*(?:die|dice|coin)\b)", "1 ", text)
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)


def tell(x, digits=4):
    """A number as people read it: whole, or as a decimal."""
    if x == int(x):
        return f"{int(x):,}"
    return f"{float(x):,.{digits}f}".rstrip("0").rstrip(".") if abs(x) >= .001 else f"{float(x):.3g}"


def part(p):
    """A chance: the percentage, and the fraction if it is a short one."""
    p = Q(p) if not isinstance(p, float) else p
    said = f"{float(p) * 100:.4g}%" if p < 1 or p == 1 else "100%"
    return f"{p.numerator}/{p.denominator}, or {said}" if isinstance(p, Q) and 1 < p.denominator <= 100_000 else said


def whole(x):
    return f"{tell(x)}" + (f" ({x.numerator}/{x.denominator})" if isinstance(x, Q) and 1 < x.denominator <= 100_000 else "")


def limits(text, after=""):
    """"At least 2", "more than 2", "exactly 2": the test for a count, and how it is said."""
    m = re.search(rf"(at least|at most|more than|fewer than|less than|exactly|no more than|no fewer than|greater than|higher than|lower than|bigger than|smaller than|over|above|under|below)? ?(\d+)(?: or (more|less|fewer|higher|lower))?{after}", text)
    if not m:
        return None
    n, how = int(m[2]), m[1] or ("at least" if m[3] in ("more", "higher") else "at most" if m[3] else "exactly")
    how = {"no more than": "at most", "no fewer than": "at least", **dict.fromkeys(("fewer than", "lower than", "smaller than", "under", "below"), "less than"), **dict.fromkeys(("greater than", "higher than", "bigger than", "over", "above"), "more than")}.get(how, how)
    return {"at least": lambda x: x >= n, "at most": lambda x: x <= n, "more than": lambda x: x > n, "less than": lambda x: x < n, "exactly": lambda x: x == n}[how], f"{how} {n}", m


def mentioned(text):
    return set(re.findall(r"\d+", text.replace(",", "")))


# Mental arithmetic

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg}


def work_out(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Q(str(node.value))
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
        return OPS[type(node.op)](work_out(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        a, b = work_out(node.left), work_out(node.right)
        if isinstance(node.op, ast.Pow) and (b.denominator != 1 or abs(b) > 400 or abs(a) > 10 ** 6):
            raise ValueError
        return OPS[type(node.op)](a, b)
    raise ValueError


def arithmetic(t):
    m = re.fullmatch(r"(?:what(?:'s| is)|how much is|calculate|compute|work out)? ?(.+?) ?(?:equal|=)?[?.=]*", t)
    s = re.sub(r" (?:as|in) (?:a |an )?(percentage|percent|decimal)$", "", m[1]) if m else ""
    percent = bool(m) and bool(re.search(r"percent(?:age)?$", m[1])) and s != m[1]
    if r := re.fullmatch(r"(?:the )?square root of (\d+(?:\.\d+)?)", s):
        x = Q(r[1])
        root = Q(isqrt(x.numerator), isqrt(x.denominator))
        return ("arithmetic", f"{tell(root) if root * root == x else f'{sqrt(x):.6g}'}.", [], "")
    for a, b in ((r"(\d+(?:\.\d+)?)(?:%| ?percent) of ", r"\1/100*"), (r"(\d+)/(\d+) of ", r"\1/\2*"), (r"to the power of|\^", "**"), (r" squared", "**2"), (r" cubed", "**3"), (r"(?<=[\d)])\s*[x×]\s*(?=[\d(])|times|multiplied by", "*"),
                 (r"÷|divided by|over", "/"), (r"plus", "+"), (r"minus", "-"), (r"(\d)%", r"\1/100")):
        s = re.sub(a, b, s)
    if not re.fullmatch(r"[\d\s.+\-*/()]+", s) or not re.search(r"\d\)?\s*[+\-*/]+\s*[\d(]", s) or re.fullmatch(r"\d{4}-\d\d?-\d\d?|\d\d?/\d\d?/\d{2,4}|[\d\s-]{7,}", s) or len(s) > 200:
        return None
    try:
        x = work_out(ast.parse(s.strip(), mode="eval").body)
    except (ValueError, SyntaxError, ZeroDivisionError, RecursionError):
        return None
    if percent:
        return ("arithmetic", f"{tell(x * 100, 6)}%.", [], "")
    exact = tell(x, 10)
    short = re.fullmatch(r"-?[\d,]+(?:\.\d{1,6})?", exact)  # A fraction beside 14,339.5 helps nobody.
    return ("arithmetic", f"{exact}{'' if short or not 1 < x.denominator <= 10_000 else f', or {x.numerator}/{x.denominator}'}.", [], "")


# Number series

@lru_cache(4)
def primes(n):
    found = []
    k = 2
    while len(found) < n:
        if all(k % p for p in found if p * p <= k):
            found.append(k)
        k += 1
    return found


def row(a, deep=0):
    """The next number and the rule, the simplest one first. A rule counts only if it says at least one number more than it was made from."""
    n, d = len(a), [y - x for x, y in zip(a, a[1:])]
    if n >= 3 and len(set(d)) == 1:
        return a[-1] + d[0], f"Each step adds {tell(d[0])}." if d[0] >= 0 else f"Each step takes away {tell(-d[0])}."
    if n >= 3 and all(a) and len({y / x for x, y in zip(a, a[1:])}) == 1:
        return a[-1] * a[1] / a[0], f"Each number is the last one times {tell(a[1] / a[0]) if a[1] / a[0] >= 1 or a[1] / a[0] < 0 else a[1] / a[0]}."
    if n >= 4 and a[0] > 0 and all(x.denominator == 1 for x in a) and a[-1] < 10_000:
        ps = primes(1300)
        if a[0] in ps and a == ps[ps.index(a[0]):][:n]:
            return Q(ps[ps.index(a[0]) + n]), "They are the primes."
        r = [y / x for x, y in zip(a, a[1:])]
        if len(set(y - x for x, y in zip(r, r[1:]))) == 1:
            return a[-1] * (2 * r[-1] - r[-2]), f"It is multiplied by {', '.join(tell(x) for x in r[:3])} and so on."
    e = [y - x for x, y in zip(d, d[1:])]
    if n >= 4 and len(set(e)) == 1:
        return a[-1] + d[-1] + e[-1], f"The steps grow by {tell(e[0])} each time." if e[0] > 0 else f"The steps shrink by {tell(-e[0])} each time."
    if n >= 4 and a[1] != a[0]:  # a' = pa + q
        p = d[1] / d[0]
        q = a[1] - p * a[0]
        if all(y == p * x + q for x, y in zip(a, a[1:])) and p.denominator <= 4:
            return p * a[-1] + q, f"Each number is the last one times {tell(p)}, {'plus' if q > 0 else 'minus'} {tell(abs(q))}."
    if n >= 5 and (det := a[1] * a[1] - a[0] * a[2]):  # a'' = pa' + qa
        p, q = (a[1] * a[2] - a[0] * a[3]) / det, (a[1] * a[3] - a[2] * a[2]) / det
        if all(z == p * y + q * x for x, y, z in zip(a, a[1:], a[2:])) and p.denominator == q.denominator == 1:
            return p * a[-1] + q * a[-2], "Each number is the sum of the two before it." if p == q == 1 else f"Each number is {tell(p)} times the last one {'plus' if q > 0 else 'minus'} {tell(abs(q))} times the one before."
    f = [y - x for x, y in zip(e, e[1:])]
    if n >= 5 and len(set(f)) == 1:
        return a[-1] + d[-1] + e[-1] + f[-1], "The steps between the steps grow evenly, as with cubes."
    if n >= 6 and (one := row(a[n % 2::2], 2)) and row(a[1 - n % 2::2], 2):
        return one[0], f"Two series take turns. The one that is next: {one[1][0].lower()}{one[1][1:]}"
    if n >= 5:  # Two kinds of steps take turns: times 2, plus 3, times 2, plus 3.
        for i in (0, 1):
            by, plus = {y / x for x, y in list(zip(a, a[1:]))[i::2] if x}, set(d[1 - i::2])
            if len(by) == len(plus) == 1:
                times, more = by.pop(), plus.pop()
                return (a[-1] * times if (n - 1) % 2 == i else a[-1] + more), f"Times {tell(times)} and {'plus' if more > 0 else 'minus'} {tell(abs(more))} take turns."
    if deep < 2 and n >= 4:  # The squares or cubes of a simpler series.
        for k, name in ((2, "squares"), (3, "cubes")):
            roots = [Q(round(abs(float(x)) ** (1 / k))) for x in a]
            if all(r ** k == x for r, x in zip(roots, a)) and (one := row(roots, 2)):
                return one[0] ** k, f"They are the {name} of {', '.join(tell(x) for x in roots[:4])}. {one[1]}"
    if deep < 1 and n >= 5 and (step := row(d, deep + 1)):
        return a[-1] + step[0], f"Look at the steps between them. {step[1]}"
    return None


def series(t):
    if not re.search(r"\bnext\b|series|sequence|continue|comes after|missing number", t):
        return None
    found = re.search(r"-?\d+(?:\.\d+|/\d+)?(?:\s*(?:,|;|and)\s*-?\d+(?:\.\d+|/\d+)?){3,}", t)
    if not found:
        return None
    raw = re.findall(r"-?\d+(?:\.\d+|/\d+)?", found[0])
    said = re.sub(r"(.)\1*", lambda m: f"{len(m[0])}{m[1]}", raw[0])
    if len(raw) >= 3 and all(re.sub(r"(.)\1*", lambda m: f"{len(m[0])}{m[1]}", x) == y for x, y in zip(raw, raw[1:])) and said:
        return "series", re.sub(r"(.)\1*", lambda m: f"{len(m[0])}{m[1]}", raw[-1]) + ".", [("Rule", "Each number says out loud what stands in the last one.")], ""
    if all("/" in x for x in raw):
        top, low = (row([Q(x.split("/")[i]) for x in raw]) for i in (0, 1))
        got = top and low and (f"{tell(top[0])}/{tell(low[0])}", f"Above: {top[1]} Below: {low[1]}")
    else:
        got = row([Q(x) for x in raw])
        got = got and (tell(got[0]), got[1])
    if not got:
        return "series", "I see no rule that holds for all of these.", [], "I only name a rule that also explains at least one number it wasn’t made from. One or two more numbers would help."
    return "series", f"{got[0]}.", [("Rule", got[1])], "Any row of numbers can go on in many ways. This is the simplest rule that fits all of them."


# Coins

def run(pattern, p):
    """The expected number of flips until a pattern: one over its chance, plus the same for each beginning that is also its end."""
    chance = {"h": p, "t": 1 - p}
    total = Q(0)
    for k in range(1, len(pattern) + 1):
        if pattern[:k] == pattern[-k:]:
            each = Q(1)
            for c in pattern[:k]:
                each *= chance[c]
            total += 1 / each
    return total


def solve(rows):
    """Linear equations in fractions. Each row holds the factors, and at its end the result."""
    n = len(rows)
    for i in range(n):
        at = next(j for j in range(i, n) if rows[j][i])
        rows[i], rows[at] = rows[at], rows[i]
        rows[i] = [x / rows[i][i] for x in rows[i]]
        for j in range(n):
            if j != i and rows[j][i]:
                rows[j] = [x - rows[j][i] * y for x, y in zip(rows[j], rows[i])]
    return [r[-1] for r in rows]


def race(one, two, p):
    """The chance that the first pattern shows up before the second."""
    states = sorted({w[:k] for w in (one, two) for k in range(len(w))}, key=lambda s: (len(s), s))
    rows = []
    for s in states:
        line = [Q(int(s == other)) for other in states] + [Q(0)]
        for c, chance in (("h", p), ("t", 1 - p)):
            now = s + c
            while now not in states and now not in (one, two):
                now = now[1:]
            if now == one:
                line[-1] += chance
            elif now != two:
                line[states.index(now)] -= chance
        rows.append(line)
    return solve(rows)[states.index("")]


def patterns(t):
    out = [m[0].replace("-", "") for m in re.finditer(r"\b[ht](?:-?[ht]){1,9}\b", t)]
    out += ["".join(w[0] for w in re.findall(r"heads?|tails?", m[0])) for m in re.finditer(r"\b(?:heads?|tails?)(?:(?:,| then| and then|-)? (?:heads?|tails?))+\b", t)]
    out += [m[2][0] * int(m[1]) for m in re.finditer(r"\b(\d+) (?:consecutive |straight |successive )?(heads?|tails?)(?: in a row| in succession|(?<=x))?", t) if re.search(r"in a row|consecutive|straight|succession|successive", m[0])]
    out += [m[1][0] * int(m[2]) for m in re.finditer(r"\b(heads?|tails?) (\d+) times (?:in a row|in succession|running)", t)]
    return [p for p in out if len(p) <= 60]


def coins(t):
    if not re.search(r"\bcoins?\b|\bflips?\b|\btoss|\bheads?\b|\btails\b|\b[ht]{2,10}\b", t) or re.search(r"(?:has|have|with) 2 heads|2-headed|double-headed|both sides", t):
        return None
    m = re.search(r"(?:heads?|biased)[^.?]{0,30}?(?:with (?:a )?(?:probability|chance)(?: of)?|chance of|probability(?: of)?|comes up|lands?)? ?(\d+(?:\.\d+)?)(?:%| ?percent)", t) or re.search(r"(?:probability|chance|p) ?(?:of heads )?(?:=|is|of) ?(0?\.\d+)", t)
    if back := re.search(r"(\d+(?:\.\d+)?)% (?:chance|probability) (?:of|for|to (?:get|land)) (heads?|tails?)", t):
        m = back
    p = Q(m[1]) / (100 if "%" in m[0] or "percent" in m[0] else 1) if m else Q(1, 2)
    p = 1 - p if back and back[2].startswith("tail") else p
    if not 0 < p < 1:
        return None
    got = patterns(t)
    if len(got) >= 2 and re.search(r"first|before|sooner|earlier", t) and got[0] != got[1]:
        a, b = got[:2]
        if a in b or b in a:
            a_first = Q(int(a in b))
        else:
            a_first = race(a, b, p)
        lead, chance = (a, a_first) if a_first >= Q(1, 2) else (b, 1 - a_first)
        return "coins", f"{lead.upper()} comes first more often: {part(chance)}." if chance != Q(1, 2) else "Both are equally likely to come first.", [(a.upper(), part(a_first)), (b.upper(), part(1 - a_first))], "Each flip leads from one state to the next, and the equations of all states are solved exactly."
    if re.search(EXPECT, t) and re.search(r"until|before|to get|to see|to reach|needed|wait|takes?", t):
        if got:
            say = "".join(got[0]).upper()
            return "coins", f"{whole(run(got[0], p))} flips.", [("Pattern", f"{len(say)} in a row" if len(set(say)) == 1 else say), *([("Heads", part(p))] if p != Q(1, 2) else [])], "One over the chance of the pattern, plus the same for every beginning of it that is also its end, since those let you keep a part when it breaks."
        if re.search(r"(?:the |1 |first |1st |a )(?:heads?|tails?)\b", t):
            chance = 1 - p if re.search(r"tails?\b", t) else p
            return "coins", f"{whole(1 / chance)} flips.", [("Chance of each", part(chance))], "One over the chance of a single flip."
    n = re.search(r"(\d+) (?:times|flips|tosses|coin (?:flips|tosses))", t) or re.search(r"(\d+) (?:fair |biased )?coins?", t)
    if n and re.search(ASKED, t) and not got:
        k = limits(t, " (?:of (?:them|the coins) )?(?:are |is |land |come up |show )?(heads?|tails?)")
        count = int(n[1])
        if k and count <= 5000:
            chance = 1 - p if k[2][4].startswith("tail") else p
            return "coins", f"{part(sum(comb(count, i) * chance ** i * (1 - chance) ** (count - i) for i in range(count + 1) if k[0](i)))}.", [("Asked", f"{k[1]} {k[2][4]} in {count} flips"), *([("Heads", part(p))] if p != Q(1, 2) else [])], "The ways to choose which flips land that way, each times its chance."
    return None


# Dice

def sums(n, sides):
    ways = {0: 1}
    for _ in range(n):
        new = {}
        for s, w in ways.items():
            for face in range(1, sides + 1):
                new[s + face] = new.get(s + face, 0) + w
        ways = new
    return ways


def dice(t):
    if not re.search(r"\bdice\b|\bdie\b|\bd\d+\b|\brolls?\b", t):
        return None
    m = re.search(r"(\d+)[- ]sided|\bd(\d+)\b", t)
    sides = int(m[1] or m[2]) if m else 6
    m = re.search(r"(?:die|dice|it|roll|rolled|rolling) (\d+) times|(\d+) (?:rolls|throws)\b(?! more)", t) or re.search(r"(\d+) (?:fair |normal |standard |regular )*(?:\d+-sided )?(?:dice|die|d\d+)\b", t)
    n = int(next(x for x in m.groups() if x)) if m else 1
    if not (2 <= sides <= 1000 and 1 <= n <= 60 and sides * n <= 3000):
        return None
    asks, waits = re.search(ASKED, t), re.search(EXPECT, t)
    if re.search(r"(?:every|each|all)(?: of)?(?: the)?(?: \d+)? (?:face|side|number)s?", t) and re.search(r"until|before|to see|to get|needed|takes?", t):
        return "dice", f"{whole(sum(Q(sides, k) for k in range(1, sides + 1)))} rolls.", [], f"The first new face takes {sides}/{sides} rolls on average, the next {sides}/{sides - 1}, and so on up to {sides}/1."
    if n * sides and re.search(r"stop when(?:ever)? i|re-?roll|roll (?:it )?(?:again|1 more|1 time more|up to|a second)|may roll|can roll|option to roll|second roll", t) and re.search(r"worth|value|expect|fair|pay|price|play", t):
        m = re.search(r"(?:up to |at most |maximum of )?(\d+) (?:times|rolls|throws)", t)
        more = re.search(r"(\d+) (?:more times|times more|more rolls|re-?rolls|extra rolls)|re-?roll (?:it )?(?:up to |at most )?(\d+) times?|again (?:up to |at most )?(\d+) times?", t)
        rolls = 1 + int(next(x for x in more.groups() if x)) if more else int(m[1]) if m else 2
        if rolls > 1000:
            return None
        value, rule = Q(sides + 1, 2), []
        for left in range(1, rolls):
            keep = int(value) + 1 if value == int(value) else ceil(value)
            rule.append((f"With {left} more {'roll' if left == 1 else 'rolls'}", f"keep {keep} or higher"))
            value = sum(max(Q(face), value) for face in range(1, sides + 1)) / sides
        return "dice", f"{whole(value)} on average.", [("Rolls in all", f"up to {rolls}, with {sides} sides"), *rule[::-1][:6]], f"It is solved from the last roll backwards. A roll is kept if it beats what rolling again is worth. The last roll alone is worth {tell(Q(sides + 1, 2))}."
    face = re.search(r"(?:a|an|1|the|first|another) (\d+)\b(?! (?:dice|die|times|rolls|-sided))", t.replace("6s", "6"))
    if waits and re.search(r"until|before|to get|to see|to roll|needed|takes?", t):
        in_row = re.search(r"(\d+) (?:consecutive |straight )?(?:\d+)(?:'?s|es)?(?: in a row)|(\d+) in a row", t)
        if in_row:
            k = int(in_row[1] or in_row[2])
            return ("dice", f"{whole(sum(Q(sides) ** i for i in range(1, k + 1)))} rolls.", [("Asked", f"{k} in a row, each with a chance of 1/{sides}")], "Each longer run has to begin again whenever it breaks.") if k <= 30 else None
        if face and int(face[1]) <= sides and n == 1:
            return "dice", f"{sides} rolls.", [("Asked", f"the first {face[1]}")], "One over the chance of a single roll."
    if (waits or re.search(r"fair price|worth|pays", t)) and not asks and (m := re.search(r"high|max|larg|low|min|small|sum|total|add", t)):
        if m[0] in ("high", "max", "larg", "low", "min", "small"):
            top = sum(k * (Q(k, sides) ** n - Q(k - 1, sides) ** n) for k in range(1, sides + 1))
            up = m[0] in ("high", "max", "larg")
            return "dice", f"{whole(top if up else sides + 1 - top)}.", [("Asked", f"the {'highest' if up else 'lowest'} of {n} with {sides} sides")], "For each number: the chance that it is the highest, times the number."
        return "dice", f"{whole(Q(n * (sides + 1), 2))}.", [("Asked", f"the sum of {n} dice with {sides} sides")], f"Each die brings {tell(Q(sides + 1, 2))} on average, and averages add up."
    if not asks:
        return None
    if re.search(r"\bdoubles?\b|same number|both (?:show|land|come up)? ?the same|match", t) and n == 2:
        return "dice", f"{part(Q(1, sides))}.", [("Asked", f"{n} dice with {sides} sides that agree")], "Whatever the first shows, the second has to show the same."
    if n >= 2 and re.search(r"sum|total|add(?:s|ing)? up|adds? to|together", t) and (k := limits(re.sub(r".*?(?:sum|total|add(?:s|ing)? up|adds? to|together)", "", re.sub(r"\d+ (?:fair |normal |\d+-sided )*(?:dice|die)\b", "", t), count=1))):
        ways = sums(n, sides)
        good = sum(w for s, w in ways.items() if k[0](s))
        return "dice", f"{part(Q(good, sides ** n))}.", [("Asked", f"{k[1]} with {n} dice of {sides} sides"), ("Ways that fit", f"{good:,} of {sides ** n:,}")], "Every way that the dice can fall is counted."
    if n >= 2 and (m := re.search(r"roll(?:ing)? (?:a |at least )?(\d+)(?: or (?:more|less|higher|lower))? with", t)):
        k, ways = limits(m[0].replace("rolling a", "").replace("roll a", "")), sums(n, sides)
        good = sum(w for s, w in ways.items() if k[0](s))
        return "dice", f"{part(Q(good, sides ** n))}.", [("Asked", f"{k[1]} with {n} dice of {sides} sides"), ("Ways that fit", f"{good:,} of {sides ** n:,}")], "Every way that the dice can fall is counted."
    if (k := limits(t, r" (?:of them )?(?:show |are |land on |come up )?(?:an? )?(\d+)(?:'?s|es)?\b(?! (?:dice|die|times|rolls))")) and int(k[2][4]) <= sides:
        good = sum(Q(comb(n, i) * (sides - 1) ** (n - i), sides ** n) for i in range(n + 1) if k[0](i))
        return "dice", f"{part(good)}.", [("Asked", f"{k[1]} times {k[2][4]} in {n} rolls of {sides} sides")], "One minus the chance that it never happens." if k[1] == "at least 1" else "The ways to choose which dice show it, each times its chance."
    return None


# Drawing from what is there

def draws(good, all_, n, test):
    return Q(sum(comb(good, k) * comb(all_ - good, n - k) for k in range(max(0, n - all_ + good), min(good, n) + 1) if test(k)), comb(all_, n))


def cards(t):
    if not re.search(r"\bcards?\b|\bdeck\b|poker", t) or not re.search(ASKED, t):
        return None
    m = re.search(r"(\d+)[- ]cards?\b(?! deck)", re.sub(r"\b52[- ]cards?\b", "", t)) or re.search(r"\b(?:draw|deal|dealt|pick)\D{0,12}(\d+)", t)
    n = int(m[1]) if m else 5 if "poker" in t else 1
    if not 1 <= n <= 52:
        return None
    how = "Every hand is equally likely, so the hands that fit are counted."
    if "flush" in t or re.search(r"same suit", t):
        return "cards", f"{part(4 * draws(13, 52, n, lambda k: k == n))}.", [("Asked", f"{n} cards of one suit")], how + (" Straight flushes are counted in." if n == 5 else "")
    if n == 5 and (hand := next((h for h in ("full house", "4 of a kind", "3 of a kind", "2 pair", "straight", "pair") if h in t), None)):
        ways = {"full house": 13 * 4 * 12 * 6, "4 of a kind": 13 * 48, "3 of a kind": 13 * 4 * comb(12, 2) * 16, "2 pair": comb(13, 2) * 36 * 44, "straight": 10 * 4 ** 5, "pair": 13 * 6 * comb(12, 3) * 64}[hand]
        return "cards", f"{part(Q(ways, comb(52, 5)))}.", [("Asked", f"{hand} in 5 cards"), ("Hands that fit", f"{ways:,} of {comb(52, 5):,}")], how + {"straight": " Straight flushes are counted in.", "pair": " Exactly one pair, and nothing better."}.get(hand, "")
    if n == 2 and re.search(r"\bpair\b|same (?:rank|value|number)", t):
        return "cards", f"{part(Q(3, 51))}.", [("Asked", "2 cards of one rank")], "Whatever the first card is, 3 of the other 51 match it."
    kind = next((k for k in RANKS if re.search(rf"\b{k}s?\b", t)), None)
    if not kind:
        return None
    k = limits(t, rf" {kind}s?")
    test = k[0] if k else (lambda x: x == 0) if re.search(rf"\bno {kind}s?|without", t) else (lambda x: x >= 1) if n > 1 and re.search(rf"\ban? {kind}\b", t) else (lambda x: x == n)
    return "cards", f"{part(draws(RANKS[kind], 52, n, test))}.", [("Asked", f"{k[1] if k else 'at least 1' if test(1) and n > 1 else 'none' if test(0) else f'all {n}'} of {n} cards: {kind}")], how


def urn(t):
    if not re.search(r"\b(?:urn|bag|box|jar|drawer|socks?|balls?|marbles?)\b", t) or not re.search(ASKED, t):
        return None
    have = {c: int(k) for k, c in re.findall(r"(\d+) (red|blue|green|black|white|yellow|orange|purple|brown|gr[ae]y)\b", t.split("?")[0].split(". ")[0])}
    after = t[t.find(list(have)[-1]):] if have else t
    m = re.search(r"(?:draw|pick|take|pull|choose|grab)\D{0,25}?(\d+)", after) or re.search(r"(\d+) (?:balls? |marbles? |socks? |of them )?(?:are |is )?(?:drawn|picked|taken|pulled|chosen)", after)
    n, all_ = int(m[1]) if m else 1, sum(have.values())
    if len(have) < 2 or not 1 <= n <= all_ <= 5000 or re.search(r"with replacement|put (?:it|them) back", t) and "without" not in t:
        return None
    ask = after[m.end():] if m else t[t.rfind("probab"):]
    if re.search(r"same (?:colou?r)|match|both the same|a pair", ask):
        chance = sum(draws(k, all_, n, lambda x: x == n) for k in have.values())
    elif re.search(r"different colou?rs?", ask) and n == 2:
        chance = 1 - sum(draws(k, all_, n, lambda x: x == n) for k in have.values())
    else:
        colour = next((c for c in have if re.search(rf"\b{c}\b", ask)), None)
        if not colour:
            return None
        k = limits(ask, rf" (?:is |are |of them )?{colour}")
        chance = draws(have[colour], all_, n, k[0] if k and not re.search(rf"\b(?:both|all)\b[^.?]*{colour}", ask) else (lambda x: x == 0) if re.search(rf"\bno {colour}|neither|none", ask) else lambda x: x == n)
    return "draw", f"{part(chance)}.", [], "Each draw leaves one less, so the ways that fit are counted among all ways to draw."


# The rest of the classics

def ruin(have, goal, p):
    """The chance to reach the goal before losing everything, and how many bets it takes, one unit at a time."""
    q = 1 - p
    if p == q:
        return Q(have, goal), Q(have * (goal - have))
    win = (1 - (q / p) ** have) / (1 - (q / p) ** goal)
    return win, (have - goal * win) / (q - p)


def kelly(p, b):
    return p - (1 - p) / b


def option(spot, strike, years, rate, vol, put=False):
    d1 = (log(spot / strike) + (rate + vol * vol / 2) * years) / (vol * sqrt(years))
    d2, sign, late = d1 - vol * sqrt(years), -1 if put else 1, strike * exp(-rate * years)
    dense = exp(-d1 * d1 / 2) / sqrt(2 * pi)
    return {"price": sign * (spot * NORMAL.cdf(sign * d1) - late * NORMAL.cdf(sign * d2)), "delta": NORMAL.cdf(d1) - put, "gamma": dense / (spot * vol * sqrt(years)), "vega": spot * dense * sqrt(years) / 100,
            "theta": (-spot * dense * vol / (2 * sqrt(years)) - sign * rate * late * NORMAL.cdf(sign * d2)) / 365}


def implied(price, spot, strike, years, rate, put=False):
    low, high = 1e-4, 10.0
    if not option(spot, strike, years, rate, low, put)["price"] <= price <= option(spot, strike, years, rate, high, put)["price"]:
        raise ValueError("No volatility gives this price. Check whether it lies below what the option is worth at once.")
    for _ in range(100):
        half = (low + high) / 2
        low, high = (half, high) if option(spot, strike, years, rate, half, put)["price"] < price else (low, half)
    return low


def options(t):
    if not re.search(r"\b(?:call|put)\b", t) or not re.search(r"\bstrike\b|\bspot\b|volatility|black.scholes", t):
        return None
    take = lambda words, unit="": (m := re.search(rf"(?:{words})(?: price| rate| is| are| of| at|=|:| trading| now)* ?\$?(\d+(?:\.\d+)?|\.\d+) ?{unit}|(\d+(?:\.\d+)?|\.\d+) ?{unit}(?: a year)? ?(?:{words})", t)) and float(m[1] or m[2])  # noqa: E731
    spot, strike = take("spot|stock|share|underlying|trades at|trading at"), take("strike|struck at")
    m = re.search(r"(\d+(?:\.\d+)?) ?-?(year|month|week|day)", t)
    years = float(m[1]) / {"year": 1, "month": 12, "week": 52, "day": 365}[m[2]] if m else None
    share = lambda words: (x := re.search(rf"(\d+(?:\.\d+)?) ?(?:%|percent)(?: a year| annual\w*| risk-free| interest)* ?(?:{words})|(?:{words})s?(?: is| are| of| at|=|:)? ?(\d+(?:\.\d+)?) ?(?:%|percent)", t)) and float(x[1] or x[2]) / 100  # noqa: E731
    rate, vol, put = share("interest rate|risk-free rate|rate|interest|risk-free"), share("implied volatility|volatility|vol|sigma"), bool(re.search(r"\bput\b", t)) and not re.search(r"\bcall\b", t)
    lacks = [n for n, x in (("the price of the stock now", spot), ("the strike", strike), ("the time until it ends", years)) if not x]
    unsaid, rate = rate is None or rate is False, rate or 0.0
    price = re.search(r"(?:costs?|priced at|premium(?: is| of)?|trades for|worth) \$?(\d+(?:\.\d+)?)", t)
    if not vol and not (price and "implied" in t):
        lacks.append("the volatility")
    if lacks:
        return "option", f"I can work that out. I still need {', '.join(lacks[:-1])}{' and ' if len(lacks) > 1 else ''}{lacks[-1]}.", [], ""
    how = "Black and Scholes: no dividends, exercised only at the end, and the same volatility all the time. Real markets keep to none of these exactly." + (" You gave no interest rate, so I took zero." if unsaid else "")
    if not vol:
        return "option", f"{implied(float(price[1]), spot, strike, years, rate, put) * 100:.2f}% implied volatility.", [], how
    g, other = option(spot, strike, years, rate, vol, put), option(spot, strike, years, rate, vol, not put)["price"]
    return "option", f"The {'put' if put else 'call'} is worth {g['price']:.2f}.", [("Delta", f"{g['delta']:.3f}"), ("Gamma", f"{g['gamma']:.4f}"), ("Vega, for one point", f"{g['vega']:.3f}"), ("Theta, for one day", f"{g['theta']:.4f}"),
            (f"The {'call' if put else 'put'} with the same terms", f"{other:.2f}")], how


def classics(t):
    asks = re.search(ASKED, t)
    if "birthday" in t:
        n = re.search(r"(\d+) (?:people|persons|students|guests|children|players|friends|of us)|(?:room|class|group|party) of (\d+)", t)
        apart = lambda k: Q(perm(365, k), 365 ** k)  # noqa: E731
        how = "The chance that all birthdays differ, taken from one. 365 days that are equally likely, no twins."
        if n and asks and int(n[1] or n[2]) <= 365:
            k = int(n[1] or n[2])
            return "birthday", f"{float(1 - apart(k)) * 100:.4g}%.", [("Pairs among them", f"{comb(k, 2):,}")], how
        if re.search(r"how many", t):
            goal = re.search(r"(\d+(?:\.\d+)?)%", t)
            goal = float(goal[1]) / 100 if goal else .5
            k = next(k for k in range(2, 366) if 1 - apart(k) >= goal) if goal < 1 else 366
            return "birthday", f"{k} people.", [("The chance then", f"{float(1 - apart(k)) * 100:.4g}%" if k < 366 else "100%")], how
    if "kelly" in t:
        p, often = re.search(r"(\d+(?:\.\d+)?) ?(?:%|percent)", t), re.search(r"(\d+) (?:times? )?(?:in|out of|of) (\d+)", t)
        b = re.search(r"(\d+(?:\.\d+)?) ?(?:to|:|-to-) ?(\d+(?:\.\d+)?)", t)
        if not p and not often:
            return "kelly", "I can work that out. I still need how often you win.", [], ""
        p, b = Q(p[1]) / 100 if p else Q(int(often[1]), int(often[2])), Q(b[1]) / Q(b[2]) if b else Q(1)
        f = kelly(p, b)
        how = "The share of your money that makes it grow fastest in the long run: the chance to win, less the chance to lose divided by the odds. It takes both as known. They never are, so many bet half of it."
        return "kelly", f"Bet {part(f)} of your money." if f > 0 else "Don’t bet. On average you lose.", [("Won on average with each dollar", tell(p * b - (1 - p)))], how
    if (m := re.search(r"1 (?:of|in|out of|among) (\d+) coins", t) or re.search(r"(\d+) coins.*?1 (?:of them )?", t)) and re.search(r"2 heads|2-headed|double-headed|both sides", t) and \
            (k := re.search(r"heads? (\d+) times|(\d+) (?:straight |consecutive )?heads|(\d+) times", re.sub(r"\b2 heads", "", t[m.end():]))):
        n, k = int(m[1]), int(next(x for x in k.groups() if x))
        if k <= 2000 and n >= 2:
            p = Q(2 ** k, 2 ** k + n - 1)
            return "bayes", f"{part(p)}.", [("Heads on the next flip", part(p + (1 - p) / 2))], "The odd coin lands heads every time, each fair one with a half for every flip. Then each is weighed by how many there are."
    if m := re.search(r"(?:have|has|holds?|start(?:s|ing)? with|begin(?:s|ning)? with|with) \$?(\d+).*?(?:reach(?:es|ing)?|get(?:ting)? to|hit(?:s|ting)?|up to|has|have|at) \$?(\d+)", t):
        if re.search(r"broke|ruin|lose (?:everything|it all|all)|before (?:0|losing|you)|run out|\$?0\b", t):
            have, goal = int(m[1]), int(m[2])
            p = re.search(r"(\d+(?:\.\d+)?) ?(?:%|percent)", t)
            p = Q(p[1]) / 100 if p else Q(1, 2)
            if 0 < have < goal <= 500 and 0 < p < 1:
                win, bets = ruin(have, goal, p)
                return "ruin", f"{part(win) if win.denominator < 10 ** 6 else f'{float(win) * 100:.4g}%'}.", [("Bets until it is over, on average", tell(bets, 1))], "One dollar on each bet. " + ("In a fair game it is what you have, divided by what you want." if p == Q(1, 2) else "The odds against you count once more with every dollar.")
    if m := re.search(r"(\d+) (?:different |types of |kinds of |distinct )?(?:coupons|toys|stickers|figures|prizes|cards)", t):
        if re.search(r"all|every|complete|full set", t) and re.search(EXPECT, t) and re.search(r"box|pack|buy|collect", t) and int(m[1]) <= 5000:
            n = int(m[1])
            return "collect", f"{tell(sum(Q(n, k) for k in range(1, n + 1)), 1)} on average.", [], f"The last one alone takes {n}."
    if m := re.search(r"handshakes?.*?(\d+) people|(\d+) people.*?(?:handshakes?|shakes? hands)", t):
        n = int(m[1] or m[2])
        return "count", f"{comb(n, 2):,} handshakes.", [], "Each pair once: the number of people times one less, divided by two."
    if m := re.search(r"(?:how many ways|in how many ways|ways are there).*?(?:choose|pick|select) (\d+)\D+?(?:from|of|out of|among)\D*?(\d+)", t):
        k, n = int(m[1]), int(m[2])
        if k <= n <= 2000:
            return "count", f"{comb(n, k):,}.", [("If the order counts", f"{perm(n, k):,}")] if k <= 50 else [], "The order doesn’t count."
    if m := re.search(r"(?:arrange|order|permut\w+|anagrams?|rearrange).*?(?:letters (?:of|in)|word) (?:the word )?[\"'“]?([a-z]+)", t):
        ways = factorial(len(m[1]))
        for c in set(m[1]):
            ways //= factorial(m[1].count(c))
        return "count", f"{ways:,}.", [], "All orders of the letters, divided by the orders of those that are the same."
    if m := re.search(r"(?:arrange|seat|line up|order) (\d+) (?:people|books|guests|friends|persons|different)|(?:ways|how many).*?(\d+) (?:people|guests|friends|persons|books) (?:can |could |to )?(?:be )?(?:sit|stand|seated|line up|queue|arranged)", t):
        n, round_ = int(m[1] or m[2]), re.search(r"round|circ", t)
        return ("count", f"{factorial(n - 1 if round_ else n):,}.", [], "At a round table only who sits next to whom counts, so one seat is fixed." if round_ else "") if 1 <= n <= 170 else None
    if m := re.search(r"trailing zero\w*.*?(\d+) ?(?:!|factorial)|(\d+) ?(?:!|factorial).*?zero", t):
        n, zeros = int(m[1] or m[2]), 0
        while n:
            n //= 5
            zeros += n
        return "count", f"{zeros:,}.", [], "Each zero needs a 2 and a 5, and there are fewer fives."
    if (m := re.search(r"(\d{1,2}):(\d\d)", t)) and "angle" in t and re.search(r"hand|clock", t) and int(m[1]) <= 24 and int(m[2]) < 60:
        a = abs(Q(int(m[1]) % 12 * 30) - Q(11, 2) * int(m[2])) % 360
        return "clock", f"{tell(min(a, 360 - a))} degrees.", [], "The hour hand moves half a degree a minute, the other one six."
    if asks and re.search(r"stick|rod", t) and "triangle" in t:
        return "stick", "1/4, or 25%.", [], "Two breaks at random places. No piece may be longer than half the stick, and that leaves a quarter of all cases."
    return None


def answer(text):
    """The answer in the form of reckon, or None if it isn't one of these."""
    if len(str(text)) > 1000:
        return None
    t = plain(text)
    if not re.search(r"\d", t) and not re.search(r"heads|tails|stick|anagram|arrange|birthday|cards?\b|poker|\b[ht]{2,}\b", t):
        return None
    for f in (series, options, classics, coins, dice, cards, urn, arithmetic):
        if got := f(t):
            id_, say, rows, how = got
            if f in (coins, dice, cards) and (passed := mentioned(t) - mentioned(" ".join([say, how, *(f"{a} {b}" for a, b in rows)])) - {"1"} - ({"52"} if f is cards else set()) - ({"2"} if re.search(r"2 (?:players|people|friends)", t) else set())):
                return {"id": None, "room": "finance", "say": f"I’m not sure what the {min(passed, key=t.find)} stands for. Can you say it another way?", "rows": [], "how": "I don’t answer as long as I can’t place every number."}
            return {"id": id_, "room": "finance", "say": say, "rows": rows, "how": how}
    return None
