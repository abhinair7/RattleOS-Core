"""A bold guess first, and then an honest try to break it.

It guesses hundreds of links from the older half of the records, across departments, and carries the few boldest. Then it tries to break each one:
on the newer half, which it hasn't looked at, and by asking whether something else explains it. What holds is said with what to do about it and
with what would prove it wrong. What breaks is said too, since a link that isn't there is worth knowing before somebody acts on it.
Chance gets one through at most once in twenty times, however many were guessed, if one case doesn't lead to the next. The tests check that.
"""

from collections import defaultdict, namedtuple
from datetime import date, datetime, timedelta
from itertools import combinations
from math import comb, exp, lgamma
import re
from statistics import median

from .reckon import share

CARRY, LEAST, LIFT, SURE, MOST = 5, 3, 1.5, .05, 20_000  # The newest 20,000 cases are enough to learn from.
Topic = namedtuple("Topic", "id room about noun bad rows so words")  # rows: (when, whether it went wrong, {what is true of it: how to say it}, days late)
DAYS = "Mondays Tuesdays Wednesdays Thursdays Fridays Saturdays Sundays".split()


def tail(a, n, b, m):
    """How often chance alone puts at least `a` of the `a + b` that went wrong among these n of n + m."""
    all_, bad = n + m, a + b
    if all_ > 1000:  # Exact numbers get as long as a page. From the first term on, each follows from the one before it.
        ways = lambda x, k: lgamma(x + 1) - lgamma(k + 1) - lgamma(x - k + 1)  # noqa: E731
        k = max(a, bad - m)
        sum_ = term = exp(ways(n, k) + ways(m, bad - k) - ways(all_, bad)) if k <= min(n, bad) else 0.0
        while k < min(n, bad) and (term > sum_ * 1e-17 or k < n * bad / all_):
            term, k = term * (n - k) * (bad - k) / ((k + 1) * (m - bad + k + 1)), k + 1
            sum_ += term
        return min(1.0, sum_)
    return sum(comb(n, k) * comb(m, bad - k) for k in range(a, min(n, bad) + 1) if bad - k <= m) / comb(all_, bad)


def clock(at):
    return "at night" if at.hour < 6 or at.hour >= 22 else "in the morning" if at.hour < 12 else "in the afternoon" if at.hour < 18 else "in the evening"


def topics(read):
    """Everything here that can go well or wrong, with what was already known when it began."""
    out, when = [], datetime.fromisoformat
    runs, stops = [r for r in read("runs") if r["ended"]], sorted(read("stops"), key=lambda s: s["began"])
    firsts, scrap, stood = set(), [], []
    for r in sorted(runs, key=lambda r: r["began"]):
        began, ended = when(r["began"]), when(r["ended"])
        known = {"machine": f"on {r['machine']}", "product": f"for {r['product']}", "step": f"at “{r['step']}”", "clock": clock(began), "day": f"on {DAYS[began.weekday()]}"}
        if (r["work_order"], r["step"]) not in firsts:
            firsts.add((r["work_order"], r["step"]))
            known["first"] = "in the first run of a job"
        for s in stops:
            if timedelta(0) <= began - when(s["began"]) <= timedelta(hours=24) and s["machine"] == r["machine"]:
                known["after"] = f"within a day after a stop for “{s['reason']}”"
        scrap.append((r["began"], r["scrap"] + r["rework"] > 0, known, 0))
        stood.append((r["began"], any(s["machine"] == r["machine"] and began <= when(s["began"]) < ended for s in stops), known, 0))
    out.append(Topic("scrap", "production", {"machine", "job", "product"}, "runs", "make scrap or need rework", scrap, "Check the first piece {what} before the rest runs.", r"scrap|rework|defects?|reject|quality|waste"))
    out.append(Topic("stop", "production", {"machine", "job"}, "runs", "are cut off by a stop", stood, "Do the next jobs {what} on another machine, or look after the machine before they start.", r"stop(?:s|ped|ping)?|stand still|downtime|break(?:s|ing)? down|machines?"))
    orders = {o["id"]: o for o in read("orders")}
    bills = [i for i in read("invoices") if i["due"] and (i["paid"] or i["status"] in ("late", "overdue"))]
    big = median([i["total"] for i in bills]) if bills else 0
    rows = []
    for i in sorted(bills, key=lambda i: i["day"]):
        d = date.fromisoformat(i["day"])
        known = {"customer": f"from {i['customer']}", "size": "for the larger half of the invoices" if i["total"] > big else "for the smaller half of the invoices", "day": f"for invoices sent on {DAYS[d.weekday()]}",
                 "end": "for invoices sent in the last week of a month" if (d + timedelta(7)).month != d.month else "for invoices sent earlier in a month"}
        for line in orders.get(i["order"], {}).get("lines", ()):
            known[f"has:{line['product']}"] = f"for orders with {line['product']}"
        rows.append((i["day"], not i["paid"] or i["paid"] > i["due"], known, (date.fromisoformat(i["paid"]) - date.fromisoformat(i["due"])).days if i["paid"] else 0))
    out.append(Topic("paid", "finance", {"invoice", "customer"}, "payments", "come late", rows, "Ask for a part up front {what}, or remind them a week before it is due.", r"pay(?:s|ing|ments?)?|paid|owes?|owed|invoices?|overdue"))
    rows, today = [], str(date.today())
    for p in sorted(read("purchases"), key=lambda p: p["day"]):
        for line in p["lines"]:
            done = line["last"][:10] if line["last"] and line["good"] + line["bad"] >= line["quantity"] else None
            if line["due"] and p["status"] != "cancelled" and (done or line["due"] < today):
                d = date.fromisoformat(p["day"])
                known = {"supplier": f"from {p['supplier']}", "material": f"of {line['material']}", "day": f"ordered on {DAYS[d.weekday()]}", "hurry": "ordered less than two weeks ahead" if (date.fromisoformat(line["due"]) - d).days < 14 else "ordered two weeks ahead or more"}
                rows.append((p["day"], not done or done > line["due"], known, (date.fromisoformat(done) - date.fromisoformat(line["due"])).days if done else 0))
    out.append(Topic("delivery", "purchasing", {"purchase", "supplier", "material"}, "deliveries", "come late", rows, "Order {days} earlier {what}, or ask somebody else for a price.", r"suppliers?|deliver(?:y|ies|s|ed)|purchases?|arriv\w+"))
    return [t._replace(rows=t.rows[-MOST:]) for t in out if len(t.rows) >= 12]


def split(rows, claim):
    """(went wrong, of those that the claim is about, went wrong, of the others)."""
    mine = [r[1] for r in rows if claim <= r[2].items()]
    return sum(mine), len(mine), sum(r[1] for r in rows) - sum(mine), len(rows) - len(mine)


def sharper(old, claim):
    """The part of a claim that does all of it, if there is one: not everything on this machine goes wrong, only one product on it."""
    mine, best = [r for r in old if claim <= r[2].items()], None
    for f in sorted({f for r in mine for f in r[2].items()} - claim):
        a, n, b, m = split(mine, {f})
        x, i, y, j = split([r for r in old if not (claim | {f}) <= r[2].items()], claim)
        if a >= LEAST and n >= LEAST and m >= LEAST and a / n >= 2 * max(b, .5) / m and (not i or x / i < LIFT * max(y, .5) / max(j, 1)):
            p = tail(a, n, b, m)
            if p < .05 and (best is None or p < best[0]):
                best = p, claim | {f}
    return best[1] if best else claim


def other(rows, claim):
    """What explains it better, if there is something. The claim is looked at again among cases that are alike in that."""
    a, n, b, m = split(rows, claim)
    seen, taken = a / n - b / m, {k for k, _ in claim}
    for key in sorted({k for r in rows for k in r[2]} - taken):
        groups, left, size = defaultdict(list), 0.0, 0
        for r in rows:
            groups[r[2].get(key)].append(r)
        for g in groups.values():
            x, i, y, j = split(g, claim)
            if i and j:
                left, size = left + (x / i - y / j) * i, size + i
        if size < n / 2:
            continue  # Nothing alike to compare with, so this can't tell.
        if left / size < seen / 3:
            return next(v for r in sorted(rows, key=lambda r: -r[1]) if claim <= r[2].items() for k, v in r[2].items() if k == key)
    return None


def fails(p, n=10):
    """How few of the next n would show that a rate of p was wrong: chance gives that few at most once in twenty times."""
    sum_, k = 0.0, -1
    while (sum_ := sum_ + comb(n, k + 1) * p ** (k + 1) * (1 - p) ** (n - k - 1)) <= .05:
        k += 1
    return k


def look(read, only=None, sure=SURE):
    """{"guessed", "tried": [each guess that was carried, what it says and whether it held]}"""
    bold, guessed = [], 0
    for t in topics(read):
        if only and t.id not in only:
            continue
        cut = len(t.rows) // 2
        old, claims = t.rows[:cut], defaultdict(lambda: [0, 0])
        wrong = sum(r[1] for r in old)
        for r in old:
            facts = sorted(r[2].items())
            for c in [frozenset([f]) for f in facts] + [frozenset(p) for p in combinations(facts, 2)]:
                claims[c][0] += 1
                claims[c][1] += r[1]
        for c, (n, a) in claims.items():
            if n < LEAST or len(old) - n < LEAST:
                continue
            guessed += 1
            b, m = wrong - a, len(old) - n
            if a >= LEAST and a / n >= LIFT * max(b, .5) / m:
                bold.append((tail(a, n, b, m), len(c), t, c))
    tried, seen = [], []
    for p, _, t, c in sorted(bold, key=lambda x: (x[0], x[1], x[2].id, sorted(x[3]))):
        if p >= .1:
            break
        c = sharper(t.rows[:len(t.rows) // 2], c) if len(c) == 1 else c
        mine = {(t.id, i) for i, r in enumerate(t.rows) if c <= r[2].items()}
        if not any(len(mine & s) > .6 * min(len(mine), len(s)) for s in seen):  # The same thing said in two ways is one guess.
            seen.append(mine)
            tried.append((t, c))
        if len(tried) == CARRY:
            break
    out = []
    for t, c in tried:
        new = split(t.rows[len(t.rows) // 2:], c)
        out.append({"topic": t, "claim": c, "old": split(t.rows[:len(t.rows) // 2], c), "new": new, "p": tail(*new) if new[1] and new[3] else 1.0, "why": None})
    going = True
    for i, x in enumerate(sorted(out, key=lambda x: x["p"])):  # Holm: the more were carried, the harder it is for each.
        going = going and x["p"] <= sure / (len(out) - i)
        instead = other(x["topic"].rows, x["claim"]) if going else None
        x["why"] = None if going and not instead else f"it is really about what happens {instead}" if instead else "too few such cases since" if x["new"][1] < LEAST else "the newer half doesn’t show it"
        x["held"] = x["why"] is None
        what = " ".join(v for _, v in sorted(x["claim"], key=lambda f: ("product", "material", "machine", "step", "supplier", "customer").index(f[0]) if f[0] in ("product", "material", "machine", "step", "supplier", "customer") else 9))
        (a, n, b, m), (c_, d, e, f) = x["old"], x["new"]
        x.update(what=what, says=f"{x['topic'].noun.capitalize()} {what} {x['topic'].bad} more often than the others", all=(a + c_, n + d, b + e, m + f))
        if x["held"]:
            late = [r[3] for r in x["topic"].rows if x["claim"] <= r[2].items() and r[3] > 0]
            days = round(median(late)) if late else 7
            rate = (c_ + 1) / (d + 2)  # A little less than it was, since the boldest guesses come out lower the next time.
            x["so"] = x["topic"].so.format(what=what, days=f"{days} day{'s' * (days != 1)}")
            x["wrong"] = f"If {'none' if fails(rate) == 0 else f'at most {fails(rate)}'} of the next 10 like this go wrong, I’m wrong." if fails(rate) >= 0 else "Ten more cases aren’t enough to prove me wrong, so I’ll look again with every new one."
    return {"guessed": guessed, "tried": sorted(out, key=lambda x: (not x["held"], x["p"]))}


ASKS = re.compile(r"(?i)\b(?:what (?:am i|are we) (?:missing|not seeing|overlooking)|what (?:don.?t|do) (?:i|we) not? ?(?:see|know|notice)|surprise me|(?:find|show|tell) (?:me |us )?(?:something|anything) (?:new|i|we|that)|"
                  r"(?:any|see|find|spot) (?:\w+ )?(?:patterns?|connections?|links?)|what(?:.s| is) (?:really )?(?:behind|causing|the reason)|what(?:.s| is) your (?:gut|instinct|hunch|guess)|what makes|what causes|why (?:do|does|are|is) (?:so many|so much|our|we|all))\b")


def wanted(text):
    return bool(ASKS.search(text))


def answer(read, text=""):
    """The one thing that is worth knowing, what to do with it, and what would prove it wrong. Or that nothing held."""
    only = {t.id for t in topics(read) if re.search(rf"(?i)\b(?:{t.words})\b", text)}
    got = look(read, only)
    if not got["guessed"]:
        return None
    held, tried = [x for x in got["tried"] if x["held"]], got["tried"]
    of = lambda t: f"{t[0]} of {t[1]} against {t[2]} of {t[3]}"  # noqa: E731
    how = (f"I guessed {got['guessed']:,} links from the older half of these records, carried the {len(tried)} boldest, and tried to break each on the newer half, which I hadn’t looked at. "
           if tried else f"I guessed {got['guessed']:,} links from the older half of these records, and none was bold enough to carry on. ") + "Chance gets one through at most once in twenty times."
    rows = [[f"{x['says']}.", f"Held: {of(x['old'])} in the older half, {of(x['new'])} in the newer." if x["held"] else f"Broke: {x['why']}."] for x in tried]
    if held:
        x = held[0]
        return {"id": "instinct", "room": x["topic"].room, "say": f"{x['says']}: {of(x['all'])}.", "more": f"{x['so']} {x['wrong']}", "rows": rows, "how": how, "held": len(held)}
    first = f"My boldest guess was that {tried[0]['says'][0].lower() + tried[0]['says'][1:]}. It broke: {tried[0]['why']}. " if tried else ""
    return {"id": "instinct", "room": None, "say": "Nothing here holds up, so I wouldn’t change anything because of a pattern.", "more": first.strip(), "rows": rows, "how": how, "held": 0}
