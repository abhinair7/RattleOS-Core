"""Mello argues, as a senior colleague would. Before a change that the records speak against, and when somebody asks whether to do it, it says
what speaks against it and what it would do instead. Whoever pushes back gets the customer's own payment history. The person still decides.

Every reason is a sum or a count from the records. No model is asked, so no reason can be made up."""

from datetime import date
import re

from .ontology import near

# "Can we ship it?" asks what is in stock, and ground.py answers that. These ask what somebody would do.
ASKING = re.compile(r"(?:should|shall) (?:i|we)\b|is it (?:ok|okay|safe|fine|wise) to\b|(?:i'?m|i am|we'?re|we are) (?:going to|about to|thinking (?:of|about))\b|"
                    r"(?:i|we) (?:want|plan|intend|would like) to\b|(?:i'?ll|we'?ll)\b|let'?s\b|what if (?:i|we)\b")
PUSH = re.compile(r"\bthey (?:always|usually|do|will|are going to) pay\b|\bthey'?ll pay\b|\bthey'?re good (?:for it)?$|\b(?:i|we) trust them\b|\bthey(?:'re| are) (?:a |an )?(?:big|important|good|old|loyal|long[- ]standing) (?:customer|client)\b")


# "Help me with late payments." A senior colleague says what they already see, and then asks for what no record can tell.
TROUBLE = re.compile(r"(?:please )?(?:(?:can|could|will) you )?(?:please )?(?:help (?:me|us)(?: (?:out|to))?(?: (?:with|on|fix|sort out|solve)\b)|how (?:do|can|should) (?:i|we) (?:fix|solve|deal with|handle|sort out|tackle)\b|"
                     r"(?:i|we) (?:have|'ve got|'ve|am having|are having|'re having|keep having) (?:a |an |some )?(?:\w+ )?(?:problem|issue|trouble)s?(?: with)?\b|(?:i am|i'm|we are|we're) (?:struggling|stuck) (?:with|on)\b|"
                     r".{0,80}\b(?:can|could) you help(?: (?:me|us))?(?: (?:with (?:it|this|that)|out))?$)")
TOPICS = (  # The words for it, what to look at, and the two things that the records can't say.
    (r"\b(?:pay(?:ing|ments?)|collections?|collecting|cash|receivables?|overdue|debtors?)\b", "money", "Is any of it disputed, and what do they say?", "Who last asked them, and when?"),
    (r"\b(?:suppliers?|vendors?|purchas\w+|procurement|incoming|deliver\w+)\b", "supply", "Is it one supplier or several?", "Is there a second source that you trust?"),
    (r"\b(?:deliver\w+|shipping|shipments?|dispatch|late orders?|orders?)\b", "orders", "Which customer has complained, and what date did you give them?", "What changed when it started?"),
    (r"\b(?:stock|inventory|shortages?|running out|materials?|parts)\b", "stock", "What ran out, and what did that stop?", "How long does the supplier really take?"),
    (r"\b(?:machines?|breakdowns?|downtime|stoppages?|quality|rejects?|scrap|defects?)\b", "machines", "What changed before it started?", "Is it one shift or all of them?"),
)


def seen(topic, read, money):
    """(what the records show about it, what Mello would do first), or None if there is nothing there to go by."""
    from .known import listed  # known.py asks exact.py, which asks this file.
    if topic == "money":
        late = {}
        for i in read("invoices"):
            if i["status"] in ("late", "overdue"):
                late[i["customer"]] = late.get(i["customer"], 0) + i["total"]
        if late:
            who = max(late, key=late.get)
            return f"{money(sum(late.values()))} is overdue, {money(late[who])} of it from {who}.", f"I would start with {who}. Say “remind {who}” and I’ll write the letter."
    elif topic in ("supply", "stock"):
        behind = [p for p in read("purchases") if p["status"] == "open" and p.get("late")]
        low = [p["name"] for p in read("products") if p.get("low") or p.get("counted") and p["stock"] <= p["reorder"]]
        if topic == "supply" and behind:
            return f"{len(behind)} {'purchase order is' if len(behind) == 1 else 'purchase orders are'} late, from {listed(sorted({p['supplier'] for p in behind}))}.", "I would ask them for a date today."
        if topic == "stock" and low:
            return f"{len(low)} {'product is' if len(low) == 1 else 'products are'} at or below the reorder level: {listed(low[:3])}.", "I would order or make those before they run out."
    elif topic == "orders":
        open_ = [o for o in read("orders") if o["status"] == "open"]
        if open_:
            oldest = min(open_, key=lambda o: o["day"])
            return f"{len(open_)} orders are open, and the oldest, order {oldest['id']} for {oldest['customer']}, is from {since(oldest['day'])}.", "I would clear the oldest first."
    elif topic == "machines":
        down = [m["name"] for m in read("machines") if m.get("stopped")]
        if down:
            return f"{listed(down)} {'is' if len(down) == 1 else 'are'} stopped now.", "I would look there first."
    return None


def intake(said, read, money):
    """(what to say, rows, what to tell me) for somebody who asks for help with something, or None."""
    if not TROUBLE.match(said):
        return None
    for words, topic, first, second in sorted(TOPICS, key=lambda t: t[1] != "orders") if "customer" in said else TOPICS:  # Deliveries to them, or to us.
        if re.search(words, said) and (found := seen(topic, read, money)):
            return found[0], [], f"{found[1]} To go further I need two things that the records can’t tell me. {first} {second} Say it here, or drop the file."
    return ("I can help. First tell me three things."), [], "What happens, and since when? Who does it hurt? What have you tried? If there is a file or an export of it, drop it here."


def since(day):
    return near(day).removeprefix("on ")


def owes(read, customer):
    return [i for i in read("invoices") if i["customer"] == customer and i["status"] in ("late", "overdue")]


def against(name, given, read, money):
    """(why, what to do instead, the customer, what is overdue) for a change that the records speak against, or None."""
    if name in ("ship_order", "cancel_order", "create_invoice"):
        orders = read("orders")
        order = next((o for o in orders if o["id"] == given.get("order")), None)
        if not order:
            return None
        who = order["customer"]
    if name == "ship_order":
        if late := owes(read, who):
            return (f"{who} owe {money(sum(i['total'] for i in late))} that has been overdue since {since(min(i['due'] for i in late))}. Once this leaves, you have less to ask with.",
                    f"Get that money first. Say “remind {who}” and I’ll write the letter.", who, late)
        stock = {p["name"]: p["stock"] for p in read("products") if p["counted"]}
        for line in order["lines"]:
            p = line["product"]
            for other in sorted((o for o in orders if o["status"] == "open" and o["day"] < order["day"]), key=lambda o: o["day"]):
                need = sum(x["quantity"] for x in other["lines"] if x["product"] == p)
                if p in stock and need and stock[p] - line["quantity"] < need <= stock[p]:
                    return (f"This takes the {p} that order {other['id']} needs, and {other['customer']} ordered first.", f"Ship order {other['id']} first, or make more before this one goes.", who, [])
    if name == "cancel_order":
        sums = {}
        for o in orders:
            if o["status"] != "cancelled":
                sums[o["customer"]] = sums.get(o["customer"], 0) + o["total"]
        if who == max(sums, key=sums.get, default=None):
            return (f"{who} are your largest customer, with {money(sums[who])} in orders.", "Call them before you cancel anything of theirs.", who, [])
    if name == "create_invoice" and order["status"] == "open":
        return (f"Order {order['id']} hasn’t shipped. A bill for goods that haven’t left gets disputed.", "Ship it first, then bill it.", who, [])
    if name == "create_order" and (late := owes(read, given.get("customer"))):
        return (f"{given['customer']} owe {money(sum(i['total'] for i in late))} that is overdue.", "Ask for a deposit, or let this one wait until they have paid.", given["customer"], late)
    if name == "mark_paid":
        bills = read("invoices")
        bill = next((i for i in bills if i["id"] == given.get("invoice")), None)
        older = bill and [i for i in owes(read, bill["customer"]) if i["id"] != bill["id"] and i["due"] < bill["due"]]
        if older:
            return (f"Their invoice {older[0]['id']} for {money(older[0]['total'])} is older and still open.", "Check which of the two the money was for.", bill["customer"], older)
    return None


def history(read, who):
    """(how many of their paid invoices there are, by how many days each late one was late)."""
    paid = [i for i in read("invoices") if i["customer"] == who and i["paid"]]
    return len(paid), [(date.fromisoformat(i["paid"][:10]) - date.fromisoformat(i["due"][:10])).days for i in paid if i["paid"][:10] > i["due"][:10]]


def view(desk, text, said, read, money):
    """(what to say, rows, how) to "should I ...", "I’m going to ..." and "but they always pay", or None."""
    if len(said) > 160:
        return None
    if found := intake(said, read, money):
        return found
    if PUSH.search(said) and (who := getattr(desk, "argued", None)):
        n, late = history(read, who)
        if not n:
            return "I can’t tell. None of their invoices is paid yet in these records.", [], "Until one is, I’d have the money before anything leaves."
        if late:
            return f"Not always. {len(late)} of the {n} invoices they paid came late, by {round(sum(late) / len(late))} days on average.", [], "I’d still get the money first. If you know something the records don’t, it’s your call."
        open_ = owes(read, who)
        return (f"That has been true: the {n} invoices they paid all came on time." if n > 1 else "The one invoice they paid came on time."), [], \
            (f"{money(sum(i['total'] for i in open_))} is overdue all the same. Ask them for a date. If they give one, go ahead." if open_ else "Nothing of theirs is overdue, so go ahead.")
    if not ASKING.match(said):
        return None
    if m := re.search(r"\b(ship|send out|cancel|invoice|bill)\b(?: out)?(?: the)? order (\d+)", said):
        order = next((o for o in read("orders") if o["id"] == int(m[2])), None)
        if not order:
            return None
        if order["status"] != "open" and m[1] in ("ship", "send out", "cancel"):
            return f"Order {order['id']} is already {order['status']}.", [], ""
        name = {"ship": "ship_order", "send out": "ship_order", "cancel": "cancel_order"}.get(m[1], "create_invoice")
        if found := against(name, {"order": order["id"]}, read, money):
            why, instead, desk.argued, late = found
            return f"Not yet. {why}", [(f"Invoice {i['id']}", money(i["total"])) for i in late], instead
        if name == "ship_order":
            stock = {p["name"]: p["stock"] for p in read("products") if p["counted"]}
            if short := [x["product"] for x in order["lines"] if x["product"] in stock and stock[x["product"]] < x["quantity"]]:
                return f"You can’t yet. There isn’t enough {short[0]} in stock.", [], "Say “what should I do today” and I’ll put making it in order."
        return "Yes, go ahead.", [], (f"{order['customer']} owe nothing overdue, and nothing else in the records speaks against it." if name == "ship_order" else "Nothing in the records speaks against it.")
    if re.search(r"\bdiscount\b|\bcheaper\b|(?:%|percent) off\b|\b(?:another|a new|more) orders? (?:from|with)\b|\b(?:credit|payment terms)\b|\baccept\b.*\border\b", said):
        who = [c["name"] for c in read("customers") if c["name"].lower() in said or c["name"].split()[0].lower() in said.split()]
        if len(who) != 1:
            return None
        desk.argued = who = who[0]
        price = re.search(r"\bdiscount\b|\bcheaper\b|(?:%|percent) off\b", said)
        if late := owes(read, who):
            rows = [(f"Invoice {i['id']}", money(i["total"])) for i in late]
            total = money(sum(i["total"] for i in late))
            if price:
                return f"I wouldn’t. {who} owe {total} that is overdue, and a discount now rewards paying late.", rows, "Get that paid, and offer it on the order after."
            return f"Not on the same terms. {who} owe {total} that is overdue.", rows, "Take it with a deposit, or when the old money is in."
        n, late = history(read, who)
        past = f"{len(late)} of their {n} paid invoices came late." if late else "Their paid invoices all came on time." if n else "None of their invoices is paid yet."
        return ("Your call. Nothing of theirs is overdue." if price else "Yes. Nothing of theirs is overdue."), [], f"{past} " + ("If you give it, tie it to paying on time." if price else "")
    return None
