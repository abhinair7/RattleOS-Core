"""What an email needs, worked out from the company's own records with no model.

An email is information and never an order. Whatever stands in one can only pick from what is written here: say what it is about, prepare an answer or a
change, and wait for a yes. An answer holds nothing but what belongs to the company that wrote, and only if it came from the address in the records.
"""

from datetime import date
import html
import re

from apps import business

from . import office
from .colleagues import count

ANYBODY = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "aol.com", "gmx.net", "gmx.de", "web.de", "proton.me", "protonmail.com"}  # An address there says nothing about a company.
BY_ITSELF = re.compile(r"(?i)^(?:no-?reply|do-?not-?reply|newsletter|news|notifications?|mailer-daemon|marketing|updates?)\b")
MONEY_GOES = r"(?:bank(?:ing)? (?:details|accounts?|information|data|connection)|iban|swift|routing number|account (?:numbers?|details)|payment details|remittance (?:details|address))"
NEW = r"(?:chang\w+|new|updat\w+|different|switch\w+|moved|no longer)"
OTHER = r"\b(?:new|different|another|other|following|changed) (?:\w+ )?account\b"
PAYS = r"\b(?:pay\w*|paid|transfers?|wire|remit\w*|funds)\b"
BANK = re.compile(rf"(?is)\b{MONEY_GOES}\b.{{0,80}}\b{NEW}\b|\b{NEW}\b.{{0,60}}\b{MONEY_GOES}\b|{OTHER}.{{0,80}}{PAYS}|{PAYS}.{{0,80}}{OTHER}")
PLACE = re.compile(r"(?i)\b(?:bank\w*|iban|swift|routing|account)\b")  # From a supplier, this together with paying is enough. A false alarm costs a phone call.
PAYING = re.compile(rf"(?i){PAYS}")
SECRET = re.compile(r"(?i)\b(?:gift ?cards?|(?:confirm|verify|send|share|enter|reset) (?:me |us )?your (?:password|login|credentials|account)|(?:one-time|verification|security) code|(?:send|give|tell|forward|share|read)\b.{0,30}\bcode\b.{0,50}\b(?:received|sent|text|sms|phone))\b")
CANCEL = re.compile(r"(?i)\b(?:cancel|call off|withdraw)\b.{0,40}\border\b|\border\b.{0,40}\b(?:cancel(?:led)?|call off)\b|\b(?:pull out of|back out of|stop|no longer (?:need|want)|don.t (?:need|want))\b.{0,30}\border\b")
WRONG = re.compile(r"(?i)\b(?:damaged|broken|defective|faulty|scratched|cracked|wrong (?:part|item|product|size|quantity)|missing (?:part|item|piece)s?|(?:won.?t|will not|doesn.?t|does not|don.?t|isn.?t|not) (?:work\w*|fit\w*|charg\w*|start\w*|turn\w* on|power\w*|respond\w*)|stopped working|failed|dead on arrival|crack|dent(?:ed)?|leak\w*|only (?:got|received|had)|complain\w*|unacceptable|send (?:it|them) back|return (?:it|them))\b")
OWES = re.compile(r"(?i)\b(?:invoices?|bills?|statement|balance|outstanding|(?:what|how much) (?:do|does) we (?:still )?owe|still owe|open amount)\b")
WHERE = re.compile(r"(?i)\bwhere(?: is|.s| are)\b|\bwhen (?:will|can|do|does|is|are)\b|\b(?:status|tracking|eta|still waiting|any news|any update|not (?:yet )?(?:arrived|received)|hasn.?t (?:arrived|come)|haven.?t (?:arrived|come|received)|delivery date|on (?:its|the) way|how far along|(?:were|was) promised|(?:meant|supposed|due) to (?:be here|arrive|ship|come)|should have (?:been here|arrived|shipped|come)|when\b.{0,40}\b(?:get here|arrives?|ships?|comes?|be here|lands?)|(?:has|have|did|is|are)\b.{0,25}\b(?:ship(?:ped)?|left|leaving|gone out|sent)\b.{0,15}\?|(?:checking in|follow(?:ing)? up|chasing|asking) (?:on|about|up on|after)?.{0,20}\border)\b")
BUYS = re.compile(r"(?i)\b(?:(?:like|want) to (?:order|buy)|please (?:send|ship|deliver|supply)|we (?:need|order)|order for|purchase order|new order|buy|place an order)\b")
PRICE = re.compile(r"(?i)\b(?:costs?|prices?|pricing|quot(?:e|ation)|how much (?:is|are|for|would)|offer)\b")
HAVE = re.compile(r"(?i)\b(?:got|received|has|have|had|arrived|came)\b")
LATER = re.compile(r"(?i)\b(?:delay\w*|postpon\w*|late[r]?|not (?:be )?(?:able|ready)|behind schedule|push(?:ed)? back|new (?:delivery |ship(?:ping)? )?date|instead of|shortage|(?:won.?t|can.?t|will not|cannot) (?:be|make|ship|deliver)|running behind|another (?:week|month|few|couple)|more time)\b")
OLD = re.compile(r"(?m)^(?:>.*|-{2,} ?(?:Original Message|Forwarded message).*|_{10,}|On .{5,120} wrote:|From: .+)$")
NOTHING = re.compile(r"(?i)\bno (?:further )?action (?:is )?(?:needed|required)\b|\bdo not reply\b|\bunsubscribe\b")
NUMBER = re.compile(r"(?i)\b(?:orders?|po|p\.o\.)(?: (?:no\.?|number|nr\.?))? ?[#:]? ?(\d{1,9})\b|#(\d{1,9})\b")
FEW = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
FIRST = {"risk": 0, "wrong": 1, "later": 2, "order": 3, "cancel": 3, "price": 4, "where": 4, "owes": 5, "bill": 5, "known": 6, "new": 7}


def plain(text):
    """The words of a page that came as HTML."""
    text = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", str(text))
    text = re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|li|h\d)>", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r" *\n *", "\n", re.sub(r"[ \t\xa0]+", " ", html.unescape(re.sub(r"<[^>]*>", " ", text))))).strip()


def fresh(text):
    """What this email says itself, without the ones it answers."""
    m = OLD.search(text)
    return text[:m.start()].strip() if m and text[:m.start()].strip() else text


def day(iso):
    d = date.fromisoformat(str(iso)[:10])
    return f"{d:%B} {d.day}"


def apart(a, b):
    """How many letters have to change to make one word of the other."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def alike(domain, known):
    """Whether an address was made to look like one that is known, such as cobalt-labs.co for cobaltlabs.com."""
    a, b = (re.sub(r"[^a-z]", "", d.rsplit(".", 1)[0].translate(str.maketrans("0135", "oles")).replace("rn", "m").replace("vv", "w")) for d in (domain, known))
    return domain != known and len(b) > 4 and (a == b or len(b) > 7 and b in a or apart(a, b) <= (2 if len(b) > 9 else 1))


class Book:
    """Who the company knows, read once for a whole mailbox."""

    def __init__(self, desk):
        self.file, self.money = desk.file, office.money(desk)
        self.name = desk.ready()["name"]
        self.by, self.of = {}, {}
        for role in ("supplier", "customer"):
            for r in self.read(f"{role}s"):
                if "@" in (r["email"] or ""):
                    mail = r["email"].strip().lower()
                    self.by[mail] = (role, r)
                    self.of.setdefault(mail.split("@")[1], (role, r))
        self.contacts = {" ".join(r["contact"].casefold().split()): r for _, r in self.by.values() if len((r["contact"] or "").split()) > 1}
        self.products = sorted((p for p in self.read("products") if len(p["name"]) > 2), key=lambda p: -len(p["name"]))

    def read(self, name, **given):
        return business.run(self.file, name, given)

    def who(self, address):
        """(role, record, how sure): the very address, only the company's domain, or one that was made to look like it."""
        domain = address.split("@")[-1]
        if address in self.by:
            return *self.by[address], "sure"
        if domain in ANYBODY:
            return None, None, ""
        if domain in self.of:
            return *self.of[domain], "domain"
        fake = next((v for d, v in self.of.items() if d not in ANYBODY and alike(domain, d)), None)
        return (*fake, "alike") if fake else (None, None, "")

    def wanted(self, text):
        """[(product, how many or None)] for each product that is named, by its name or its code."""
        out, left = [], text
        for p in self.products:
            name = "|".join(re.escape(x) for x in (p["name"], p.get("sku") or "") if len(x) > 2)
            many = rf"(?P<{{}}>\d{{{{1,6}}}}(?:,\d{{{{3}}}})*|{'|'.join(FEW)})"
            m = re.search(rf"(?i)(?:\b{many.format('a')} ?(?:x|×|pcs\.?|pieces?|units?)? ?(?:of )?(?:the |your )?)?\b(?:{name})(?:e?s)?\b(?: ?(?:x|×|:|-|,)? ?{many.format('b')}\b(?! ?(?:%|mm|cm|v|w|a|kg|days?|weeks?|months?|years?|degrees?)\b))?", left)
            if m:
                said = (m["a"] or m["b"] or "").lower().replace(",", "")
                out.append((p, FEW.get(said) or (int(said) if said else None)))
                left = left[:m.start()] + " " + left[m.end():]
        return out


def answer(book, letter, words):
    hello = (letter["name"] or "").split()[0] if letter["name"] and "@" not in letter["name"] else ""
    return f"Hello{' ' + hello if hello else ''},\n\n{words}\n\nBest regards,\n{book.name}"


def theirs(book, record, text):
    """(their order that is named, a number that isn't theirs, all their open ones)."""
    mine = [o for o in book.read("orders", search=record["name"]) if o["customer"] == record["name"]]
    asked = [int(a or b) for a, b in NUMBER.findall(text)]
    named = next((o for o in mine if o["id"] in asked or len(o["reference"] or "") > 2 and re.search(rf"(?i)(?<!\w){re.escape(o['reference'])}(?!\w)", text)), None)
    return named, None if named or not asked else asked[0], [o for o in mine if o["status"] == "open"]


def where(book, order):
    """How an order stands, in words that the customer may read."""
    called = f"Your order {order['reference'] or order['id']}"
    if order["status"] != "open":
        return f"{called} {'has left us' if order['status'] == 'shipped' else 'was cancelled'}."
    if not order["due"]:
        return f"{called} is in work. We’ll write to you as soon as the day of delivery is fixed."
    return f"{called} is in work, and we promised it for {day(order['due'])}." if order["due"] >= date.today().isoformat() else f"{called} was promised for {day(order['due'])} and is late. We’re sorry. We’ll write to you with a new date."


def customer(book, letter, record, text):
    name, tell = record["name"], lambda words: answer(book, letter, words)
    named, other, still = theirs(book, record, text)
    lines, buys = book.wanted(text), BUYS.search(text)
    if WRONG.search(text):
        return {"kind": "wrong", "say": f"{name} isn’t happy with something.", "more": f"It’s about order {named['id']}." if named else "",
                "reply": tell("thank you for telling us, and we’re sorry for the trouble. We’re looking into it now and will write to you today. If you have photos, please send them.")}
    if CANCEL.search(text):
        if named and named["status"] == "open":
            return {"kind": "cancel", "say": f"{name} wants to cancel order {named['id']}, {book.money(named['total'])}.", "change": {"name": "cancel_order", "arguments": {"order": named["id"]}}, "reply": tell(f"we have your wish to cancel order {named['reference'] or named['id']} and will confirm it as soon as it’s done.")}
        gone = f" that was already {named['status']}" if named else ""
        return {"kind": "cancel", "say": f"{name} wants to cancel an order{gone}.", "reply": tell(where(book, named) if named else "which order would you like to cancel? Please send us its number.")}
    if lines and PRICE.search(text):
        rows = "\n".join(f"{n or 1} × {p['name']}: {book.money(p['price'] * (n or 1))}" for p, n in lines)
        return {"kind": "price", "say": f"{name} asks what {lines[0][0]['name']} costs.", "more": "The answer has the prices in your records.", "reply": tell(f"these are our prices:\n\n{rows}\n\nWould you like to order?")}
    if lines and (buys or all(n for _, n in lines) and not HAVE.search(text)) and not named and not WHERE.search(text):  # It is only prepared, so a guess costs no more than a no.
        if missing := [p["name"] for p, n in lines if not n]:
            return {"kind": "order", "say": f"{name} wants to order {missing[0]}, but doesn’t say how many.", "reply": tell(f"thank you for your order. How many of {' and '.join(missing[:3])} do you need?")}
        short = [p["name"] for p, n in lines if p["stock"] < n]
        list_ = ", ".join(f"{n} × {p['name']}" for p, n in lines)
        return {"kind": "order", "say": f"{name} orders {list_}.", "more": f"Not enough in stock of {' and '.join(short[:3])}." if short else "All of it is in stock.",
                "change": {"name": "create_order", "arguments": {"customer": name, "lines": [{"product": p["name"], "quantity": n} for p, n in lines], **({"reference": str(other)} if other else {})}}, "reply": tell(f"thank you for your order of {list_}. We’ve received it and will write to you with the day of delivery.")}
    if other and not named:
        return {"kind": "where", "say": f"{name} asks about order {other}, which isn’t theirs.", "reply": tell(f"we can’t find order {other} under your name. Could you check the number?")}
    if OWES.search(text) and not WHERE.search(text):
        open_ = [i for i in book.read("invoices", search=name) if i["customer"] == name and i["status"] in ("due", "overdue", "unpaid")]
        if not open_:
            return {"kind": "owes", "say": f"{name} asks about invoices. They owe nothing.", "reply": tell("everything is paid on your side. There are no open invoices.")}
        rows = "\n".join(f"Invoice {i['id']}: {book.money(i['total'])}, due {day(i['due'])}" for i in open_[:20])
        return {"kind": "owes", "say": f"{name} asks what is open: {book.money(sum(i['total'] for i in open_))}.", "reply": tell(f"these invoices are open:\n\n{rows}\n\nTogether {book.money(sum(i['total'] for i in open_))}.")}
    if named or WHERE.search(text) and still:
        about = [named] if named else still[:5]
        return {"kind": "where", "say": f"{name} asks where {'order ' + str(named['id']) if named else 'their order'} is.", "reply": tell("\n".join(where(book, o) for o in about))}
    return {"kind": "known", "say": f"{name} writes: {letter['subject'] or text[:80]}"}


def supplier(book, letter, record, text):
    name, tell = record["name"], lambda words: answer(book, letter, words)
    still = [p for p in book.read("purchases", search=name, open_only=True) if p["supplier"] == name]
    asked = [int(a or b) for a, b in NUMBER.findall(text)]
    named = next((p for p in still if p["id"] in asked or len(p["reference"] or "") > 2 and p["reference"].lower() in text.lower()), still[0] if len(still) == 1 else None)
    what = ", ".join(li["material"] for li in named["lines"][:3]) if named else ""
    if LATER.search(text):
        ours_ = f" for our purchase order {named['reference'] or named['id']}" if named else ""
        return {"kind": "later", "say": f"{name} will be late{f' with {what}' if what else ''}.", "more": f"Purchase order {named['id']} was promised for {day(min(li['due'] for li in named['lines']))}." if named else f"{count(len(still), 'purchase order')} are open with them.",
                "reply": tell(f"thank you for letting us know. What is the new day of delivery{ours_}, and can you send a part of it earlier?")}
    if re.search(r"(?i)\binvoice\b", text):
        sums = {round(float(m.replace(",", "")) * 100) for m in re.findall(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?:\.\d\d)?(?![\d,])|(?<![\d.,])\d+(?:\.\d\d)?(?![\d,.]\d)", text) if len(m) < 16}
        if named and named["total"] in sums:
            return {"kind": "bill", "say": f"{name} sent an invoice. It fits purchase order {named['id']}, {book.money(named['total'])}.", "more": "Pay it to the account that you used before."}
        return {"kind": "bill", "say": f"{name} sent an invoice.", "more": f"I don’t see {book.money(named['total'])} in it, which is what purchase order {named['id']} comes to. Compare them before you pay." if named else "I can’t tell which purchase order it belongs to."}
    return {"kind": "known", "say": f"{name} writes: {letter['subject'] or text[:80]}"}


def judge(book, letter):
    """What this email needs: {kind, say, more, reply, change}, or None if it needs nobody. The checks for fraud come before everything else."""
    text = f"{letter['subject']}\n{fresh(letter['text'])}"[:20_000]
    role, record, sure = book.who(letter["from"])
    name, phone = record["name"] if record else letter["name"] or letter["from"], (record or {}).get("phone")
    call = f"Call {record['contact'] or name} at {phone}, the number in your own records." if phone else "Call them at a number that you had before, not one from this email."
    risk = lambda say, more: {"kind": "risk", "say": say, "more": more}  # noqa: E731
    if sure == "alike":
        return risk(f"This only looks like {name}.", f"It came from {letter['from']}. You know them as {record['email']}. Don’t answer, and don’t open anything in it.")
    if not record and (known := book.contacts.get(" ".join(letter["name"].casefold().split()))):
        return risk(f"{letter['name']} writes from an address that you don’t know.", f"It came from {letter['from']}. You know them as {known['email']}. Ask them there whether this is theirs.")
    if BANK.search(f"{letter['subject']}\n{letter['text']}"[:40_000]):
        return risk(f"{name} wants the money to go to another account.", f"Change nothing and pay nothing on the word of an email. {call}")
    if role == "supplier" and PLACE.search(text) and PAYING.search(text) and not re.search(r"(?i)\binvoice\b", text):
        return risk(f"{name} writes about where the money should go.", f"Pay only to the account that you used before. {call}")
    if SECRET.search(text):
        return risk(f"{name} asks for something that nobody should send.", "Passwords, codes and gift cards are never asked for by email. Don’t answer.")
    if record and letter.get("proof") == "failed":
        return risk(f"This may not come from {name}.", f"Your mail service couldn’t confirm the sender. {call}")
    if record and letter.get("back") and letter["back"].split("@")[-1] != letter["from"].split("@")[-1]:
        return risk(f"An answer to {name} would go somewhere else.", f"It would go to {letter['back']}, and not to {letter['from']}. {call}")
    if letter.get("list") or BY_ITSELF.match(letter["from"]) or not record and NOTHING.search(text):
        return None
    if not record:
        lines = book.wanted(text)
        return {"kind": "new", "say": f"{name} asks about {lines[0][0]['name']}." if lines else f"{name} writes: {letter['subject'] or text[:80]}", "more": "They aren’t in your records yet." if lines else ""}
    if sure != "sure":  # Somebody there, but not the person in the records. What they may know is for a person to say.
        return {"kind": "known", "say": f"{letter['name'] or letter['from']} from {name} writes: {letter['subject'] or text[:80]}", "more": f"You usually hear from {record['contact'] or record['email']}."}
    return (customer if role == "customer" else supplier)(book, letter, record, text)


def ours(book):
    """What we should write ourselves: who hasn't paid, and who hasn't delivered."""
    out, today = [], date.today()
    late = {}
    for i in book.read("invoices", status="overdue"):
        if "@" in (i.get("email") or ""):
            late.setdefault(i["customer"], []).append(i)
    for name, bills in late.items():
        days = (today - date.fromisoformat(min(i["due"] for i in bills))).days
        rows = "\n".join(f"Invoice {i['id']}: {book.money(i['total'])}, due {day(i['due'])}" for i in bills[:20])
        words = "this may have slipped through, so here is a short reminder:" if days < 15 else "these invoices are still open:"
        out.append({"id": f"remind:{','.join(str(i['id']) for i in bills)}", "kind": "remind", "to": bills[0]["email"].strip().lower(), "subject": "A reminder about our invoice" if len(bills) == 1 else "A reminder about our invoices", "money": sum(i["total"] for i in bills),
                    "say": f"{name} owes {book.money(sum(i['total'] for i in bills))}, {count(days, 'day')} late.",
                    "reply": answer(book, {"name": bills[0]["contact"]}, f"{words}\n\n{rows}\n\nPlease tell us when we can expect the payment. If you’ve already paid, thank you, and forget this email.")})
    mail = {r["name"]: r for role, r in book.by.values() if role == "supplier"}
    soon = {}
    for p in book.read("purchases", open_only=True):
        gone = [li for li in p["lines"] if li["due"] < today.isoformat() and li["good"] < li["quantity"]]
        if gone and p["supplier"] in mail:
            soon.setdefault(p["supplier"], []).extend((p, li) for li in gone)
    for name, lines in soon.items():
        rows = "\n".join(f"Purchase order {p['reference'] or p['id']}: {li['quantity'] - li['good']:,} {li['unit']} of {li['material']}, due {day(li['due'])}" for p, li in lines[:20])
        out.append({"id": f"nudge:{','.join(str(li['id']) for _, li in lines)}", "kind": "nudge", "to": mail[name]["email"].strip().lower(), "subject": "When will our order arrive?", "money": 0,
                    "say": f"{name} is late with {lines[0][1]['material']}{f' and {len(lines) - 1} more' if len(lines) > 1 else ''}.",
                    "reply": answer(book, {"name": mail[name]["contact"]}, f"we’re still waiting for this:\n\n{rows}\n\nWhen will it arrive? If a part of it is ready, please send that first.")})
    return sorted(out, key=lambda x: -x["money"])
