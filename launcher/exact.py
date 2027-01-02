"""The questions that a company asks all day and that have one right answer: who is late with paying, can this order go out, what does this
come to, how many can we make. They are worked out from the records at once. No model is asked, so nothing can be made up."""

from datetime import date
import re

from . import counsel, ground
from .everyday import MONTHS, SMALL

NUMBER = {**{k: v for k, v in SMALL.items() if k not in ("a", "an")}, "five": 5, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "twenty": 20, "a dozen": 12, "half a dozen": 6}
COUNT = rf"(\d[\d,]*|{'|'.join(sorted(NUMBER, key=len, reverse=True))})"


def named(text, names):
    """Which of these names stand in the text, as [(name, how many, where)]. "Three star trackers" is 3 of Star tracker."""
    out, left = [], text.lower()
    for name in sorted(names, key=len, reverse=True):
        if any(part not in left for part in name.lower().split(" ")):
            continue  # Looking first is far quicker than building a pattern for each of thousands of names.
        each = re.escape(name.lower()).replace("\\ ", "[ -]")
        for m in re.finditer(rf"(?:\b{COUNT} (?:more |extra |new |of (?:the |our )?|pieces of )?)?(?<!\w){each}(?:e?s)?\b", left):
            n = m[1] and (NUMBER.get(m[1]) or int(m[1].replace(",", "")))
            out.append((name, n, m.start()))
            left = left[:m.start()] + "\0" * (m.end() - m.start()) + left[m.end():]
    return sorted(out, key=lambda x: x[2])


def of(n, name):
    return f"{n:,g} {name}{'' if n == 1 or name.endswith('s') else 's'}"


def quote(text, said, read, money):
    """What so many of these come to."""
    if not re.search(r"\b(?:quot\w+|offer|price (?:for|of)|how much (?:is|are|for|would|do|does|will)|what (?:do|does|would|will) .*\bcost)\b", said) or re.search(r"\b(?:owe|stock|downtime|left|make|build|earns?|salary|wages?|paid)\b", said) or not re.search(rf"\b{COUNT}\b", said):
        return None
    prices = {p["name"]: p["price"] for p in read("products")}
    wanted = [(n, k) for n, k, _ in named(text, prices) if k]
    if not wanted:
        return None
    whole, off = sum(prices[n] * k for n, k in wanted), re.search(r"(\d+(?:\.\d+)?) ?(?:%|percent)", said)
    rows = [(of(k, n), f"{money(prices[n])} each, {money(prices[n] * k)}") for n, k in wanted]
    if off and 0 < float(off[1]) < 100:
        less = round(whole * float(off[1]) / 100)
        return f"{money(whole - less)}, with {off[1]}% off {money(whole)}.", [*rows, (f"{off[1]}% off", f"−{money(less)}")], "From your price list, before tax and shipping. Whether you give that discount is for you to say."
    return f"{money(whole)}.", rows, "From your price list, before tax and shipping."


def deliver(text, said, read, money):
    """Whether so many can go to somebody, after what the open orders already ask for."""
    if not re.search(r"\b(?:deliver|ship|supply|promise|sell|have|got|enough|send|wants?|needs?|asks? for)\b", said) or re.search(r"\b(?:enough .* (?:for|to)|make|build|quote|price|cost|buy)\b", said):
        return None
    goods = {p["name"]: p for p in read("products") if p["counted"]}
    wanted = [(n, k) for n, k, _ in named(text, goods) if k]
    if len(wanted) != 1 or not (said.startswith(("can ", "could ", "do we", "are ", "is ")) or re.search(r"\b(?:can|could|do) we\b", said)):
        return None
    name, k = wanted[0]
    whom = next((c["name"] for c in read("customers") if c["name"].lower() in said or c["name"].split()[0].lower() in said.split()), None)
    open_ = [(o, sum(line["quantity"] for line in o["lines"] if line["product"] == name)) for o in read("orders") if o["status"] == "open"]
    same = next((o for o, n in open_ if whom and o["customer"] == whom and n == k), None)  # They ask about an order that is already there.
    others = [(o["id"], o["customer"], n) for o, n in open_ if n and o is not same]
    there, taken = goods[name]["stock"], sum(n for *_, n in others)
    rows = [("In stock", f"{there:,g}"), *((f"Order {i} for {c}", f"{n:,g}") for i, c, n in others[:6])]
    if there - taken >= k:
        return f"Yes. {there:,g} are in stock" + (f", and {there - taken:,g} are free after the open orders." if taken else "."), rows, ""
    short, made = k + taken - there, sorted(({**w, "left": w["quantity"] - w["good"]} for w in read("work_orders") if w["product"] == name and not w["finished"] and w["quantity"] > w["good"]), key=lambda w: w["due"] or "9")
    rows += [(f"Being made, work order {w['id']}", f"{w['left']:,g}, due {ground.on(w['due'])}") for w in made[:4]]
    say = f"Not today. {of(there, name)} {'is' if there == 1 else 'are'} in stock" + (f", and the other open orders want {taken:,g} of them." if taken else ".")
    got = 0
    for w in made:
        got += w["left"]
        if got >= short:
            return say, rows, f"{short:,g} {'is' if short == 1 else 'are'} missing. With work order {w['id']} there are enough, and it is due {ground.on(w['due'])}" + (", which has passed." if (w["due"] or "9") < date.today().isoformat() else ".")
    return say, rows, f"{short - got:,g} {'is' if short - got == 1 else 'are'} missing" + (" even after what is being made." if made else ", and none are being made.")


def when_(read, material):
    """By when it was promised, for whoever may see the purchases."""
    from .people import Held
    try:
        due = sorted(line["due"] for p in read("purchases") for line in p["lines"] if line["material"] == material and line["due"])
    except Held:
        return ""
    return f", promised for {ground.on(due[-1])}" if due else ""


def makes(text, said, read, money):
    """How many can be made with what is on the shelf, or whether it is enough for so many."""
    many = re.search(r"\bhow many\b.*\b(?:build|make|made|built|produce|assemble)\b", said) and not re.search(r"\bleft\b|\bto make\b|\b(?:did|have) we\b", said)
    enough = re.search(r"\benough\b.*\b(?:for|to (?:build|make|produce|assemble))\b", said)
    if not many and not enough:
        return None
    stuff = {m["name"]: m for m in read("materials")}
    parts = {p["name"]: [(m["name"], u["quantity"]) for m in stuff.values() for u in m["goes_into"] if u["product"] == p["name"]] for p in read("products")}
    wanted = [(n, k) for n, k, _ in named(text, parts) if parts[n]]
    if len(wanted) != 1 or any(not stuff[m]["counted"] for m, _ in parts[wanted[0][0]]):
        return None
    name, k = wanted[0]
    if many:
        most, first = min((int(stuff[m]["stock"] // q), m) for m, q in parts[name])
        return f"{of(most, name)}, and then the {first[:1].lower() + first[1:]} runs out.", [(m, f"{stuff[m]['stock']:,g} {stuff[m]['unit']}, enough for {int(stuff[m]['stock'] // q):,}") for m, q in parts[name]], ""
    if not k:
        return None
    only = [m for m, *_ in named(text.lower().split(" for ")[0], stuff) if any(m == x for x, _ in parts[name])] or [m for m, _ in parts[name] if ground.words(m) & ground.words(said.split("enough")[1].split(" for ")[0])]
    rows = [(m, f"{q * k:,g} {stuff[m]['unit']} needed, {stuff[m]['stock']:,g} there", q * k - stuff[m]["stock"]) for m, q in parts[name] if not only or m in only]
    short = [(m, x) for m, _, x in rows if x > 0]
    if short and all(stuff[m].get("on_order", 0) >= x for m, x in short):  # What is on its way counts too, and it says so.
        way = [(m, f"{stuff[m]['on_order']:,g} {stuff[m]['unit']} on the way{when_(read, m)}") for m, _ in short]
        return "Not with what is there" + (f": {short[0][1]:,g} {stuff[short[0][0]]['unit'].removesuffix('s') + ' is' if short[0][1] == 1 else stuff[short[0][0]]['unit'] + ' are'} short, and {way[0][1]}. Then it is enough." if len(short) == 1 else f", but with what is on its way: {', '.join(m[:1].lower() + m[1:] for m, _ in short)}."), [r[:2] for r in rows] + way, ""
    return "No, " + " and ".join(f"{x:,g} {stuff[m]['unit'].removesuffix('s') if x == 1 else stuff[m]['unit']} of {m[:1].lower() + m[1:]}" for m, x in short[:3]) + " short." if short else f"Yes, for all {k:,}.", [r[:2] for r in rows], ""


def pays(text, said, read, money):
    """What is still open once somebody pays."""
    if not re.search(r"\bif\b.*\bpa(?:ys?|id)\b|\bonce\b.*\bpaid\b|\bafter\b.*\bpa(?:ys|id)\b", said) or not re.search(r"\b(?:open|outstanding|left|remains?|unpaid|owed?|still)\b", said):
        return None
    due = [i for i in read("invoices") if i["status"] != "paid"]
    who = [c["name"] for c in read("customers") if c["name"].lower() in said or c["name"].split()[0].lower() in said.split()]
    if len(who) != 1:
        return None
    whole, theirs = sum(i["total"] for i in due), sum(i["total"] for i in due if i["customer"] == who[0])
    part = re.search(r"\bpa(?:ys?|id)\b[^.?]*?[$€£]?(\d[\d,]*(?:\.\d+)?)", said)
    paid = min(theirs, round(float(part[1].replace(",", "")) * 100)) if part else theirs // 2 if re.search(r"\bhalf\b", said) else theirs
    if re.search(r"\b(?:they|she|he|them)\b.*\bowe|\bleft for them\b", said):
        return f"{money(theirs - paid)}." if theirs - paid else f"Nothing. {who[0]} is even then.", [(f"{who[0]} owes now", money(theirs)), ("They pay", f"−{money(paid)}")], ""
    return f"{money(whole - paid)}.", [("Outstanding now", money(whole)), (f"{who[0]} pays", f"−{money(paid)}")], "" if theirs else f"{who[0]} owes nothing at the moment."


def billed(text, said, read, money):
    """What was invoiced in one month, or in two of them side by side."""
    if not re.search(r"\b(?:invoiced?|bill(?:ed)?|revenue|sales|turnover|sold|sell)\b", said) or re.search(r"\b(?:why|who|which customer|if|should)\b", said):
        return None
    today, out = date.today(), []
    for m in re.finditer(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b(?: (\d{4}))?|\b(this|last) month\b", said):
        if m[1]:
            at = MONTHS[m[1][:3]]
            out.append((int(m[2]) if m[2] else today.year - (at > today.month), at))
        else:
            back = today.year * 12 + today.month - 1 - (m[3] == "last")
            out.append((back // 12, back % 12 + 1))
    bills = read("invoices")
    out = [(f"{date(y, m, 1):%B %Y}", sum(i["total"] for i in bills if i["day"][:7] == f"{y}-{m:02}"), sum(i["day"][:7] == f"{y}-{m:02}" for i in bills)) for y, m in dict.fromkeys(out)]
    if not out or len(out) > 6:
        return None
    rows = [(n, f"{money(v)} in {k} invoice{'' if k == 1 else 's'}") for n, v, k in out]
    if len(out) == 2 and out[0][1]:
        (a, x, _), (b, y, _) = out
        return f"{money(x)} in {a.split()[0]} and {money(y)} in {b.split()[0]}.", rows, f"That is {money(abs(y - x))} {'more' if y >= x else 'less'}, {abs(100 * (y - x) / x):.0f}%."
    return f"{money(out[0][1])} invoiced in {out[0][0]}." if len(out) == 1 else " ".join(f"{money(v)} in {n.split()[0]}." for n, v, _ in out), rows, ""


def share(text, said, read, money):
    """How much of the sales the largest customers are."""
    m = re.search(rf"\b(?:share|percent\w*|much|part|how dependent)\b.*?\b(?:(?:{COUNT} )?(?:biggest|largest|top)(?: {COUNT})?) (?:customers?|clients?|accounts?)\b", said)
    if not m or not (bills := read("invoices")):
        return None
    n, sums = next((NUMBER.get(x) or int(x) for x in m.groups() if x), 1), {}
    for i in bills:
        sums[i["customer"]] = sums.get(i["customer"], 0) + i["total"]
    top, whole = sorted(sums.items(), key=lambda x: -x[1])[:n], sum(sums.values())
    return f"{100 * sum(v for _, v in top) / whole:.1f}%, {money(sum(v for _, v in top))} of {money(whole)}.", [(c, f"{money(v)}, {100 * v / whole:.1f}%") for c, v in top], f"Counted from all invoices since {ground.on(min(i['day'] for i in bills))}."


def cash(text, said, read, money):
    """What finance asks about money: whom to chase, what is on order, and where the cash stands."""
    chase = re.search(r"\bwho(?:m)? (?:should|do|shall|must) (?:i|we) (?:chase|go after)\b|\bwho to chase\b", said)
    owe = re.search(r"\b(?:owe (?:to )?(?:our |the |all )?(?:suppliers?|vendors?)|accounts payable|payables|on order with (?:our |the )?(?:suppliers?|vendors?)|what(?:'s| is| do we have)? on order$)", said)
    stand = re.search(r"\bcash (?:position|flow|situation)\b|\bwhere do we stand (?:on|with) (?:cash|money)\b|\bhow much cash\b", said)
    if not (chase or owe or stand):
        return None
    bills = read("invoices")
    late = [i for i in bills if i["status"] in ("late", "overdue")]
    bought = [p for p in read("purchases") if p["status"] == "open"]
    ordered, overdue = sum(p["total"] for p in bought), sum(i["total"] for i in late)
    if chase:
        if not bills:  # Nothing to go by isn't the same as nobody late.
            return "No invoices are in the records yet, so I can’t say who to chase.", [], ""
        if not late:
            return "Nobody. No invoice is overdue.", [], ""
        by = {}
        for i in late:
            by[i["customer"]] = by.get(i["customer"], 0) + i["total"]
        first = max(by, key=by.get)
        who = next((c for c in read("customers") if c["name"] == first), {})
        reach = ", ".join(x for x in (who.get("contact"), who.get("phone")) if x)
        rows = [(name, money(v)) for name, v in sorted(by.items(), key=lambda x: -x[1])]
        return f"{first}. {money(by[first])} of theirs is overdue.", rows, f"Call {reach}." if reach else ""
    if owe:
        rows = [(f"Purchase order {p['id']}, {p['supplier']}", money(p["total"])) for p in sorted(bought, key=lambda p: -p["total"])]
        return f"Open purchase orders come to {money(ordered)}.", rows, "The records don’t say what has been paid to suppliers, so this is what is on order."
    open_ = sum(i["total"] for i in bills if not i["paid"] and i["status"] != "cancelled")
    return f"Customers owe {money(open_)}, {money(overdue)} of it overdue.", [("Overdue", money(overdue)), ("Not due yet", money(open_ - overdue)), ("On order from suppliers", money(ordered))], "The records have no bank balance, so this isn’t your cash in the bank."


def nobody(text, said, read, money):
    """A name that stands in no list. Whoever asks what they owe hears that, and never a guess."""
    if not re.search(r"\b(?:owes?|contract|agreement|invoiced?|orders?|ordered|customer|supplier|paid|signed|deliver\w*)\b", said):
        return None
    m = re.search(r"\b(?:does|did|has|is|with|from|for|to|about|by) ((?:[A-Z][\w&-]*[A-Za-z]\w*)(?: [A-Z][\w&-]+){0,3})", str(text).split("?")[0])
    if not m or m[1].split()[0].lower() in {*MONTHS, "i", "january", "february", "march", "april", "june", "july", "august", "september", "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}:
        return None
    first, all_ = m[1].split()[0].lower(), " ".join(r["name"] for k in ("customers", "suppliers", "products", "materials", "machines") for r in read(k)).lower()
    known_ = {w for k in ("customers", "suppliers") for r in read(k) for w in re.findall(r"\w+", (r.get("contact") or "").lower())}
    if any(w.lower() in all_ or w.lower() in known_ for w in m[1].split()) or first in ("gdpr", "us", "usa", "eu", "uk", "ai", "it", "hr"):
        return None
    return f"I know no {m[1]}. They are neither a customer nor a supplier here.", [], "If they go by another name, tell me that one."


def reminder(desk, text, said, read, money):
    """A letter about an invoice that is late, with what the books say and nothing else."""
    if not re.search(r"\b(?:write|draft|send|remind\w*|e?mail|letter)\b", said) or not re.search(r"\bremind\w*\b|\b(?:late|overdue|unpaid|open|missing) (?:invoices?|payments?|bills?)\b|\b(?:invoices?|payments?|bills?)\b.*\b(?:late|overdue|unpaid)\b", said):
        return None
    who = [c for c in read("customers") if c["name"].lower() in said or c["name"].split()[0].lower() in said.split()]
    if len(who) != 1:
        return None
    c, today = who[0], date.today()
    open_ = sorted((i for i in read("invoices") if i["customer"] == c["name"] and not i["paid"]), key=lambda i: i["due"])
    due = [i for i in open_ if i["due"] < today.isoformat()]
    if not due:
        return f"{c['name']} isn’t late.", [(f"Invoice {i['id']}", f"{money(i['total'])}, due {ground.on(i['due'])}") for i in open_], "Nothing is open there." if not open_ else "A reminder now would only annoy them. Ask me again after the day.", ""
    which = " and ".join(f"invoice {i['id']} over {money(i['total'])}, due on {date.fromisoformat(i['due'][:10]):%B %-d, %Y}" for i in due)
    letter = f"To: {c.get('email') or '[address]'}\nSubject: {'Invoice' if len(due) == 1 else 'Invoices'} {' and '.join(str(i['id']) for i in due)}\n\nDear {(c.get('contact') or 'all').split()[0]},\n\nwe can’t see your payment yet for {which}. Could you tell us when it will come? If it is already on its way, please forget this mail. If something is wrong with the {'invoice' if len(due) == 1 else 'invoices'}, tell me and I’ll look into it.\n\nKind regards,\n[your name]"
    return f"Here is the mail to {c['name']}. Nothing was sent.", [], "Read it before you send it.", letter


def both(desk, text, read, money, lines=None):
    """Two questions in one sentence, if each has an answer of its own."""
    parts = [p.strip(" ,") for p in re.split(r"(?i)\s*[,;?]\s*(?:and |also |then )?(?=(?:who|what|which|how|when|where|why|is|are|do|does|did|can|could|should)\b)|\s+and (?=(?:who|what|which|how much|how many|when|where)\b)", str(text)) if p.strip(" ,?")]
    if not 2 <= len(parts) <= 3:
        return None
    from .known import answer as whole
    said, held = [], None
    for p in parts:
        a = whole(desk, p, read, money, lines, once=True)
        told = a["say"] if a else next((r["text"] for r in desk.asked({"text": p})["records"][:1]), None) if lines is None and hasattr(desk, "asked") else None
        if not told:
            return None
        said.append(told)
        if lines is None:  # "Which machine is down, and what waits for it?" The answer to the second has to speak of the same thing.
            from .earlier import things
            if len(parts) > len(said) and re.search(r"(?i)\b(?:it|them|they)\b", parts[len(said)]):
                who = [n for n in things(desk, told)[0] if n in {r["name"] for k in ("machines", "customers", "suppliers") for r in read(k)}]
                if len(who) != 1:
                    return None
                parts[len(said)], held = re.sub(r"(?i)\b(?:it|them|they)\b", who[0], parts[len(said)]), who[0]
            elif held and held not in told:
                return None
    return " ".join(said), [], ""


def answer(desk, text, read, money, lines=None):
    """(what to say, rows, how), or None. `lines` are those of ground.py that this person may see. Whoever sees everything gets them all."""
    said = " ".join(str(text).casefold().replace("’", "'").split()).rstrip("?!. ")
    if found := counsel.view(desk, text, said, read, money):
        return found
    if found := reminder(desk, text, said, read, money):
        return found
    if len(said) > 220 or re.match(r"(?:please )?(?:write|draft|send|remind|make me|create|add|note|remember)\b", said):
        return None
    for how in (nobody, cash, pays, quote, makes, deliver, share, billed):
        if found := how(text, said, read, money):
            return found
    for _, _, line, when, lead in ground.lines(desk.file) if lines is None else lines:
        if when and getattr(when, "name", "") in said and re.search(when, said):
            first, _, rest = re.sub(r"(?<=[a-z0-9%)”])\. (?=[A-Z])", ".\0", lead + line, count=1).partition("\0")
            return first.strip(), [], rest
    return None
