"""The company's figures, each defined once: what is counted, out of how much, and for whom.

A figure is read by the week, counted back from a given day. A share is what was counted out of all, such as deliveries on time. An
amount is for one week on average, so a month and a quarter can be put beside each other. Nothing here says why a figure moved.
"""

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import subprocess

from .records import Refused, find

ENGINE = Path(__file__).resolve().parents[1] / ".build/engine/release/rattleos-engine"
MOST = 260  # Weeks of the past that are read.


class Figure:
    def __init__(self, name, kind, better, of, first, sql, ratio=False):
        self.name, self.kind, self.better, self.of, self.first, self.sql, self.ratio = name, kind, better, of, first, sql, ratio


# Each question gives the day, what is counted and, for a share or an average, out of how many. {who} narrows it to one record.
FIGURES = {
    "ordered": Figure("Ordered by customers", "money", "up", "customer", "SELECT min(day) FROM orders",
                      "SELECT o.day, l.quantity*l.price, 0 FROM orders o JOIN lines l ON l.sale=o.id WHERE o.status!='cancelled' AND o.day>=? AND o.day<? {who:o.customer}"),
    "invoiced": Figure("Invoiced", "money", "up", "customer", "SELECT min(day) FROM invoices",
                       "SELECT i.day, i.total, 0 FROM invoices i JOIN orders o ON o.id=i.sale WHERE i.day>=? AND i.day<? {who:o.customer}"),
    "received": Figure("Received from customers", "money", "up", "customer", "SELECT min(day) FROM invoices",
                       "SELECT substr(i.paid,1,10), i.total, 0 FROM invoices i JOIN orders o ON o.id=i.sale WHERE i.paid>=? AND i.paid<? {who:o.customer}"),
    "sold": Figure("Units sold", "count", "up", "product", "SELECT min(day) FROM orders",
                   "SELECT o.day, l.quantity, 0 FROM orders o JOIN lines l ON l.sale=o.id WHERE o.status!='cancelled' AND o.day>=? AND o.day<? {who:l.product}"),
    "wait": Figure("Days from order to shipping", "days", "down", "customer", "SELECT min(shipped) FROM orders",
                   "SELECT o.shipped, julianday(o.shipped)-julianday(o.day), 1 FROM orders o WHERE o.shipped>=? AND o.shipped<? {who:o.customer}", True),
    "lost": Figure("Time lost to stops", "minutes", "down", "machine", "SELECT min(substr(began,1,10)) FROM stops", None),
    "scrap": Figure("Scrap", "percent", "down", "product", "SELECT min(day) FROM made",
                    "SELECT m.day, m.scrap, m.good+m.scrap FROM made m WHERE m.day>=? AND m.day<? {who:m.product}", True),
    "right": Figure("Right the first time", "percent", "up", "machine", "SELECT min(substr(ended,1,10)) FROM runs",
                    "SELECT substr(r.ended,1,10), r.good, r.good+r.rework+r.scrap FROM runs r WHERE r.ended>=? AND r.ended<? {who:r.machine}", True),
    "on_time": Figure("Deliveries on time and complete", "percent", "up", "supplier", "SELECT min(due) FROM purchase_lines",
                      """SELECT l.due, min((SELECT coalesce(sum(r.good), 0) FROM receipts r WHERE r.line=l.id AND r.day<=l.due) >= l.quantity), 1
                      FROM purchase_lines l JOIN purchases p ON p.id=l.purchase WHERE p.status!='cancelled' AND l.due>=? AND l.due<? {who:p.supplier} GROUP BY l.purchase, l.due""", True),
    "rejected": Figure("Rejected on arrival", "percent", "down", "supplier", "SELECT min(day) FROM receipts",
                       """SELECT r.day, r.bad, r.good+r.bad FROM receipts r JOIN purchase_lines l ON l.id=r.line JOIN purchases p ON p.id=l.purchase
                       WHERE r.day>=? AND r.day<? {who:p.supplier}""", True),
    "spent": Figure("Spent on materials", "money", "down", "supplier", "SELECT min(day) FROM purchases",
                    "SELECT p.day, l.quantity*l.price, 0 FROM purchases p JOIN purchase_lines l ON l.purchase=p.id WHERE p.status!='cancelled' AND p.day>=? AND p.day<? {who:p.supplier}"),
}
# What a person types for each kind, and how it is kept: as whole numbers, so that nothing is lost in between.
KINDS = {"money": ("a week", 100, 1), "minutes": ("hours a week", 60, 1), "percent": ("%", 100, 10_000), "count": ("a week", 100, 100), "days": ("days", 100, 100), "own": ("", 100, 100)}


def merged(spans):
    """Stretches of time without their overlaps, so that no minute counts twice."""
    out = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return out


def minutes(spans):
    return round(sum(end - start for start, end in merged(spans)) / 60)


def clip(spans, start, end):
    return [(max(a, start), min(b, end)) for a, b in spans if min(b, end) > max(a, start)]


def midnight(day):
    return datetime(day.year, day.month, day.day).timestamp()


def known(ident):
    if ident not in FIGURES:
        raise Refused(f"There is no figure called {ident}. There are {', '.join(FIGURES)}.")
    return FIGURES[ident]


def about(db, ident, wanted):
    """The one customer, machine or other record that a figure is narrowed to, as (number, name)."""
    if wanted in (None, ""):
        return None, None
    kind = known(ident).of
    row = find(db, kind + "s", wanted, kind.capitalize())
    return row["id"], row["name"]


def span(db, ident, who, start, end):
    """What a figure counted from `start` to the day before `end`, by day, as (day, counted, out of)."""
    f = known(ident)
    if ident == "lost":
        now, by = datetime.now().timestamp(), {}
        for machine, began, ended in db.execute("SELECT machine, began, ended FROM stops WHERE began<? AND coalesce(ended, '9')>=?" + (" AND machine=?" if who else ""), (end.isoformat(), start.isoformat(), *[who] * bool(who))):
            by.setdefault(machine, []).append((datetime.fromisoformat(began).timestamp(), datetime.fromisoformat(ended).timestamp() if ended else now))
        out, day = [], start
        while by and day < end:
            until = day + timedelta(days=1)
            out.append((day.isoformat(), sum(minutes(clip(spans, midnight(day), midnight(until))) for spans in by.values()), 0))
            day = until
        return out
    head, _, tail = f.sql.partition("{who:")
    column, _, rest = tail.partition("}")
    return db.execute(head + (f"AND {column}=?" if who else "") + rest, (start.isoformat(), end.isoformat(), *[who] * bool(who))).fetchall()


def weeks(db, ident, who, until, most=MOST):
    """The whole weeks before `until`, the oldest first, from the first one that the records know."""
    first = db.execute(known(ident).first).fetchone()[0]
    count = min(most, (until - date.fromisoformat(first[:10])).days // 7) if first else 0
    out = [[0, 0] for _ in range(max(0, count))]
    if out:
        start = until - timedelta(days=7 * count)
        for day, counted, of in span(db, ident, who, start, until):
            week = out[(date.fromisoformat(day) - start).days // 7]
            week[0], week[1] = week[0] + counted, week[1] + of
    return out


def value(ident, some):
    """The figure over some weeks, in the unit that it is kept in, or None if there was nothing to count."""
    counted, of = sum(w[0] for w in some), sum(w[1] for w in some)
    if not some or known(ident).ratio and not of:
        return None
    return stored(ident, counted / of if known(ident).ratio else counted / len(some))


def stored(ident, plain):
    return None if plain is None else round(plain * KINDS[known(ident).kind if ident else "own"][2])


def engine(given):
    done = subprocess.run([str(ENGINE), "memo"], input=json.dumps(given), capture_output=True, text=True, timeout=60)
    said = json.loads(done.stdout or '{"error": "The engine gave no answer."}')
    if "error" in said:
        raise Refused(said["error"])
    return said


def usual(db, ident, who, long, until=None):
    """Where a figure stands, and where it will likely be after as many weeks if nothing changes."""
    f, past = known(ident), weeks(db, ident, who, until or date.today())
    said = engine({"do": "expect", "weeks": past, "span": long, "ratio": f.ratio, **({"most": 1} if f.kind == "percent" else {})})
    return {**said, **{k: stored(ident, said[k]) for k in ("now", "low", "high")}, "past": past}
