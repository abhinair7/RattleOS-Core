"""A customer isn't happy, and somebody says so in a sentence. Mello finds the order, sees in the records what went wrong, and has the way out and the
answer ready. Nobody builds an agent for that, and no model is asked.

One yes writes down what has to be written down and opens the email in the person's own mail program. They press Send there. Money never moves.
"""

from datetime import date, timedelta
import re

from apps import business
from . import known, letters, office
from .colleagues import count
from .ontology import near

TELLS = r"\b(?:complain\w*|says?|said|tells?|told|claims?|writes?|wrote|called|calls|asks?|asked|wants?|wanted|demands?|needs?|is (?:\w+ )?(?:angry|upset|unhappy|mad|furious|happy|waiting|asking|complaining)|isn't happy|are (?:angry|upset|unhappy)|got|received|has(?:n't| not)?|have(?:n't| not)?|never|didn't)\b"
SOME = re.compile(r"\b(?:a|an|the|one|our|my) (?:\w+ )?(?:customer|client|buyer)s?\b|\bcustomer\b.*\b(?:complain\w*|angry|upset|unhappy)\b")
WAYS = (  # The first that fits is what it's about.
    ("twice", r"\b(?:charged|billed|invoiced|paid) (?:\w+ )?(?:twice|double|two times)\b|\b(?:double|duplicate) (?:charge|invoice|bill|payment)\b|\btwo invoices for\b|\binvoice\w* twice\b"),
    ("missing", r"\b(?:is|are|was|were|has|had|have)? ?(?:\w+ )?missing\b|\b(?:incomplete|too few|only (?:got|received|had))\b|\bnot (?:all|everything)\b"),
    ("broken", r"\b(?:damaged|broken|defective|faulty|scratched|cracked|dented|leak\w*|failed|dead|stopped working|(?:doesn't|does not|don't|didn't|isn't|not|won't) (?:work|working|fit|charge|start|turn on|respond|power)|wrong (?:part|item|product|size|one))\b"),
    ("back", r"\b(?:return|send (?:it|them|the \w+(?: \w+)?) back|give (?:it|them) back)\b"),
    ("refund", r"\b(?:refund|money back|credit note)\b"),
    ("where", r"\bwhere\b.*\b(?:order|delivery|parcel|shipment|package|goods|it|they)\b|\b(?:never|not|hasn't|haven't|didn't) (?:\w+ )?(?:got|get|gotten|received?|arrived?|come|came|delivered)\b|\bstill waiting\b|\bwaiting for\b.*\b(?:order|delivery)\b|\b(?:order|delivery)\b.*\b(?:is|are) late\b"),
)
ASKED = re.compile(r"Which part of order (\d+) is it\?")
WHO = re.compile(r"Which customer is it\?")
RECENT = 120  # Days that somebody who complains usually goes back.


def said(say, more="", rows=(), how="From your orders, invoices and stock. No model was asked.", **rest):
    return {"say": say, "more": more, "rows": list(rows), "how": how, "room": None, "drawer": None, "id": "complaint", **rest}


def pieces(n, name):
    return f"{n} {name}" + ("" if n == 1 else "es" if name.endswith(("s", "x", "ch")) else "s")


def about(s):
    return next((k for k, words in WAYS if re.search(words, s)), None)


def answer(desk, text, before=None):
    """What to do about it, or None if nobody complains."""
    s, before = " ".join(str(text).casefold().replace("’", "'").split()), str(before or "")
    if not s or len(s) > 700 or not desk.ready():
        return None
    if (m := ASKED.search(before)) and len(s.split()) < 8:  # The answer to "Which part is it?"
        order = next((o for o in business.run(desk.file, "orders", {}) if o["id"] == int(m[1])), None)
        line = order and next((x for x in order["lines"] if any(w in s for w in words(x["product"]))), None)
        if line:
            return solve(desk, "broken" if "broken" in before else "missing", order["customer"], order, line, s)
    kind, names = about(s), [f for f in desk.called(text) if f["kind"] == "customer"]
    if not kind or not (names or SOME.search(s)) or not re.search(TELLS, s) or re.match(r"(?:what|how|why|which|who|when|if|should|can|could|is|are|do|does|did)\b", s):
        return None
    read = office.reader(desk)
    orders = [o for o in read("orders") if o["status"] != "cancelled"]
    line_ = lambda o: next((x for x in o["lines"] if any(w in s for w in words(x["product"]))), None)  # noqa: E731
    named = next((o for o in orders if o["id"] in [int(a or b) for a, b in letters.NUMBER.findall(s)]), None)
    if names:
        who = names[0]["names"][0]
        if named and named["customer"] != who:
            theirs = [str(o["id"]) for o in orders if o["customer"] == who][:3]
            return said(f"Order {named['id']} isn’t theirs. It belongs to {named['customer']}.", f"{who} has {'order ' if len(theirs) == 1 else 'orders '}{known.listed(theirs)}. Which one do they mean?" if theirs else f"{who} has no order here.")
    else:  # Nobody was named. What was sold last is the best guess, and it's said as one.
        with_ = [o for o in orders if line_(o) and o["status"] == "shipped"]
        if not named and not with_:
            return said("Which customer is it?", "With the name I find the order and what went wrong.")
        named = named or max(with_, key=lambda o: o["day"])
        who = named["customer"]
        guess = None if len(with_) < 2 and with_ else f"I take it that it’s {who}, who got one last."
        return solve(desk, kind, who, named, line_(named), s, guess)
    mine = sorted((o for o in orders if o["customer"] == who), key=lambda o: o["day"], reverse=True)
    if kind == "where":
        return where(desk, who, named or next((o for o in mine if o["status"] == "open"), None), mine)
    if kind == "twice":
        return twice(desk, who)
    sent = [o for o in mine if o["status"] == "shipped"]
    order = named or next((o for o in sent if line_(o)), None)
    if not order and (still := next((o for o in mine if o["status"] == "open" and line_(o)), None)):  # They name something that never left.
        return said(f"They can’t have it yet: order {still['id']} with {pieces(line_(still)['quantity'], line_(still)['product'])} is still open.", "Do they mean another one, or is it from an earlier delivery?", [(f"Order {o['id']}", known.listed([x["product"] for x in o["lines"]]), money(o["total"])) for o in sent[:4]] if (money := office.money(desk)) else [])
    order = order or next(iter(sent), None)
    if not order:
        return said(f"{who} hasn’t been sent anything yet.", f"Their {count(len(mine), 'order')} {'is' if len(mine) == 1 else 'are'} still open." if mine else "They have no order here either. Is it another customer?")
    return solve(desk, kind, who, order, line_(order), s, None if named else f"I take it that it’s order {order['id']}, the last one they got.")


def words(name):
    """How people call a product: by its name, or by the last word of it."""
    n = name.casefold()
    return (n, n + "s") if len(n.split()) == 1 else (n, n + "s", n.split()[-1] if len(n.split()[-1]) > 4 else n)


def person(desk, who):
    row = next((r for r in office.reader(desk)("customers") if r["name"] == who), {})
    return row.get("contact") or "", row.get("email") or "", row.get("phone") or ""


def letter(desk, who, subject, words_):
    """The answer to them, as the email that opens after a yes."""
    contact, mail, _ = person(desk, who)
    text = f"Hello{' ' + contact.split()[0] if contact else ''},\n\n{words_}\n\nBest regards,\n{desk.ready()['name']}"
    return {"letter": "\n".join([*([f"To: {mail}"] if mail else []), f"Subject: {subject}", "", text]), "post": {"to": mail, "subject": subject, "text": text, "who": contact.split()[0] if contact else who}}


def prepared(desk, changes, label, done):
    """Changes that one yes makes together. What the records would refuse isn't offered."""
    try:
        tried = business.propose_all(desk.file, changes)
    except business.Refused:
        return {}
    return {"change": {"id": desk.hold([(t[0], t[1], t[3]) for t in tried], 900), "label": label, "done": done}}


def solve(desk, kind, who, order, line, s, guess=None):
    read, money = office.reader(desk), office.money(desk)
    bill = next((b for b in read("invoices") if b["order"] == order["id"]), None)
    if not line and len(order["lines"]) == 1:
        line = order["lines"][0]
    since = f"order {order['id']}" + (f" of {near(order['day']).removeprefix('on ')}" if order["day"] else "")
    if kind in ("refund", "back") and order["status"] == "open":
        return said(f"Order {order['id']} hasn’t left yet, so it can simply be cancelled.", " ".join(filter(None, [guess])), **letter(desk, who, f"Your order {order['id']}", f"we have your wish. Order {order['id']} hasn’t left us yet, so we’ve cancelled it, and there is nothing to send back."),
                    **prepared(desk, [("cancel_order", {"order": order["id"]})], f"Cancel order {order['id']} and open the answer", f"Order {order['id']} is cancelled."))
    if kind == "refund":
        if not bill or not bill["paid"]:
            return said(f"There is nothing to pay back: {'invoice ' + str(bill['id']) + ' over ' + money(bill['total']) + ' isn’t paid yet' if bill else 'nothing was invoiced for it yet'}.", " ".join(filter(None, [guess, "Ask them first what is wrong. A new part is often what they really need."])),
                        **letter(desk, who, f"Your order {order['id']}", f"thank you for telling us, and we’re sorry that you aren’t happy with order {order['id']}. What is wrong with it? {'You haven’t paid invoice ' + str(bill['id']) + ' yet, so please leave it until this is settled.' if bill else ''}".strip()), label="Open the answer")
        return said(f"They paid {money(bill['total'])} for {since}, {near(bill['paid'])}.", " ".join(filter(None, [guess, "Ask what is wrong before any money goes back. The payment itself somebody makes in your bank, since I never move money."])),
                    **letter(desk, who, f"Your order {order['id']}", f"thank you for telling us, and we’re sorry that you aren’t happy with order {order['id']}. Could you tell us what is wrong? We can send you a new part at once, or pay back what you paid for it."), label="Open the answer")
    if not line:
        ask = f"Which part of order {order['id']} is it?"
        return said(ask, f"{who} got {known.listed([pieces(x['quantity'], x['product']) for x in order['lines']])}. " + ("It sounds broken." if kind == "broken" else "It sounds as if something is missing."), asks=[f"The {x['product']}" for x in order["lines"][:4]])
    name, stock = line["product"], next((p["stock"] for p in read("products") if p["name"] == line["product"] and p["counted"]), None)
    m = re.search(rf"\b(\d{{1,4}}|{'|'.join(letters.FEW)}|both|all)\b(?! (?:days?|weeks?|months?|customers?|clients?))", re.sub(r"\border (?:no\.? ?|number |#)?\d+", " ", s))
    many = min(line["quantity"], {"both": 2, "all": line["quantity"]}.get(m[1]) or letters.FEW.get(m[1]) or int(m[1])) if m else 1
    many = max(many, 1)
    them = f"{many} new {name}s" if many > 1 else f"a new {name}" if kind != "missing" else f"the missing {name}"
    past = [f for f in read("faults") if f["product"] == name and f["day"] >= (date.today() - timedelta(90)).isoformat()]
    enough = stock is not None and stock >= many
    coming = min((j["due"] for j in read("work_orders") if j["product"] == name and j["status"] not in ("done", "cancelled") and j["due"] >= date.today().isoformat()), default=None)
    promise = "It goes out today." if enough and many == 1 else "They go out today." if enough else f"The next ones are ready {near(coming)}, and yours is the first of them." if coming else "We’re making it now and will write to you with the day."
    if kind == "back":
        words_ = f"of course you can send back the {name} from order {order['id']}. Please put a copy of this email into the parcel. {'As soon as it is here, we’ll take it off invoice ' + str(bill['id']) + '.' if bill and not bill['paid'] else 'As soon as it is here, we’ll pay back what you paid for it.'} May we ask what was wrong with it?"
        return said(f"Let them send it back: {since}, {money(line['price'])} each.", " ".join(filter(None, [guess, f"{'It isn’t paid yet, so nothing has to go back' if bill and not bill['paid'] else 'They paid it already'}." if bill else ""])), **letter(desk, who, f"Sending back your {name}", words_), label="Open the answer")
    sorry = f"we’re sorry that {'something was missing in' if kind == 'missing' else 'there is a problem with the ' + name + ' from'} order {order['id']}. We’re sending you {them} at no cost. {promise}" + (f" Could you send us a photo and keep the old {'ones' if many > 1 else 'one'}? We want to find out what went wrong." if kind == "broken" else "")
    say = f"I’d send {who} {them} today. {f'{stock:,} are in stock' if stock > 1 else 'One is in stock'}." if enough else f"I’d send {who} {them}, but there {'is none' if not stock else 'are only ' + str(stock)} in stock." + (f" The next are due {near(coming)}." if coming else "")
    seen = sum(f["pieces"] for f in past)
    more = " ".join(filter(None, [guess or f"It was in {since}.", f"{seen} more of them turned out wrong in the last 90 days, mostly “{max({f['kind'] for f in past}, key=lambda k: sum(f['pieces'] for f in past if f['kind'] == k)).lower()}”. That is worth a look." if seen > 1 and kind == "broken" else ""]))
    did = [("note_fault", {"product": name, "kind": "Returned by a customer", "pieces": many})] if kind == "broken" else []
    did += [("set_stock", {"product": name, "stock": stock - many})] if enough else []
    label = known.listed([*["note the fault"] * (kind == "broken"), *[f"take {many} out of stock"] * enough, "open the answer"])
    out = prepared(desk, did, label[0].upper() + label[1:], " ".join([*["The fault is noted."] * (kind == "broken"), *[f"{many} {'is' if many == 1 else 'are'} out of stock for them."] * enough])) if did else {}
    return said(say, more, how="From your orders, your stock and the faults that were written down. No model was asked.", **letter(desk, who, f"Your order {order['id']}", sorry), **(out or {"label": "Open the answer"}))


def where(desk, who, order, mine):
    """The order hasn't come. Whether it left, whether it can leave, and what it waits for."""
    read, money = office.reader(desk), office.money(desk)
    if not order:
        last = next((o for o in mine if o["status"] == "shipped"), None)
        if not last:
            return said(f"{who} has no order here.", "Do they have a number? It may stand under another name.", **letter(desk, who, "Your order", "thank you for asking. We can’t find an open order under your name. Could you send us its number, or the day on which you ordered?"), label="Open the answer")
        return said(f"All their orders have left. The last was order {last['id']}.", "The records don’t say who carried it. Ask the carrier with the number on the delivery note.", **letter(desk, who, f"Your order {last['id']}", f"your order {last['id']} has left us. We’re asking the carrier where it is, and will write to you today."), label="Open the answer")
    if order["status"] == "shipped":
        return said(f"Order {order['id']} has left already.", "The records don’t say who carried it. Ask the carrier with the number on the delivery note.", **letter(desk, who, f"Your order {order['id']}", f"your order {order['id']} has left us. We’re asking the carrier where it is, and will write to you today."), label="Open the answer")
    stock = {p["name"]: p["stock"] for p in read("products")}
    short = [x for x in order["lines"] if stock.get(x["product"], 0) < x["quantity"]]
    held = f", and it’s worth {money(order['total'])}"
    if not short:
        return said(f"It hasn’t left, but it can: all of order {order['id']} is in stock.", f"They ordered it {near(order['day'])}{held}.", **letter(desk, who, f"Your order {order['id']}", f"thank you for asking. All of your order {order['id']} is here, and it leaves us today."),
                    **prepared(desk, [("ship_order", {"order": order["id"]})], f"Mark order {order['id']} as shipped and open the answer", f"Order {order['id']} is marked as shipped."))
    first = short[0]
    coming = min((j["due"] for j in read("work_orders") if j["product"] == first["product"] and j["status"] not in ("done", "cancelled")), default=None)
    late = coming and coming < date.today().isoformat()
    ready = [x for x in order["lines"] if x not in short]
    when = f"The rest is due {near(coming)}." if coming and not late else ""
    return said(f"It waits for {known.listed([x['product'] for x in short])}: {first['quantity']} ordered, {stock.get(first['product'], 0)} in stock." + (f" The next are due {near(coming)}." if coming and not late else " The work order for it is late itself." if late else " Nothing is being made for it."),
                (f"Offer to send the rest now: {known.listed([x['product'] for x in ready])}." if ready else f"They ordered it {near(order['day'])}{held}."), **letter(desk, who, f"Your order {order['id']}", f"thank you for asking, and we’re sorry that you have to wait. Your order {order['id']} waits for {first['product']}. " + (f"We could send you the {known.listed([x['product'] for x in ready])} today. Would that help? " if ready else "") + (when or "We’ll write to you with the day as soon as we know it.")), label="Open the answer")


def twice(desk, who):
    """Whether something was really charged twice: two invoices with the same lines, close together."""
    read, money = office.reader(desk), office.money(desk)
    lines = {o["id"]: sorted((x["product"], x["quantity"]) for x in o["lines"]) for o in read("orders")}
    bills = sorted((b for b in read("invoices") if b["customer"] == who), key=lambda b: b["day"], reverse=True)
    same = next(((a, b) for i, a in enumerate(bills) for b in bills[i + 1:] if a["total"] == b["total"] and lines.get(a["order"]) == lines.get(b["order"]) and abs((date.fromisoformat(a["day"]) - date.fromisoformat(b["day"])).days) <= 45), None)
    rows = [(f"Invoice {b['id']}", f"order {b['order']}, {near(b['day']).removeprefix('on ')}", "paid" if b["paid"] else "open", money(b["total"])) for b in bills[:6]]
    if same:
        a, b = same
        return said(f"They may be right: invoices {b['id']} and {a['id']} are for the same goods, {money(a['total'])} each.", f"They belong to orders {b['order']} and {a['order']}. If only one was delivered, the other is a mistake.", rows, **letter(desk, who, f"Invoices {b['id']} and {a['id']}", f"thank you for telling us. We’re checking invoices {b['id']} and {a['id']}, which look the same. Please don’t pay the second one until you hear from us today."), label="Open the answer")
    if not bills:
        return said(f"{who} has no invoice here.", "Is it another customer?")
    recent = [b for b in bills if (date.today() - date.fromisoformat(b["day"])).days <= RECENT][:4] or bills[:2]
    list_ = "\n".join(f"Invoice {b['id']} of {letters.day(b['day'])}: {money(b['total'])}, for order {b['order']}" for b in recent)
    return said("No, each invoice is for another order.", f"I compared all {len(bills)} of them." if len(bills) > 1 else "There is only one.", rows, **letter(desk, who, "Your invoices", f"thank you for asking. We’ve checked it, and each invoice is for another order:\n\n{list_}\n\nIf you see two payments on your side, please send us both dates, and we’ll look for the second one."), label="Open the answer")
