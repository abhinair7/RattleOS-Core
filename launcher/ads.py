"""A pasted report of advertising campaigns: what to stop, what to raise, and where there are too few orders to say. The platform's own numbers count
people who would have bought anyway, so nothing here is called profit, and a campaign for the company's own name is never raised by them."""

import csv
import re

from .colleagues import count

COLUMNS = {"name": r"campaign(?: name)?|ad ?group|ad ?set(?: name)?|channel|keyword", "spend": r"spend|cost|amount spent|ad spend", "orders": r"conversions?|conv\.?|orders|purchases|results", "sales": r"revenue|sales|(?:total )?conv(?:ersion|\.)? value|purchases? (?:conversion )?value"}
BRAND = re.compile(r"(?i)(?<!non-)(?<!non )(?<!non_)(?<!non)\bbrand(?:ed)?\b")
MOST = 0.7  # Hardly anybody keeps more of a sale than this, so what doesn't pay here never does.
STEP = 0.2  # At most this much more at once. A larger jump makes the platform learn anew, and the next dollar brings less than the last.


def number(text):
    said = re.sub(r"[^\d.,-]", "", str(text))
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})*,\d{1,2}|-?\d+,\d{1,2}", said):  # 1.234,50
        said = said.replace(".", "").replace(",", ".")
    try:
        return float(said.replace(",", ""))
    except ValueError:
        return None


def table(text):
    """[(name, spend, orders, sales)] of a pasted report, or None if it isn't one."""
    lines = [line for line in str(text).splitlines() if line.strip()]
    for at, line in enumerate(lines[:8]):
        mark = next((m for m in "\t;,|" if line.count(m) >= 3), None)
        if not mark:
            continue
        head = [re.sub(r"\s*\([^)]*\)", "", c).strip(" *").casefold() for c in next(csv.reader([line], delimiter=mark))]
        where = {k: next((i for i, c in enumerate(head) if re.fullmatch(words, c)), None) for k, words in COLUMNS.items()}
        if None in where.values():
            continue
        out = []
        for row in csv.reader(lines[at + 1:], delimiter=mark):
            if len(row) > max(where.values()) and not re.match(r"(?i)\s*(?:grand )?total\b", row[where["name"]]):
                spend, orders, sales = (number(row[where[k]]) for k in ("spend", "orders", "sales"))
                if None not in (spend, orders, sales) and min(spend, orders, sales) >= 0 and row[where["name"]].strip(" *"):
                    out.append((row[where["name"]].strip(" *")[:60], spend, orders, sales))
        return out if len(out) >= 2 else None
    return None


def between(n):
    """Where the true number of orders lies, 19 times out of 20 (Byar's approximation for counts)."""
    low = n * max(0, 1 - 1 / (9 * n) - 1.96 / (3 * n**0.5)) ** 3 if n else 0
    return low, (n + 1) * (1 - 1 / (9 * (n + 1)) + 1.96 / (3 * (n + 1) ** 0.5)) ** 3


def judge(rows, margin):
    """[(what to do, campaign, spend, why)]. `margin` is what is left of a sale before advertising, as a share, or None if nobody said."""
    spent, orders = sum(r[1] for r in rows), sum(r[2] for r in rows)
    usual, out = spent / orders if orders else None, []
    for name, spend, n, sales in rows:
        if not spend:
            continue
        if not n:
            due = spend / usual if usual else 0
            out.append(("stop", name, spend, f"No order. At the usual cost there would be {due:.0f} by now") if due >= 3 else ("wait", name, spend, "No order yet, and too little spent to say"))
            continue
        back, (low, high) = sales / spend, between(n)
        least, most, one = back * low / n, back * high / n, f"{back:.2f} back for each 1.00, from {count(round(n), 'order')}"
        if not margin and most * MOST < 1:
            out.append(("stop", name, spend, f"{one}. That wouldn’t pay even if you kept {MOST:.0%} of a sale"))
        elif not margin:
            out.append(("ask", name, spend, f"{one}. It pays if you keep more than {spend / sales:.0%} of a sale" if sales else "Orders without a value"))
        elif most * margin < 1:
            out.append(("stop", name, spend, f"{one}. It would take {1 / margin:.2f}"))
        elif BRAND.search(name):
            out.append(("test", name, spend, f"{one}. These people know your name already"))
        elif least * margin > 1:
            out.append(("raise", name, spend, f"{one}. It would take {1 / margin:.2f}"))
        else:
            out.append(("wait", name, spend, f"{one}. It could be {least:.2f} or {most:.2f}, and it would take {1 / margin:.2f}"))
    return sorted(out, key=lambda r: (("stop", "raise", "test", "ask", "wait").index(r[0]), -r[2]))


def answer(text):
    rows = table(text)
    if not rows:
        return None
    said = re.search(r"(?i)\bmargin\b\D{0,12}(\d{1,2}(?:[.,]\d+)?) ?%|(\d{1,2}(?:[.,]\d+)?) ?% (?:gross )?margin\b", text)
    margin = float((said[1] or said[2]).replace(",", ".")) / 100 if said else None
    done, sign = judge(rows, margin or None), next(iter(re.findall(r"[$€£]", text)), "")
    money = lambda x: f"{sign}{x:,.0f}"  # noqa: E731
    stop, more = [r for r in done if r[0] == "stop"], [r for r in done if r[0] == "raise"]
    say = f"Stop {stop[0][1]}{f' and {len(stop) - 1} more' if len(stop) > 1 else ''}. That frees {money(sum(r[2] for r in stop))}." if stop else f"Raise {more[0][1]} by a fifth." if more else "Tell me your margin, and I decide." if not margin else "Change nothing yet."
    room = sum(r[2] for r in more) * STEP
    then = f"Put {money(min(room, sum(r[2] for r in stop)))} of it into {more[0][1]}{' and the others that pay' if len(more) > 1 else ''}, and look again in a week." if stop and more else "What is left of a sale after goods, shipping and returns decides the rest. Paste it again with “margin 40%”, or whatever yours is." if not margin else "Wait for more orders, for so far luck explains the difference." if not more and not stop else "Look again in a week, before the next step."
    words = {"stop": "Stop", "raise": "Raise by a fifth", "test": "Switch it off in two towns first", "ask": "Depends on your margin", "wait": "Leave it"}
    return {"id": "ads", "drawer": None, "say": say, "more": then, "rows": [[f"{words[what]}: {name}", why] for what, name, _, why in done[:12]],
            "how": "Orders are few, so each line was held against chance. The sales are what the platform claims, and some of these people would have bought anyway. Only a test shows how many.", "asks": ["What does an ad really bring?"]}
