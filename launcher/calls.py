"""Call cards. While somebody is on a call, what was just heard is looked through for a customer's name or the number of an order or
invoice, and that record comes up. It is a lookup: no model reads the call, nothing of it is written down, and nothing is sent."""

from datetime import date
import difflib
import re

from .voice import NUM

# "We would like to order 50 more" is a new order being asked for, and not order 50.
NUMBERED = re.compile(r"(?<!\bto )(?<!\bwe )(?<!\bcan )(?<!\bll )(?<!\bwill )\b(order|invoice)(?: number| no)? (\d{1,7})\b(?! (?:more|of|units?|pieces?|every|x)\b)")
ASKED = re.compile(r"(?i)\W*(?:listen (?:to|in on) (?:my|this|the) call|(?:i am|i['\u2019]?m) on (?:a|the) call)\W*")  # Typed, said, or tapped.
NOT_YOURS = "Call cards are for the people who take customer calls. Whoever looks after IT can give them to you."
BEFORE = ("from", "at", "with", "for")  # After one of these, the first word of a name is enough: "calling from Polar".


def numbered(said):
    """"forty nine" as 49, so that a number said in words is found too."""
    out, run = [], []

    def close():
        total = part = 0
        for word in run:
            if word == "hundred":
                part = (part or 1) * 100
            elif word == "thousand":
                total, part = total + (part or 1) * 1000, 0
            else:
                part += NUM[word]
        if run:
            out.append(str(total + part))
        run.clear()

    for word in said.split():
        if word in NUM or run and word in ("hundred", "thousand"):
            run.append(word)
        elif not (word == "and" and run and run[-1] in ("hundred", "thousand")):
            close()
            out.append(word)
    close()
    return " ".join(out)


def plain(text):
    return numbered(" ".join(re.findall(r"[^\W_]+", re.sub(r"['\u2019]s\b", "", str(text).casefold())))).split()


def same(heard, word):
    """A long word that was heard a little wrong still counts. A short one has to be right."""
    return heard == word or len(word) >= 6 and difflib.SequenceMatcher(None, heard, word).ratio() >= .8


TWINS = {13: 30, 14: 40, 15: 50, 16: 60, 17: 70, 18: 80, 19: 90}  # Thirteen and thirty sound alike on a phone, and so do the rest.
TWINS.update({b: a for a, b in list(TWINS.items())})


def run_together(words, name):
    """"North Star" for Northstar, or one word of a longer name heard wrong: the whole name, without its spaces, is nearly what was heard."""
    joined = "".join(name)
    return len(joined) >= 10 and any(difflib.SequenceMatcher(None, "".join(words[i:i + size]), joined).ratio() >= .85
                                     for size in range(max(1, len(name) - 1), len(name) + 2) for i in range(len(words) - size + 1))


def named(words, customers):
    """The customer that was named, by the whole name, its first two words, the contact, or one word after "from". None where two fit as well."""
    def said(name, after=None):
        return bool(name) and any(all(same(words[i + j], w) for j, w in enumerate(name)) and (after is None or i and words[i - 1] in after)
                                  for i in range(len(words) - len(name) + 1))

    fits = {}
    for customer in customers:
        name, contact = plain(customer["name"]), plain(customer.get("contact") or "")
        rank = 3 if len(name) > 1 and (said(name) or run_together(words, name)) else 2 if len(name) > 2 and said(name[:2]) or len(contact) > 1 and said(contact) \
            else 1 if name and len(name[0]) >= 4 and said(name[:1], BEFORE) else 0
        if rank:
            fits.setdefault(rank, []).append(customer)
    best = fits.get(max(fits, default=0), [])
    return best[0] if len(best) == 1 else None


def card(read, heard, money, may):
    """What to put in front of whoever is on the call, or None. `may` holds the kinds of record that this person is allowed to see."""
    if "customer" not in may or not (words := plain(heard)):
        return None
    orders = read("orders") if "order" in may else []
    invoices = [i for i in (read("invoices") if "invoice" in may else []) if i.get("status") != "cancelled"]
    customers = read("customers")
    found = list(NUMBERED.finditer(" ".join(words)))
    kind, number = (found[-1][1], found[-1][2]) if found else (None, None)
    held = {r["id"]: r for r in (orders if kind == "order" else invoices)} if kind else {}
    record, caller = held.get(int(number)) if number else None, named(words, customers)
    if number and int(number) % 100 in TWINS:
        twin = held.get(int(number) - int(number) % 100 + TWINS[int(number) % 100])
        if twin and caller:  # The name says which of the two was meant.
            record = twin if twin["customer"] == caller["name"] and (not record or record["customer"] != caller["name"]) else record
        elif twin and record and twin["customer"] != record["customer"]:
            both = sorted((record, twin), key=lambda r: r["id"])
            return {"who": f"{kind.title()} {both[0]['id']} or {both[1]['id']}?", "rows": [[f"{kind.title()} {r['id']}", f"{r['customer']}, {money(r['total'])}"] for r in both]}
        elif twin and not record:
            record = twin
    customer = caller or record and next((c for c in customers if c["name"] == record["customer"]), None)
    if not customer:
        return None
    today, who = str(date.today()), customer["name"]
    day = lambda d: f"{date.fromisoformat(d[:10]):%b %-d}"

    def order(o):
        when = "no day written" if not o.get("due") else f"late since {day(o['due'])}" if o["due"] < today else f"wanted {day(o['due'])}"
        state = when if o["status"] == "open" else f"shipped {day(o['shipped'])}" if o.get("shipped") else o["status"]
        return (f"Order {o['id']}", f"{money(o['total'])}, {state}")

    def invoice(i):
        late = i.get("due") and i["due"] < today
        state = f"paid {day(i['paid'])}" if i.get("paid") else f"overdue since {day(i['due'])}" if late else f"due {day(i['due'])}" if i.get("due") else "not paid"
        return (f"Invoice {i['id']}", f"{money(i['total'])}, {state}")

    rows, first = [], None
    if record and record["customer"] == who:
        first = (kind, record["id"])
        rows.append(order(record) if kind == "order" else invoice(record))
    elif record:  # Often the number was heard or read out wrong.
        rows.append((f"{kind.title()} {number}", f"is not theirs. It is for {record['customer']}."))
    owed = sorted((i for i in invoices if i["customer"] == who and not i.get("paid")), key=lambda i: i.get("due") or "9")
    if "invoice" in may:
        late = sum(i["total"] for i in owed if i.get("due") and i["due"] < today)
        rows.append(("Owes", f"{money(sum(i['total'] for i in owed))}, {money(late)} of it overdue" if owed else "nothing"))
    waiting = sorted((o for o in orders if o["customer"] == who and o["status"] == "open"), key=lambda o: o.get("due") or "9")
    rows += [order(o) for o in waiting if first != ("order", o["id"])][:4]
    if "order" in may and not waiting:
        rows.append(("Open orders", "none"))
    rows += [invoice(i) for i in owed if first != ("invoice", i["id"])][:3]
    if customer.get("contact"):
        rows.append(("Contact", customer["contact"]))
    return {"who": who, "rows": [list(r) for r in rows]}
