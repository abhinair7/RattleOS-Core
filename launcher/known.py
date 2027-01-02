"""What each colleague is asked most, answered from the records alone: which orders can go out, which machine stops most, who delivers late,
and what to buy. An answer names where it comes from. Whatever isn't here is looked up by the desktop's other ways, or by a model."""

from collections import Counter
from datetime import date, datetime, timedelta
import re

from . import exact
from .colleagues import count
from .ontology import near


def ships(desk, read, money, said=""):
    ready = next((n for n in read("summary").get("needs", []) if n["kind"] == "ship"), None)
    if not ready:
        waits = [o for o in read("orders") if o["status"] == "open"]
        if not waits:
            return "No order is open.", [], ""
        counted = {p["name"] for p in read("products") if p["counted"]}
        if blind := [o for o in waits if any(line["product"] not in counted for line in o["lines"])]:
            return (f"Nobody has entered {'any stock yet' if not counted else 'the stock of everything on them'}, so I can’t say which of the {count(len(waits), 'open order')} can go out." if len(blind) == len(waits) else
                    f"None that I can be sure of. For {len(blind):,} of the {count(len(waits), 'open order')}, nobody has entered the stock."), [], "Count what is on the shelf, or bring in a list of your stock, and I can say it."
        return "No open order can go out yet. Something is missing for each.", [], "An order can go out once every product on it is in stock."
    orders = {o["id"]: o for o in read("orders")}
    return (f"{count(len(ready['orders']), 'order')} can go out now, worth {money(ready['money'])}.", [(f"Order {i}, {orders[i]['customer']}", money(orders[i]["total"])) for i in ready["orders"][:20]], "Everything on them is in stock.")


def stops(desk, read, money, said="", days=90):
    if not read("machines"):
        return "No machines are in the records yet, so I can’t say which one stops.", [], ""
    now = datetime.now()
    since = [s for s in read("stops") if s["began"] >= f"{now - timedelta(days):%Y-%m-%d}"]
    if not since:
        return f"No machine stopped in the last {days} days.", [], ""
    hours, why = Counter(), {}
    for s in since:
        hours[s["machine"]] += (datetime.fromisoformat(s["ended"]) if s["ended"] else now).timestamp() - datetime.fromisoformat(s["began"]).timestamp()
        why.setdefault(s["machine"], Counter())[s["reason"]] += 1
    often = Counter(s["machine"] for s in since)
    worst = max(often, key=lambda m: (often[m], hours[m]))
    longest = max(hours, key=lambda m: hours[m])
    more = "" if longest == worst else f" {longest} stood still longest."
    return (f"{worst} stopped most: {count(often[worst], 'time')} in {days} days, mostly for “{why[worst].most_common(1)[0][0]}”.{more}", [(m, f"{count(often[m], 'stop')}, {hours[m] / 3600:.0f} hours") for m in sorted(often, key=lambda m: (-often[m], -hours[m]))[:6]],
            "Counted from the stops that were written down.")


def late(desk, read, money, said=""):
    due = sorted(((min(line["due"] for line in p["lines"] if line["due"]), p) for p in read("purchases") if p["status"] == "open" and p["late"] and any(line["due"] for line in p["lines"])), key=lambda x: x[0])
    if not due:
        return "Every open delivery is still on time." if any(p["status"] == "open" for p in read("purchases")) else "No purchase order is open.", [], ""
    first, p = due[0]
    return f"{p['supplier']} is late: purchase order {p['id']} was due {near(first)}." if len(due) == 1 else f"{len(due)} deliveries are late. {p['supplier']} has kept us waiting longest.", [(f"Purchase order {p['id']}, {p['supplier']}", ", ".join(line["material"] for line in p["lines"])) for _, p in due], ""


def buy(desk, read, money, said=""):
    all_ = read("materials")
    try:  # The buying plan looks ahead, and a reorder level only down. The page in the browser has none, and a colleague doesn't see it.
        plans, names, limit = vars(desk)["supply"].view()["materials"], {m["id"]: m for m in all_}, (date.today() + timedelta(7)).isoformat()
        soon = sorted((m for m in plans if m["id"] in names and m["plan"] and m["plan"].get("by") and m["plan"]["by"] <= limit), key=lambda m: m["plan"]["by"])
    except (ValueError, OSError, KeyError):
        soon = []
    if soon:
        first, week = soon[0]["plan"]["by"] <= date.today().isoformat(), [(names[m["id"]]["name"], f"{m['plan']['amount']:,g} {names[m['id']]['unit']}, order by {near(m['plan']['by']).removeprefix('on ')}") for m in soon]
        now = [m for m in soon if m["plan"]["by"] <= date.today().isoformat()]
        return (f"Order {listed([names[m['id']]['name'] for m in now])} today." if first else "Nothing has to be ordered today.") + (f" {count(len(soon) - len(now), 'more material')} within a week." if len(soon) > len(now) else ""), week, "From the buying plan: what is used, what is on its way, and how late each supplier usually is."
    low, blind = [m for m in all_ if m["low"]], sum(not m["counted"] for m in all_)
    if not all_ or blind == len(all_):
        return f"{'Nobody has entered any stock of materials yet' if all_ else 'No materials are in the records yet'}, so I can’t say what has to be ordered.", [], "A list of your materials with what is in stock puts that right." if all_ else ""
    need, coming = [m for m in low if not m["on_order"]], [m for m in low if m["on_order"]]
    if not need:
        return "Nothing has to be ordered now." + (f" {count(len(coming), 'material')} {'runs' if len(coming) == 1 else 'run'} low, and more is on its way." if coming else ""), [], ""
    return (f"{count(len(need), 'material')} {'is' if len(need) == 1 else 'are'} at or below the reorder level, with nothing on its way.", [(m["name"], f"{m['stock']:g} {m['unit']} left, reorder at {m['reorder']:g}") for m in need[:8]],
            f"{count(len(coming), 'more material')} {'runs' if len(coming) == 1 else 'run'} low, but {'is' if len(coming) == 1 else 'are'} already ordered." if coming else "")


NEEDS = {  # What needs somebody, as something to do.
    "ship": lambda n: f"Send out {'order' if len(n['orders']) == 1 else 'orders'} {listed(n['orders'])}", "owed": lambda n: f"Ask {n['customer']} for {'invoice' if len(n['invoices']) == 1 else 'invoices'} {listed(sorted(n['invoices']))}",
    "delivery": lambda n: f"Call {n['supplier']} about purchase order {n['purchase']}", "missing": lambda n: f"Find what is missing for order {listed(n['orders'])} of {n['customer']}", "part": lambda n: f"Order {n['material']}",
    "stopped": lambda n: f"Get {n['machine']} running: {n['reason'][:1].lower()}{n['reason'][1:]}", "decide": lambda n: f"Decide: {n['title']}",
    "promised": lambda n: f"Send out order {n['orders'][0]}, which was promised for {near(n['since']).removeprefix('on ')}" if len(n["orders"]) == 1 else f"Look at the {len(n['orders']):,} open orders that are past the day they were promised",
}


ALIKE = {"owed": "more late payer", "missing": "more order that can’t be finished", "delivery": "more late delivery", "part": "more material to order", "stopped": "more stopped machine", "decide": "more decision"}


def listed(names):
    names = [str(n) for n in names]
    if len(names) > 6:
        return f"{', '.join(names[:3])} and {len(names) - 3:,} more"
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def today(desk, read, money, said=""):
    needs = [(NEEDS[n["kind"]](n), n) for n in read("summary").get("needs", []) if n["kind"] in NEEDS]
    if not needs:
        return "Nothing needs you right now.", [], ""
    first, n = needs[0]
    after, more = needs[1:6], {}
    for what, one in needs[6:] if len(needs) > 9 else ():  # Nobody reads 600 lines. What is alike stands in one.
        more.setdefault(one["kind"], []).append(one)
    after = after if more else needs[1:]
    after += [(f"{count(len(all_), ALIKE.get(kind, 'more like that'), ALIKE.get(kind, 'more like that') + 's')}", {"money": sum(o.get("money") or 0 for o in all_)}) for kind, all_ in more.items()]
    worth = f", worth {money(n['money'])}" if n.get("money") else ""
    return f"{first}{worth}." + (f" {count(len(needs) - 1, 'more thing')} after that." if len(needs) > 1 else ""), [(what, money(n["money"]) if n.get("money") else "") for what, n in after], "The first is what helps most and can be done at once."


def why(desk, read, money, said=""):
    names = sorted((m["name"] for m in read("machines")), key=len, reverse=True)
    name = next((n for n in names if n.casefold() in said and re.search(rf"(?<!\w){re.escape(n.casefold())}(?!\w)", said)), None)
    if not name:  # Why sales are down is another question.
        return stops(desk, read, money) if re.search(r"\bmachines?\b", said) else None
    now = datetime.now()
    since = [s for s in read("stops") if s["machine"] == name and s["began"] >= f"{now - timedelta(90):%Y-%m-%d}"]
    if not since:
        return f"{name} didn’t stop in the last 90 days.", [], ""
    often = Counter(s["reason"] for s in since)
    first, n = often.most_common(1)[0]
    return (f"“{first}” stopped {name} most: {n} of {count(len(since), 'time')} in 90 days. Start there." if len(often) > 1 else f"“{first}” stopped {name} each time: {count(n, 'time')} in 90 days.", [(r, count(k, "stop")) for r, k in often.most_common(6)],
            "These are the reasons that were written down at each stop. What lies behind them, somebody at the machine has to look at.")


def earned(desk, read, money, said=""):
    """Money by the month. The records hold what was invoiced and paid, and not everything that a company spends."""
    now, bills = datetime.now(), read("invoices")
    months = [(now.year - (now.month - 1 - i < 0), (now.month - 1 - i) % 12 + 1) for i in range(6)]
    sums = [tuple(sum(b["total"] for b in bills if str(b[k] or "").startswith(f"{y}-{m:02d}")) for k in ("day", "paid")) for y, m in months]
    name = lambda i: f"{datetime(*months[i], 1):%B}"  # noqa: E731
    if not bills:
        ordered = [sum(o["total"] for o in read("orders") if o["status"] != "cancelled" and o["day"].startswith(f"{y}-{m:02d}")) for y, m in months]
        at = 1 if "last month" in said else 0
        return ("No invoices are in the records yet, so I can’t say what came in." + (f" The orders of {name(at)} come to {money(ordered[at])}{' so far' if not at else ''}." if any(ordered) else ""),
                [("Month", "Ordered"), *((name(i), money(n)) for i, n in enumerate(ordered))] if any(ordered) else [], "Cancelled orders are left out." if any(ordered) else "")
    if not any(any(s) for s in sums):
        return "Nothing was invoiced in the last six months.", [], ""
    at = 1 if "last month" in said else 0
    return (f"We invoiced {money(sums[at][0])} in {name(at)}{' so far' if not at else ''}, and customers paid {money(sums[at][1])}." + (f" In {name(1)} it was {money(sums[1][0])}, and they paid {money(sums[1][1])}." if not at else ""),
            [("Month", "Invoiced", "Paid"), *((name(i), money(a), money(b)) for i, (a, b) in enumerate(sums))], "If that is a profit, these records can’t say. Wages, rent and power aren’t all in them.")


def behind(desk, read, money, said=""):
    rows = [(f"Work order {j['id']}", "late") for j in read("work_orders") if j["status"] == "late"] + [(f"Purchase order {p['id']}, {p['supplier']}", "not delivered") for p in read("purchases") if p["status"] == "open" and p["late"]]
    rows += [(f"Invoice {b['id']}, {b['customer']}", money(b["total"])) for b in read("invoices") if b["status"] in ("late", "overdue")]
    today_ = f"{datetime.now():%Y-%m-%d}"
    rows += [(f"Order {o['id']}, {o['customer']}", f"promised for {near(o['due']).removeprefix('on ')}") for o in read("orders") if o["status"] == "open" and o["due"] and o["due"] < today_]
    return (f"{count(len(rows), 'thing')} {'is' if len(rows) == 1 else 'are'} late.", rows[:8], "") if rows else ("Nothing is late.", [], "")


# Which drawer the question belongs to, and the words that ask it.
def one(desk, read, money, said):
    """One order or invoice by its number: where it stands, and the day that counts."""
    kind, number = re.search(r"\b(order|invoice) (?:number |no\.? |#)?(\d+)\b", said).groups()
    found = next((r for r in read(kind + "s") if str(r["id"]) == number), None)
    if not found:
        return f"There is no {kind} {number} in these records.", [], ""
    day = lambda d: f"{date.fromisoformat(d[:10]):%b %-d, %Y}"
    if kind == "invoice":
        state = f"paid on {day(found['paid'])}" if found.get("paid") else "not paid"
        due = f" It was due {day(found['due'])}." if found.get("due") and found["due"] < str(date.today()) else f" It is due {day(found['due'])}." if found.get("due") else ""
        return f"Invoice {number} to {found['customer']}: {money(found['total'])}, {state}.{due}", [], "From the invoices."
    wanted = f"It is wanted by {day(found['due'])}." if found.get("due") else "No day it is wanted by is written down."
    state = f"was shipped on {day(found['shipped'])}" if found["status"] == "shipped" and found.get("shipped") else f"is {found['status']}"
    return f"Order {number} for {found['customer']} {state}, worth {money(found['total'])}.{'' if found['status'] != 'open' else ' ' + wanted}", [], "From the orders."


def enough(desk, read, money, said=""):
    if not (counted := [p for p in read("products") if p["counted"]]):
        return "Nobody has entered any stock yet, so I can’t say.", [], "Count what is on the shelf, or bring in a list of it."
    low = [p for p in counted if p["reorder"] and p["stock"] <= p["reorder"]]
    if not low:
        return "Yes. No product is at or below its reorder level.", [], "From the stock and the reorder levels."
    return (f"Not of everything. {count(len(low), 'product')} {'is' if len(low) == 1 else 'are'} at or below the reorder level.",
            [(p["name"], f"{p['stock']:g} left, reorder at {p['reorder']:g}") for p in low[:20]], "From the stock and the reorder levels.")


def lasting(read, days=90):
    """[(days that the stock lasts, product, in stock)], the shortest first. What open orders need is taken off, and the rest goes at the pace of the last months."""
    since, gone, need = str((datetime.now() - timedelta(days=days)).date()), Counter(), Counter()
    for o in read("orders"):
        for line in o["lines"]:
            if o["status"] == "open":
                need[line["product"]] += line["quantity"]
            elif o["status"] == "shipped" and o["day"] >= since:
                gone[line["product"]] += line["quantity"]
    return sorted((int((p["stock"] - need[p["name"]]) / (gone[p["name"]] / days)) if p["stock"] >= need[p["name"]] and gone[p["name"]] else 0, p["name"], p["stock"]) for p in read("products") if p["counted"] and (gone[p["name"]] or need[p["name"]] > p["stock"]))


def runs_out(desk, read, money, said=""):
    if not (found := lasting(read)):
        return "I can’t say it yet. It takes the stock of your products, and orders of the last three months.", [], "Bring in both, and I count the days for each."
    name = found[0][1]
    return (f"{name} runs out first" + (": open orders need more than there is." if found[0][0] <= 0 else f", in about {count(found[0][0], 'day')}."), [(n, f"{'Gone with the open orders' if d <= 0 else count(d, 'day')}, {stock:,} in stock") for d, n, stock in found[:8]],
            "At the pace of the last 90 days, after what open orders need. What is being made or on its way isn’t counted.")


ASKED = (
    ("order", r"(?:when (?:is|was)|where is|what(?:'s| is) the (?:status|state) of|status of|what about)\b.*\b(?:order|invoice) (?:number |no\.? |#)?\d+(?: due| wanted| now| at)?$", one),
    ("product", r"do we have enough (?:stock|inventory|products?|of everything)(?: left| on hand)?$|is (?:our |the )?(?:stock|inventory) (?:enough|ok|okay|fine|healthy)$", enough),
    ("product", r"(?:which|what).*\b(?:runs?|running|run) out\b(?: (?:first|next|soon))?|how (?:long|many days) (?:does|do|will|is) .*\b(?:stock|shelf|inventory)\b.*\blast|when (?:do|will) we run out", runs_out),
    ("order", r"(?:which|what|how many)\b.*\b(?:can|could|ready to|able to|may)\b.*\b(?:ship|go out|leave|be sent)|what (?:can|could) (?:we )?ship|(?:orders?|anything) ready to (?:ship|go)", ships),
    ("machine", r"why (?:does|do|did|is|has) .*\b(?:stop(?:s|ped|ping)?|break(?:s|ing)? down|fail(?:s|ing)?|down)$", why),
    ("machine", r"(?:which|what) machine.*\b(?:stop\w*|break\w*|fail\w*|stands? still|down)\b.*\b(?:most|often|longest)|worst machine|(?:most|longest) downtime", stops),
    ("supplier", r"(?:which|what|whose|any) (?:suppliers?|vendors?|deliver\w+|purchase orders?).*\b(?:late|overdue|delayed)|who (?:delivers|is delivering|supplies) late|late (?:deliveries|suppliers?)", late),
    (None, r"what (?:should|do|must) (?:i|we) (?:have to |need to )?do(?: first| now| next| today| this morning)*$|what(?:'s| is) (?:most )?(?:urgent|important)(?: now| today)?$|what(?:'s| is| are) (?:our|the|my) (?:biggest|main|top|greatest|largest) (?:risk|problem|worry|issue|concern)s?$|what needs (?:me|us|(?:my |our )?attention|doing)(?: now| today)?$|how are we doing(?: today)?$|(?:is there )?(?:anything|something)(?: that)?(?: (?:i|we) (?:should|need to|have to))? (?:worry|be worried) about(?: today| now)?$|what (?:should|do) (?:i|we) worry about(?: today| now)?$|what (?:do|should|must) (?:i|we) (?:need to |have to )?know(?: about)?(?: for)?(?: today| now| this morning)+$|(?:give me |my |the |a )*(?:morning |daily )?(?:briefing|brief|rundown)(?: for today| now| please)*$|where (?:should|do) i (?:start|begin)(?: today)?$", today),
    (None, r"what(?:'s| is) (?:late|overdue|behind)$|(?:is )?anything late$", behind),
    ("invoice", r"(?:how much|what) (?:money )?(?:did|do|have|are) we (?:make|made|earn|earned|making|earning)(?: money)?(?: last month| this month| so far)*$|are we (?:profitable|making (?:money|a profit))$|how(?:'s| is) (?:the |our )?business(?: going| doing)?$|(?:what(?:'s| is) )?our (?:profit|cash ?flow|income)$", earned),
    ("purchase", r"what (?:should|do|must) (?:we|i) (?:need to |have to )?(?:order|buy|reorder|purchase)(?: next| now| today| soon)?$|(?:anything|what) to (?:order|reorder|buy)(?: next| now| today)?$", buy),
)


def how_to_begin(said):
    return bool(re.search(r"\bwhat (?:do|should|can) (?:i|we) do\b", said))


def answer(desk, text, read, money, lines=None, once=False):
    """The answer to one of these questions, or None."""
    said = " ".join(str(text).casefold().replace("’", "'").split()).rstrip("?!. ")
    if re.search(r"[.!?] \S", str(text).strip()) and how_to_begin(said):  # "Our backup was never tried. What do I do first?" asks about that, and not about the day.
        return None
    if found := exact.answer(desk, text, read, money, lines):
        return {"drawer": None, "say": found[0], "more": found[2], "rows": found[1], "how": "", **({"letter": found[3]} if len(found) > 3 and found[3] else {})}
    if not once and (found := exact.both(desk, text, read, money, lines)):
        return {"drawer": None, "say": found[0], "more": "", "rows": [], "how": ""}
    for drawer, words, how in ASKED:
        if len(said) < 200 and re.search(rf"(?<!\w)(?:{words})(?!\w)" if not words.endswith("$") else rf"(?<!\w)(?:{words})", said):
            if found := how(desk, read, money, said):
                return {"drawer": drawer, "say": found[0], "rows": found[1], "how": found[2]}
    return None
