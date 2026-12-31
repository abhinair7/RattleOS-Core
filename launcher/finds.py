"""What nobody asked about but should know: found in the records across departments, worked out exactly, and said at most two at a time.

Predictions are kept honest by replaying the past. For each invoice and delivery that is settled, the prediction is made again from only what was
known on that day, and counted as right or wrong. How strongly the record speaks for a colleague is a bet against the usual rate that can't be
won by luck, however often somebody looks. Only who has earned it that way may ask to change something about how Rattle OS talks, one change at a
time, with a yes, out of a fixed list. Rules for AI, the gate and the kernel aren't on that list.
"""

from collections import defaultdict
from datetime import date
from heapq import heappop, heappush
import json
from math import exp, log
from statistics import median

from apps import business
from . import instinct
from .colleagues import count
from .ontology import near
from .reckon import share

ENOUGH = 20  # Odds that luck reaches in at most one of twenty trials.
LEAST = 3  # Cases of somebody's own before anything is predicted about them.


def find(id_, room, cents, about, names, say, so):
    return {"id": id_, "room": room, "money": cents, "about": set(about), "names": set(filter(None, names)), "say": say, "so": so}


def finds(desk, read, money, today=None):
    today = today or date.today()
    orders, invoices, materials, products, purchases = (read(n) for n in ("orders", "invoices", "materials", "products", "purchases"))
    needs, by, out = business.run(desk.file, "summary", {}).get("needs", []), {o["id"]: o for o in orders}, []
    late = defaultdict(list)
    for i in invoices:
        if i["status"] in ("late", "overdue"):
            late[i["customer"]].append(i)
    open_ = [o for o in orders if o["status"] == "open"]
    ready = {i for n in needs if n["kind"] == "ship" for i in n["orders"]}
    for o in open_:
        if owed := late.get(o["customer"]):
            total = sum(i["total"] for i in owed)
            out.append(find(f"owes:{o['id']}", "finance", o["total"], {"invoice", "order", "customer"}, {o["customer"]}, f"{o['customer']} owes {money(total)} that is overdue, and order {o['id']} for them {'could go out today' if o['id'] in ready else 'is open'}, worth {money(o['total'])}.", "Ask for the payment before it leaves."))
    for n in needs:
        if n["kind"] == "delivery" and n["orders"]:
            who = [by[i]["customer"] for i in n["orders"] if i in by]
            out.append(find(f"holds:{n['purchase']}", "purchasing", n["money"], {"purchase", "supplier", "material", "order", "job"}, {n["supplier"], n["material"], *who}, f"The late {n['material']} from {n['supplier']} holds up {'order' if len(n['orders']) == 1 else 'orders'} {', '.join(map(str, n['orders']))}, worth {money(n['money'])}.", "One call to the supplier is worth that much."))
    for m in read("machines"):
        held = [o for o in open_ if m["stopped"] and m["job"] and any(line["product"] == m["job"]["product"] for line in o["lines"])]
        if held:
            out.append(find(f"stands:{m['name']}", "production", sum(o["total"] for o in held), {"machine", "job", "order", "product"}, {m["name"], m["job"]["product"], *(o["customer"] for o in held)}, f"{m['name']} stands still while {count(len(held), 'open order')} worth {money(sum(o['total'] for o in held))} {'waits' if len(held) == 1 else 'wait'} for its {m['job']['product']}.", "That machine comes first."))
    want = defaultdict(int)
    for o in open_:
        for line in o["lines"]:
            want[line["product"]] += line["quantity"]
    price = {p["name"]: p for p in products}
    for name, n in want.items():
        if (p := price.get(name)) and p["counted"] and n > p["stock"]:
            out.append(find(f"short:{name}", "stock", (n - p["stock"]) * p["price"], {"product", "order", "job"}, {name}, f"{n} of {name} are ordered and {p['stock']} are there.", f"{n - p['stock']} have to be made or bought before all of it can go out."))
    # What one of a product takes in material, against what it sells for.
    takes = defaultdict(float)
    for m in materials:
        for g in m["goes_into"]:
            takes[g["product"]] += g["quantity"] * m["cost"]
    for name, cost in takes.items():
        if (p := price.get(name)) and p["price"] and cost / p["price"] > .6:
            out.append(find(f"thin:{name}", "sales", 0, {"product", "material", "order"}, {name}, f"{share(cost / p['price'])} of the price of {name} goes into its material alone.", "Wages and machines come on top, so check its price."))
    year = [o for o in orders if (today - date.fromisoformat(o["day"])).days <= 365]
    total, each = sum(o["total"] for o in year), defaultdict(int)
    for o in year:
        each[o["customer"]] += o["total"]
    for c, x in each.items():
        if total and x / total > .25:
            out.append(find(f"share:{c}", "sales", x, {"customer", "order", "invoice"}, {c}, f"{c} makes up {share(round(x / total, 2))} of what was ordered in a year.", "Losing them would hurt the whole company, so somebody should know them well."))
    days, worth = defaultdict(list), defaultdict(list)
    for o in orders:
        days[o["customer"]].append(date.fromisoformat(o["day"]))
        worth[o["customer"]].append(o["total"])
    for c, all_ in days.items():
        gaps = [(b - a).days for a, b in zip(sorted(all_), sorted(all_)[1:])]
        since = (today - max(all_)).days
        if len(gaps) >= 4 and since > 30 and since > 3 * median(gaps) and since > max(gaps):
            out.append(find(f"quiet:{c}", "sales", round(median(worth[c])), {"customer", "order"}, {c}, f"{c} ordered every {median(gaps):.0f} days or so, and has now been quiet for {since}.", "A call now is cheaper than winning them back."))
    paid = defaultdict(list)
    for p in sorted(purchases, key=lambda p: (p["day"], p["id"])):
        for line in p["lines"]:
            paid[line["material"], p["supplier"]].append((line["price"], line["quantity"]))
    for (m, s), all_ in paid.items():
        if len(all_) >= 2 and all_[-2][0] and all_[-1][0] / all_[-2][0] > 1.05:
            more = round((all_[-1][0] - all_[-2][0]) * all_[-1][1])
            out.append(find(f"dearer:{m}:{s}", "purchasing", more, {"purchase", "supplier", "material"}, {m, s}, f"{s} raised the price of {m} by {share(round(all_[-1][0] / all_[-2][0] - 1, 3))} since the time before.", f"On the last purchase that was {money(more)}."))
    for x in instinct.look(read, sure=.01)["tried"]:  # Looked at every time, so it has to be surer than where somebody asked.
        if x["held"]:
            out.append(find(f"link:{x['topic'].id}:{x['what']}", x["topic"].room, 0, x["topic"].about, {v.split(" ", 1)[-1] for _, v in x["claim"]}, f"{x['says']}: {x['all'][0]} of {x['all'][1]} against {x['all'][2]} of {x['all'][3]}.", x["so"]))
    return sorted(out, key=lambda f: -f["money"])


# Predictions, and how good they were

def settled(read, today):
    """What could be predicted: [(kind, who, id, the day it began, the day it was due, the day it came or None, what it is worth)]."""
    out = [("invoice", i["customer"], i["id"], i["day"], i["due"], i["paid"], i["total"]) for i in read("invoices") if i["due"]]
    for p in read("purchases"):
        for line in p["lines"]:
            if line["due"] and p["status"] != "cancelled":
                done = line["last"] if line["good"] + line["bad"] >= line["quantity"] else None
                out.append(("purchase", p["supplier"], p["id"], p["day"], line["due"], done and done[:10], line["price"] * line["quantity"]))
    return sorted(out, key=lambda x: (x[3], x[2]))


def replay(read, today=None):
    """For each kind: every prediction as it would have been made on the day it began, with what was known by then."""
    today = str(today or date.today())
    out = {}
    for kind in ("invoice", "purchase"):
        all_, said, odds = [x for x in settled(read, today) if x[0] == kind], [], 0.0
        coming, by, every = [], {}, [0, 0]  # Who came late so far. Each one counts from the day on which it was known, so a long history is read once.
        for _, who, id_, began, due, came, worth in all_:
            while coming and coming[0][0] <= (began, 0):
                _, w, late = heappop(coming)
                for tally in (by.setdefault(w, [0, 0]), every):
                    tally[0] += 1
                    tally[1] += late
            of, was = by.get(who, (0, 0))
            heappush(coming, ((came, 0), who, False) if came and came <= due else ((due, 1), who, True))
            if of < LEAST:
                continue
            q, usual = (was + 1) / (of + 2), (every[1] + 1) / (every[0] + 2)
            real = (came > due) if came else (True if today > due else None)
            if real is not None:
                odds += log(q / usual) if real else log((1 - q) / (1 - usual))
            said.append({"who": who, "id": id_, "due": due, "worth": worth, "late": q > .5, "chance": q, "of": of, "was": was, "real": real})
        done = [s for s in said if s["real"] is not None]
        out[kind] = {"said": said, "right": sum(s["late"] == s["real"] for s in done), "of": len(done), "odds": exp(odds)}
    return out


def open_ones(read, today=None, record=None):
    """What a colleague expects now, and the day on which everybody will know."""
    today = str(today or date.today())
    return sorted((dict(s, kind=k) for k, r in (record or replay(read, today)).items() for s in r["said"] if s["real"] is None and s["late"] and s["due"] >= today), key=lambda s: s["due"])


def expected(read, today=None, record=None):
    """The next prediction in words, with its record beside it."""
    record = record or replay(read, today)
    for s in open_ones(read, today, record):
        what = f"invoice {s['id']} of {s['who']} will be paid late" if s["kind"] == "invoice" else f"purchase order {s['id']} from {s['who']} will come late"
        r = record[s["kind"]]
        return {"room": "finance" if s["kind"] == "invoice" else "purchasing", "say": f"I expect that {what}: {s['was']} of the last {s['of']} were. We’ll know {near(s['due'])}.", "record": f"{r['right']} of {r['of']} such predictions were right so far." if r["of"] else "This is the first of its kind."}
    return None


# What a proven colleague may ask for. Everything that can be changed this way is in this list.
CHANGES = {"first:finance": ("finance", "invoice", "May I tell you on the start which payments I expect late, without being asked?"),
           "first:purchasing": ("purchasing", "purchase", "May I tell you on the start which deliveries I expect late, without being asked?")}


def held(desk):
    try:
        said = json.loads((desk.home / "ways.json").read_text())
        return {"on": [c for c in said["on"] if c in CHANGES], "no": [c for c in said["no"] if c in CHANGES], "drop": [str(d)[:120] for d in said["drop"]][:200]}
    except (OSError, ValueError, KeyError, TypeError):
        return {"on": [], "no": [], "drop": []}


def keep(desk, ways):
    new = desk.home / "ways.new"
    new.write_text(json.dumps(ways))
    new.chmod(0o600)
    new.replace(desk.home / "ways.json")


def offer(desk, read, record=None):
    ways, record = held(desk), record or replay(read)
    for id_, (room, kind, asks) in CHANGES.items():
        r = record[kind]
        if id_ not in ways["on"] + ways["no"] and r["odds"] >= ENOUGH:
            return {"id": id_, "room": room, "say": f"{r['right']} of my {r['of']} predictions were right, which luck alone would hardly do. {asks}"}
    return None


def decide(desk, id_, yes, read):
    """A person's answer. A yes can be taken back at any time, and a no isn't asked again."""
    ways = held(desk)
    if id_ not in CHANGES:
        raise ValueError("That isn't something that can be changed this way.")
    if yes and id_ not in ways["on"] and (offer(desk, read) or {}).get("id") != id_:
        raise ValueError("Nobody has earned that yet.")
    ways["on"], ways["no"] = [c for c in ways["on"] if c != id_] + [id_] * bool(yes), [c for c in ways["no"] if c != id_] + [id_] * (not yes)
    keep(desk, ways)


def drop(desk, id_):
    ways = held(desk)
    ways["drop"] = list(dict.fromkeys([*ways["drop"], str(id_)[:120]]))[-200:]
    keep(desk, ways)


def beside(desk, read, money, text, said, kinds, most=2):
    """At most two finds that touch what was just asked and answered, and that the answer doesn't say already. A kind that was dropped twice
    stays away."""
    ways, whole = held(desk), f"{text} {said}".casefold()
    tired = {k for k in {d.split(":")[0] for d in ways["drop"]} if sum(d.split(":")[0] == k for d in ways["drop"]) >= 2}
    score = []
    for f in finds(desk, read, money):
        named = sum(n.casefold() in whole for n in f["names"])
        if f["id"] in ways["drop"] or f["id"].split(":")[0] in tired or f["say"].casefold() in whole or not (named or f["about"] & kinds):
            continue
        score.append((named > 0, len(f["about"] & kinds), f["money"], f["id"], f))
    out, seen = [], set()
    for *_, f in sorted(score, key=lambda s: s[:4], reverse=True):
        if not f["names"] & seen:  # Two about the same customer are one too many.
            out.append({k: f[k] for k in ("id", "room", "say", "so")})
            seen |= f["names"]
        if len(out) == most:
            break
    return out
