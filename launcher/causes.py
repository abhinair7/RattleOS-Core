"""What most of the trouble in a long table has in common, and since when. A person can call one bank. Nobody can read 8,000 failed payments.

The table is asked for counts and sums, never for all of its rows, so it can stay in the company's own database. A list that was handed over answers
the same questions from memory. What is named here is more than chance and explains a good part of the trouble. Otherwise nothing is named."""

from collections import defaultdict
from datetime import datetime, timedelta
from math import erfc, log, sqrt
import re

from .ads import number
from .colleagues import count
from .reckon import fisher

FAILED = re.compile(r"(?i)fail|error|time[ds]?[ -_]?out|reject|refus|denied|declin|bounce|abort|unreachable|charge.?back|disput")
THEM = re.compile(r"(?i)\b(?:bank|issuer|provider|processor|gateway|carrier|courier|supplier|vendor|partner|customer|client|company|account|firm|agency|broker)\b")
MOST = 200  # Different values that a column may have to be looked at, unless it names somebody.


def plain(name):
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]+|_", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", name))).strip().lower()


class Held:
    """A list in memory that takes the questions of engine/src/theirs.rs."""

    def __init__(self, head, rows, times=()):
        self.head, self.rows, self.at = head, [[str(v)[:19].replace("T", " ") if i in times else v for i, v in enumerate(r)] for r in rows], {n: i for i, n in enumerate(head)}

    def fits(self, r, tests):
        for name, how, *what in tests:
            v, what = r[self.at[name]], what[0] if what else ""
            if how in ("blank", "filled"):
                good = (v.strip() == "") == (how == "blank")
            elif how in ("is", "not"):
                good = (v in ([what] if isinstance(what, str) else what)) == (how == "is")
            elif how == "under":
                a, b = number(v), number(r[self.at[what]])
                good = a is not None and b is not None and a <= b
            else:
                good = v.strip() != "" and (v >= what) == (how == "from")
            if not good:
                return False
        return True

    def ask(self, *asks):
        return [self.one(a) for a in asks]

    def one(self, a):
        rows, cell = [r for r in self.rows if self.fits(r, a.get("where", ()))], lambda r, name: r[self.at[name]]
        if "most" in a:
            return [[max((cell(r, a["most"]) for r in rows), default=None)]]
        if "cells" in a:
            if a.get("order"):
                rows.sort(key=lambda r: (number(cell(r, a["order"])) or 0, cell(r, a["order"])), reverse=a.get("down", False))
            return [[cell(r, c) for c in a["cells"]] for r in rows[: a.get("top", 500)]]
        out = defaultdict(lambda: [0, 0, 0.0])
        for r in rows:
            to = out[cell(r, a["by"])[: a.get("cut", 200)] if a.get("by") else ""]
            to[0] += 1
            if self.fits(r, a.get("bad", ())):
                to[1] += 1
                to[2] += number(cell(r, a["sum"])) or 0 if a.get("sum") else 0
        return sorted(([k, *v] for k, v in out.items()), key=lambda x: (-x[2], -x[1]))[: a.get("top", 500)]


def gain(a, n, b, m):
    """How much better two rates fit than one, as twice the logarithm of how likely they are."""
    fit = lambda k, of: sum(x * log(x / of) for x in (k, of - k) if x)  # noqa: E731
    return 2 * (fit(a, n) + fit(b, m) - fit(a + b, n + m))


def luck(a, n, b, m):
    return fisher(a, n, b, m) if n + m <= 1000 else erfc(sqrt(max(0, gain(a, n, b, m)) / 2))


def shared(groups, n, bad):
    """(column, value, cases there, bad there) that explains most: at least a fifth of all that is bad, half as often again as elsewhere, and more than luck."""
    found, tried = [], sum(len(g) for g in groups.values()) or 1
    for column, held in groups.items():
        for value, there, a, *_ in held:
            rest, b = n - there, bad - a
            if not value or rest <= 0 or a < 3 or a * rest < 1.5 * b * there or a - there * b / rest < .2 * bad:
                continue
            if luck(a, there, b, rest) * tried < .01:  # With many values one of them fits by luck, so the bar rises with their number.
                found.append((gain(a, there, b, rest), column, value, there, a))
    return max(found)[1:] if found else None


def spell(buckets):
    """(first, last) of the stretch in which far more went wrong than before and after it, as places in [[time, cases, bad]], or None if it was always so."""
    n, bad = sum(b[1] for b in buckets), sum(b[2] for b in buckets)
    best = (0, None)
    for i in range(len(buckets)):
        there = a = 0
        for j in range(i, len(buckets)):
            there, a = there + buckets[j][1], a + buckets[j][2]
            if there < n and a * (n - there) > 3 * (bad - a) * there:
                best = max(best, (gain(a, there, bad - a, n - there), (i, j)))
    if best[0] <= 20:
        return None
    i, j = best[1]
    (n, a), (m, b) = ([sum(x[k] for x in part) for k in (1, 2)] for part in (buckets[i:j + 1], buckets[j + 1:]))
    return i, j if m and luck(b, m, a, n) < .01 else len(buckets) - 1  # A quiet last hour with a handful of cases doesn't mean that it is over.


def clock(d, now):
    said = f"{d.hour % 12 or 12}:{d.minute:02} {'am' if d.hour < 12 else 'pm'}"
    days = (now.date() - d.date()).days
    return said if days == 0 else f"{said} yesterday" if days == 1 else f"{said} on {d:%B} {d.day}"


def share(a, n):
    p = a / n if n else 0
    return f"{100 * p:.0f}%" if p >= .1 else f"{100 * p:.1f}%".replace(".0%", "%")


def looks(head, rows, not_these):
    """Columns that may explain something: a few values that come again, or the name of somebody."""
    out = []
    for i, name in enumerate(head):
        cells = [r[i] for r in rows if r[i]]
        if i not in not_these and cells and (1 < len(set(cells)) <= max(2, min(MOST, len(cells) * .3)) or THEM.search(plain(name)) or len(set(cells)) == 1 and len(cells) < len(rows)):
            out.append(name)
    return out[:12]


def failing(table, state, at, whole, names, money=None, worth=None, now=None, thing="row", timed=True):
    """What fails in a table with a state for each row. `at` is the column with its time, `names` are those that may explain it. None if nothing in it can fail."""
    now, where, newest = now or datetime.now(), [], None
    things = count(2, thing)[2:]
    if at:
        newest = table.ask({"most": at})[0][0][0]
        try:
            newest = datetime.fromisoformat(str(newest)[:19].replace("T", " "))
        except ValueError:
            at = None
    mark = "T" if at and re.match(r"\d{4}-\d\d-\d\dT", whole) else " "
    say = (lambda d: d.isoformat(mark)[:19]) if timed else lambda d: d.date().isoformat()
    if at:
        begin = newest - timedelta(1 if timed else 28)
        where = [[at, "from", say(begin)]]
    states = table.ask({"by": state, "where": where})[0]
    bad = [s for s, *_ in states if s and FAILED.search(s)]
    n = sum(s[1] for s in states)
    if not bad:
        return None
    wrong, asks = [[state, "is", bad]], [{"by": c, "where": where, "bad": [[state, "is", bad]]} for c in names]
    usual = [{"where": [[at, "from", say(begin - timedelta(7 if timed else 84))], [at, "before", say(begin)]], "bad": wrong}] if at else []
    *seen, last = table.ask(*asks, *(usual or [{"where": [], "bad": wrong}]))
    failed, groups, why = sum(s[1] for s in states if s[0] in bad), {}, None
    for c, held in zip(names, seen):
        none = next((h for h in held if not h[0]), None)
        if none and (none[1] - none[2]) >= .9 * (n - failed) and none[2] <= .5 * failed:
            why = why or c  # Filled only where something went wrong, so it says why, and not who.
        else:
            groups[c] = held
    before = (last[0][2], last[0][1]) if usual and last and last[0][1] else None
    span = f"in the {'24 hours' if timed else '28 days'} up to {clock(newest, now) if timed else f'{newest:%B} {newest.day}'}" if at else "in all"
    one = shared(groups, n, failed)
    how = [f"Counted from {n:,} {things} {span}.", f"Failed means {' or '.join(f'“{b}”' for b in bad[:4])} in “{state}”."]
    if not one:
        up = before and failed / n > 1.5 * before[0] / before[1] and luck(failed, n, *before) < .01
        return {"say": f"{share(failed, n)} of the {things} failed, {'more than the usual' if up else 'about as usual' if before else 'and nothing stands out'}{f' {share(*before)}' if up else ''}.",
                "more": f"That is {failed:,} of {n:,} {span}. " + (f"No {', '.join(plain(c) for c in list(groups)[:3])} stands out, so look for something that all of them share, such as your own last change." if up else "None of them needs a call today."), "rows": [], "how": " ".join(how), "calm": not up}
    column, value, there, a = one
    here, since, until, about = [*where, [column, "is", value]], None, None, "about "
    if at:
        steps = sorted(table.ask({"by": at, "cut": 13 if timed else 10, "where": here, "bad": wrong})[0])
        read = lambda text: datetime.fromisoformat(text.replace("T", " ") + (":00" if len(text) in (13, 16) else ""))  # noqa: E731
        if found := spell(steps):
            since, until = read(steps[found[0]][0]), None if found[1] == len(steps) - 1 else read(steps[found[1]][0]) + timedelta(**{"hours" if timed else "days": 1})
            if timed:  # From the hour to the minute. It may have begun late in the hour before.
                fine = sorted(table.ask({"by": at, "cut": 16, "where": [*here, [at, "from", say(since - timedelta(hours=1))], [at, "before", say(since + timedelta(hours=2))]], "bad": wrong})[0])
                if found := spell(fine):
                    since, about = read(fine[found[0]][0]), ""
    if since:  # What counts is how it was while it went wrong, and not the hours before.
        where = [[at, "from", say(since)], *([[at, "before", say(until)]] if until else [])]
        about = about if timed else ""
        span = f"since {about}{clock(since, now) if timed else f'{since:%B} {since.day}'}" if not until else f"from {about}{clock(since, now) if timed else f'{since:%B} {since.day}'} to {f'about {clock(until, now)}' if timed else f'{until - timedelta(1):%B} {(until - timedelta(1)).day}'}"
    held, *said = table.ask({"by": column, "where": where, "bad": wrong, **({"sum": money} if money else {})}, {"where": where, "bad": wrong}, *([{"by": why, "where": [*where, [column, "is", value], *wrong], "top": 1}] if why else []))
    _, there, a, lost = next(h for h in held if h[0] == value)
    n, failed, reason = said[0][0][1], said[0][0][2], said[1][0][0] if why and said[1] else None
    label, them = plain(column), bool(THEM.search(plain(column)))
    part = "All" if a == failed else "Most" if a > .5 * failed else f"{round(10 * a / failed)} in 10"
    out = {"say": f"{part} of the {things} that failed{f' {span}' if since else ''} come from one {label}, {value}. {'It is over, so ask them what it was.' if until else 'Call them first.' if them else 'Look there first.'}",
           "more": f"{a:,} of {failed:,} failures{'' if since else f' {span}'}. {share(a, there)} of the {things} fail there, and {share(failed - a, n - there)} everywhere else." + (f" Together {worth(lost)} didn’t go through." if lost and worth else ""),
           "rows": [["What it says", reason]] if reason else [], "how": " ".join([*how, "What goes together isn’t always the cause."]), "calm": False}
    if at and (now - newest).days >= 2:
        out["more"] += f" The newest row is from {newest:%B} {newest.day}, so look whether this is up to date."
    return out


def late(table, due, where, about, names, money=None, worth=None, today=None, thing="row", owed="overdue"):
    """What is past its day in a table. `where` says what is still open, `about` are the columns that name a row."""
    today = today or datetime.now().date()
    iso, things = today.isoformat(), count(2, thing)[2:]
    past, old = [due, "before", iso], (today - timedelta(365)).isoformat()
    totals, top, soon, *seen = table.ask(
        {"where": where, "bad": [past], **({"sum": money} if money else {})}, {"cells": [*about, due, *([money] if money else [])], "where": [*where, past], "order": money or due, "down": bool(money), "top": 6},
        {"where": [*where, [due, "from", iso], [due, "before", (today + timedelta(15)).isoformat()]]}, *({"by": c, "where": [past, [due, "from", old]], "bad": where} for c in names))
    _, open_, n, total = totals[0] if totals else ("", 0, 0, 0)
    coming = soon[0][1] if soon else 0
    out = {"rows": [], "calm": not n, "how": f"“{due}” is the day that counts, and today is {today:%B} {today.day}."}
    if not n:
        return {**out, "say": "Nothing is late.", "more": f"{open_:,} {things if open_ != 1 else thing} {'are' if open_ != 1 else 'is'} open, and {coming:,} come up in the next 14 days." if open_ else f"No open {thing} is in it."}
    called = lambda r: ", ".join(dict.fromkeys(x for x in ((f"{thing.capitalize()} {r[0]}" if re.fullmatch(r"[#\d-]+", r[0]) else r[0]), *r[1:len(about)]) if x))  # noqa: E731
    days = lambda r: (today - datetime.fromisoformat(r[len(about)][:10]).date()).days  # noqa: E731
    top = [["" if c is None else str(c) for c in r] for r in top]
    out["say"] = f"{f'{n:,} of ' if n != open_ else 'All '}{open_:,} open {things if open_ != 1 else thing} {'are' if n > 1 else 'is'} {owed}" + (f", together {worth(total)}." if total and worth else ".")
    out["more"] = f"Start with {called(top[0])}: {count(days(top[0]), 'day')} late" + (f" and {worth(number(top[0][-1]) or 0)}, the most money." if money and worth else ", the longest.")
    out["rows"] = [[called(r), f"{count(days(r), 'day')} late", *([worth(number(r[-1]) or 0)] if money and worth else [])] for r in top]
    if n >= 10 and where:
        groups = dict(zip(names, seen))
        whole = max(groups.values(), key=lambda g: sum(x[1] for x in g), default=[])
        if one := shared(groups, sum(x[1] for x in whole), sum(x[2] for x in whole)):
            column, value, there, a = one
            out["more"] = f"{'Most' if a > .5 * n else f'{a:,}'} of them come from one {plain(column)}, {value}: {a:,} of {there:,} there are still open. {'One call to them does more than many reminders.' if THEM.search(plain(column)) else 'Look there first.'} " + out["more"]
    return out
