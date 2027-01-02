"""What somebody in sales asks before the day begins: whom to call and what to say, who is about to stay away, and what next month brings.
All of it is worked out from the orders and invoices that are here. No model runs, and each forecast says how far off the same way would have
been in the months before."""

from collections import Counter, defaultdict
from datetime import date, timedelta
import re
from statistics import mean, median

from . import mistakes
from .colleagues import count
from .ontology import near

WORK = (
    ("brief", r"(?:prep\w*|brief|ready|get ready) (?:me |us )?(?:for|on|about) (?:an?|the|my|our)? ?(?:call|meeting|visit|talk|demo|customer)|(?:call|meeting|account) (?:prep\w*|brief\w*|plan|research)|(?:account )?research on|what should i (?:say|tell|talk about|know)\b.*\b(?:to|with|about|before)|brief me on|tell me about"),
    ("risk", r"(?:customers?|accounts?|clients?|deals?|buyers?|revenue)\b.*\b(?:at risk|los\w+|leav\w+|stay\w* away|getting worse|gone quiet|churn\w*|slip\w*|drift\w*)|(?:losing|lose|lost)\b.*\b(?:customers?|accounts?|clients?)|\bchurn\b|who (?:stopped|has stopped) (?:buying|ordering)|whom? should (?:i|we) call"),
    ("next", r"(?:sales|revenue|order) forecasts?|forecast (?:our |the |my |next )?(?:sales|revenue|orders?|month\w*)|(?:what|how much) (?:will|do|can|are|might) we (?:sell|expect to sell|going to sell|make in sales)\b.*\bnext month|how will next month (?:be|look|go)|what (?:does|will) next month (?:look like|bring)"),
    ("clean", r"(?:which|what|any|are there|find|show)\b.*\b(?:records?|data|entries|customers?|accounts?|crm)\b.*\b(?:mistakes?|errors?|wrong|duplicates?|duplicated|twice|double|missing|incomplete|dirty)|(?:pipeline|crm|data) (?:hygiene|quality|clean\w*)|clean up (?:our|the|my) (?:records?|data|crm|customers?|pipeline)|\bduplicates?\b"),
)


def wanted(text):
    if re.search(r"(?i)\d ?(?:%|percent)|^\W*how (?:do|can|should|would|to)\b.*\ba (?:\w+ )?(?:customer|client)\b", str(text)):  # It brings its own numbers, or asks how it is done.
        return None
    return next((kind for kind, words in WORK if re.search(rf"(?i)(?<!\w)(?:{words})", str(text))), None)


def when(day):
    return near(day).removeprefix("on ")


def rhythm(orders, today):
    """For each customer with at least four orders: the middle number of days between two, the longest that it ever was, and how long it's been now."""
    days = defaultdict(set)
    for o in orders:
        if o["status"] != "cancelled":
            days[o["customer"]].add(o["day"])
    out = {}
    for name, all_ in days.items():
        all_ = [date.fromisoformat(d) for d in sorted(all_)]
        if len(all_) >= 4:
            gaps = [(b - a).days for a, b in zip(all_, all_[1:])]
            out[name] = (median(gaps), max(gaps), (today - all_[-1]).days, all_[-1].isoformat())
    return out


def quiet(orders, today):
    """Who has been silent for longer than ever before, and for at least twice as long as usual, with what they bought in the year before."""
    since, worth = (today - timedelta(365)).isoformat(), Counter()
    for o in orders:
        if o["status"] != "cancelled" and o["day"] >= since:
            worth[o["customer"]] += o["total"]
    found = [(name, usual, now, last, worth[name]) for name, (usual, longest, now, last) in rhythm(orders, today).items() if now > longest and now >= 2 * usual and now >= 14]
    return sorted(found, key=lambda f: (-f[4], f[0]))


def risk(desk, read, money, text, today):
    orders = read("orders")
    known, found = rhythm(orders, today), quiet(orders, today)
    buyers = {o["customer"] for o in orders if o["status"] != "cancelled"}
    how = f"I compared each customer’s silence with their own rhythm. {len(known):,} of {count(len(buyers), 'customer')} {'has' if len(known) == 1 else 'have'} ordered on four days or more, which it takes to know one."
    if not known:
        return {"say": "I can’t tell yet: nobody has ordered often enough to have a rhythm.", "how": how}
    if not found:
        return {"say": "Nobody is staying away.", "more": "Every customer with a rhythm has ordered within it.", "how": how}
    name, usual, now, _, worth = found[0]
    return {"say": f"Call {name} first." if len(found) > 1 else f"{name} is staying away.", "more": f"They usually order every {count(round(usual), 'day')}, and now it has been {now}. They bought for {money(worth)} in the last year.",
            "rows": [[f[0], f"silent for {f[2]} days, usually {round(f[1])}", money(f[4])] for f in found[:8]], "how": how, "asks": [f"Prepare me for a call with {name}"]}


def brief(desk, read, money, text, today):
    customers = read("customers")
    said = " ".join(text.casefold().split())
    hits = [c for c in customers if c["name"].casefold() in said and re.search(rf"(?<!\w){re.escape(c['name'].casefold())}(?!\w)", said)]
    if not hits:  # "Kestrel" is Kestrel Drones, as long as nobody else is called so.
        firsts = Counter(c["name"].split()[0].casefold() for c in customers)
        hits = [c for c in customers if firsts[(w := c["name"].split()[0].casefold())] == 1 and len(w) > 3 and w in said and re.search(rf"(?<!\w){re.escape(w)}(?!\w)", said)]
    if not hits:
        if re.search(r"(?i)tell me about|what should i", text):
            return None  # About something else.
        if not customers:
            return {"say": "No customers are in the records yet.", "go": ["bring", "Bring in a file"]}
        return {"say": "With whom?", "asks": [f"Prepare me for a call with {whom(read, today)}"]}
    c = max(hits, key=lambda c: len(c["name"]))
    orders = sorted((o for o in read("orders") if o["customer"] == c["name"] and o["status"] != "cancelled"), key=lambda o: o["day"])
    bills = [b for b in read("invoices") if b["customer"] == c["name"] and b["status"] not in ("paid", "cancelled")]
    late = sorted((b for b in bills if b["due"] < today.isoformat()), key=lambda b: b["due"])
    open_ = [o for o in orders if o["status"] == "open"]
    behind = [o for o in open_ if o["due"] and o["due"] < today.isoformat()]
    year = (today - timedelta(365)).isoformat()
    worth, before = sum(o["total"] for o in orders if o["day"] >= year), sum(o["total"] for o in orders if (today - timedelta(730)).isoformat() <= o["day"] < year)
    goods = Counter()
    for o in orders:
        for line in o["lines"]:
            goods[line["product"]] += line["quantity"]
    usual = rhythm(orders, today).get(c["name"])
    silent = quiet(orders, today)
    if behind:  # What they will bring up themselves comes first.
        first, why = f"Say when order {behind[0]['id']} comes. It was promised for {when(behind[0]['due'])}.", "They will ask, so be first."
    elif late:
        owed, days = sum(b["total"] for b in late), (today - date.fromisoformat(late[0]["due"])).days
        first, why = f"Ask what is wrong with {'invoice ' + str(late[0]['id']) if len(late) == 1 else str(len(late)) + ' invoices'}. {money(owed)} is up to {count(days, 'day')} late.", "Ask before you offer anything new. An open bill is often an open complaint."
    elif silent:
        first, why = f"Ask what changed. They usually order every {count(round(usual[0]), 'day')}, and it has been {usual[2]}.", "Ask, and don’t sell in the first minute."
    elif goods:
        top = goods.most_common(1)[0][0]
        first, why = f"Ask how {top} is working out.", "It’s what they buy most, and nothing is late between you."
    else:
        first, why = "Ask what they need. They haven’t ordered yet.", ""
    rows = [["Talk to", ", ".join(filter(None, (c["contact"], c["phone"], c["email"])))], ["Bought in the last year", money(worth) + (f", {money(before)} the year before" if before else "")],
            ["Buys mostly", ", ".join(name for name, _ in goods.most_common(3))], ["Last order", f"{when(orders[-1]['day'])}, {money(orders[-1]['total'])}" if orders else ""],
            ["Usual rhythm", f"every {count(round(usual[0]), 'day')}" if usual else ""], ["On its way", ", ".join(f"order {o['id']}" + (f", promised for {when(o['due'])}" if o["due"] else "") for o in open_[:3])],
            ["Still to pay", f"{money(sum(b['total'] for b in bills))} on {count(len(bills), 'invoice')}" if bills else ""]]
    rows = [r for r in rows if r[1]]
    return {"say": first, "more": why, "rows": rows, "how": "From your orders and invoices, as they are right now.", "copy": f"{c['name']}\n\n{first} {why}\n\n" + "\n".join(f"{a}: {b}" for a, b in rows) + "\n", "press": ["Copy the brief", "Copied."], "kinds": ["customer"]}


def monthly(orders, today):
    """What was ordered in each whole month, the oldest first. The first month may have begun before the records did, so it's left out."""
    sums = Counter()
    for o in orders:
        if o["status"] != "cancelled":
            sums[o["day"][:7]] += o["total"]
    if not sums:
        return []
    y, m = map(int, min(sums).split("-"))
    out = []
    while (y, m) < (today.year, today.month):
        out.append((f"{y}-{m:02d}", sums[f"{y}-{m:02d}"]))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out[1:]


def whom(read, today):
    """Whom a call would help most: who stays away, or else who owes most, or buys most."""
    orders = read("orders")
    if silent := quiet(orders, today):
        return silent[0][0]
    customers = read("customers")
    return max(customers, key=lambda c: (c["owes"], c["orders"]))["name"] if customers else None


def next_(desk, read, money, text, today):
    whole = monthly(read("orders"), today)
    if len(whole) < 3:
        return {"say": "I can’t say that honestly yet.", "more": f"It takes three whole months of orders, and there {'is' if len(whole) == 1 else 'are'} {len(whole) or 'none'}.", "how": ""}
    guess = lambda past: mean(n for _, n in past[-3:])  # noqa: E731  Few months carry nothing finer than their middle.
    tries = [(guess(whole[:i - 1]), whole[i][1]) for i in range(4, len(whole))]  # This month isn't over, so next month lies two months ahead of the last whole one.
    middle, misses = guess(whole), sorted(abs(a - b) for a, b in tries)
    coming = f"{(today.replace(day=1) + timedelta(32)):%B}"
    shares = [abs(a - b) / b for a, b in tries if b]
    if len(tries) < 3:
        say, more = f"About {money(round(middle, -4))} in {coming}, if it goes on like this.", "Don’t lean on it. It takes seven whole months to try it fairly on your past, and until then nobody knows how far off it is."
    else:
        say, more = f"About {money(round(middle, -4))} in {coming}, give or take {money(round(misses[int(.8 * (len(misses) - 1) + .5)], -4))}.", f"Tried on {count(len(tries), 'month')} of your past, the same way was {mean(shares):.0%} off on average." if shares else ""
    return {"say": say, "more": more,
            "rows": [["Month", "Ordered"], *[[f"{date.fromisoformat(m + '-01'):%B}", money(n)] for m, n in whole[-6:]]], "how": "It is the middle of the last three whole months. A finer way has to beat this one first, on months that it hasn’t seen."}


def clean(desk, read, money, text, today):
    found = [f for f in mistakes.findings(desk.file) if f["count"]]
    if re.search(r"(?i)twice|duplicat|double", text):
        found = [f for f in found if f["name"] == "Customers that look the same"]
        if not found:
            return {"say": "No customer is in there twice.", "more": "", "how": "Two names count as one if only the form of the company, spaces or signs differ."}
    if not found:
        return {"say": "I found no mistakes in the records.", "more": "", "how": "Checked just now: invoices, dates, prices, addresses and names that are there twice."}
    n = sum(f["count"] for f in found)
    return {"say": f"{count(n, 'record')} {'needs' if n == 1 else 'need'} a look.", "more": f"{found[0]['name']}: {found[0]['count']:,}. {found[0]['advice']}", "rows": [[f["name"], f"{f['count']:,}", ", ".join(map(str, f["which"][:2]))] for f in found[:8]],
            "how": "Checked just now, all records.", "go": ["health", "Open Health"]}


def answer(desk, text, read, money, today=None):
    """The answer to one of these, or None."""
    kind = wanted(text)
    if not kind or not desk.ready():
        return None
    said = {"brief": brief, "risk": risk, "next": next_, "clean": clean}[kind](desk, read, money, text, today or date.today())
    return said and {"id": "sales", "drawer": "customer" if kind != "clean" else None, "rows": [], "how": "", "more": "", **said}
