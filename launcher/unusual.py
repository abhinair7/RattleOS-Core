"""What differs from what was expected. Whoever works somewhere for years doesn't read every row: they know how things usually go, and look up when
something doesn't. So does Mello. From what happened before it works out what should have come by now, compares it with what did, and speaks of the
one thing that would hardly have happened by chance.

Three sums, each exact. A customer orders at some pace: after n gaps of S days together, the chance that the next takes longer than t is (S/(S+t))^n.
Stops fall on days evenly unless something changed: how many of N fall into the last week follows the binomial distribution. Somebody who was late w
times out of n is late again with the chance (w+1)/(n+2). Whoever looks at many things sees something rare every day, so each chance is multiplied by
the number of things that were looked at. This is the thought of a model that predicts and minds its error, done with counting. No model is trained.
"""

from collections import defaultdict
from datetime import date
from math import comb

from . import finds

RARE = .1  # What luck would show less often than once in ten looks isn't luck to a colleague.
WEEK = 7


def tail(n, k, p):
    """The chance of at least k out of n."""
    return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))


def silent(read, today):
    days = defaultdict(set)
    for o in read("orders"):
        if o["status"] != "cancelled":
            days[o["customer"]].add(date.fromisoformat(o["day"][:10]))
    known = {who: sorted(d) for who, d in days.items() if len(d) > 4}
    for who, d in known.items():
        n, all_, since = len(d) - 1, (d[-1] - d[0]).days, (today - d[-1]).days
        if since > max((b - a).days for a, b in zip(d, d[1:])):
            yield {"kind": "customer", "name": who, "chance": (all_ / (all_ + since)) ** n * len(known), "head": f"{who} hasn’t ordered for {since} days.",
                   "so": f"Usually it is every {round(all_ / n)}.", "ask": f"Draft a friendly note to {who}, who hasn’t ordered for {since} days", "offer": "Shall I draft a note to them?"}


def stopping(read, today):
    all_ = [(s["machine"], date.fromisoformat(s["began"][:10])) for s in read("stops")]
    machines = {m for m, _ in all_}
    for m in machines:
        days = [d for who, d in all_ if who == m and d <= today]
        span = (today - min(days)).days + 1 if days else 0
        new = sum((today - d).days < WEEK for d in days)
        if span >= 4 * WEEK and new > 1:
            before = (len(days) - new) / (span - WEEK) * WEEK
            yield {"kind": "machine", "name": m, "chance": tail(len(days), new, WEEK / span) * len(machines), "head": f"{m} stopped {new} times in the last 7 days.",
                   "so": f"Before, it was {'about ' + format(before, '.1f') if before >= .1 else 'hardly ever'}{' a week' if before >= .1 else ''}.", "ask": f"Why does {m} keep stopping?", "offer": "Shall I look into why?"}


def late(read, today):
    all_ = [(k, s) for k, r in finds.replay(read, today).items() for s in r["said"] if s["real"] and (today - date.fromisoformat(s["due"])).days <= 3 * WEEK]
    still = {("invoice", i["id"]) for i in read("invoices") if not i["paid"] and i["status"] != "cancelled"} | {("purchase", p["id"]) for p in read("purchases") if p["status"] not in ("received", "cancelled")}
    now = [(k, s) for k, s in all_ if (k, s["id"]) in still]
    for kind, s in now:
        n, bill = (today - date.fromisoformat(s["due"])).days, kind == "invoice"
        yield {"kind": "customer" if bill else "supplier", "name": s["who"], "chance": s["chance"] * len(now), "head": f"{s['who']} is {n} {'day' if n == 1 else 'days'} late with {'invoice' if bill else 'purchase order'} {s['id']}.",
               "so": f"They were on time {s['of'] - s['was']} of the last {s['of']} times.", "ask": f"Draft a {'friendly reminder' if bill else 'question about the delivery'} to {s['who']}", "offer": "Shall I draft a note to them?"}


NEEDS = {"orders": {"customer", "order"}, "stops": {"machine"}, "invoices": {"customer", "invoice"}, "purchases": {"supplier", "purchase"}}


def first(read, may=None, today=None):
    """The one thing that luck explains least, or nothing. `may` is what this person sees, and nothing else is looked at."""
    today, seen = today or date.today(), lambda name: read(name) if may is None or NEEDS[name] <= set(may) else []
    out = [x for look in (silent, stopping, late) for x in look(seen, today) if x["chance"] <= RARE]
    return min(out, key=lambda x: (x["chance"], x["name"]), default=None)
