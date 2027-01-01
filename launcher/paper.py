"""A finished page to hand on: a report on the sales, the suppliers, what is owed, the stock, the machines or one customer, as a PDF.

Each figure comes from the records and is the same that Mello says. No model writes any of it. The PDF is written here, with the letters that every
reader of PDFs brings along, so nothing has to be installed.
"""

import base64
from datetime import date
import re
import zlib

from . import known, office
from .colleagues import count
from .ontology import near

LEAD = r"(?:(?:please|mello|can you|could you|will you|would you|i want you to|i need you to|now|ok|okay|also|and|then) )*"
MAKE = re.compile(rf"^{LEAD}(?:(?:make|create|prepare|write|build|give|send|draft|generate|do|put together|compile|i need|i want|need|want|get) (?:me |us |up |my boss |the board )*)?(?:(?:a|an|the|my|our|this month's|today's|short|quick|small|simple|new|one|1|single|page|pager|one-page|one-pager|pdf|monthly|weekly|management|status|board|full|sales|stock|supplier|suppliers|customer|money|finance|machine|machines|inventory|cash) )*(?:report|one-?pager|one pager|pdf|dashboard|handout|fact ?sheet)\b(?P<rest>.*)$")
MEET = re.compile(rf"^{LEAD}(?:prepare|prep|get me ready for|brief me (?:for|on|about)|help me prepare(?: for)?|make me ready for|what (?:should|do) i (?:need to )?know (?:before|for))\b(?P<rest>.*\b(?:meeting|call|visit|appointment|talk|lunch)\b.*)$")
ONE = re.compile(rf"^{LEAD}(?:summari[sz]e|sum up|give me (?:a )?(?:summary|overview) (?:of|on)) (?:the (?:customer|supplier) )?(?P<rest>.+)$")
ABOUT = (
    ("owed", r"\b(?:overdue|owed?|owes|unpaid|outstanding|receivables?|late (?:invoices?|payers?|payments?)|invoices?|cash)\b", "What customers owe"),
    ("sales", r"\b(?:sales|revenue|turnover|income|orders?|money|finance|business did|earnings)\b", "Sales"),
    ("suppliers", r"\b(?:suppliers?|vendors?|deliver\w+|purchas\w+)\b", "Suppliers"),
    ("stock", r"\b(?:stock|inventory|materials?|warehouse|shelf|parts?)\b", "Stock"),
    ("machines", r"\b(?:machines?|production|downtime|shop floor|factory|stops)\b", "Machines"),
    ("company", r"\b(?:company|business|everything|board|management|boss|month|week|status|we|us|it all)\b|^$", "The company at a glance"),
)


def answer(desk, text):
    s = " ".join(str(text).casefold().replace("’", "'").split()).strip(" .!?")
    if len(s) > 200 or not desk.ready():
        return None
    if m := MEET.match(s):
        return meeting(desk, text)
    if (m := ONE.match(s)) and len(m["rest"].split()) <= 4 and not re.search(r"\b(?:complaint|e?mail|letter|document|invoice|order|file|paper|report)s?\b", m["rest"]) and (told := meeting(desk, text)):
        return told  # "Summarize Vantry Marine" asks what somebody should know before talking to them.
    if not (m := MAKE.match(s)) or re.search(r"\b(?:every|each|daily)\b", s):
        return None
    made = next(((k, title) for k, words, title in ABOUT if re.search(words, re.sub(r"\b(?:for|to) (?:my|the|our) (?:boss|board|manager|team|ceo|bank)\b", "", m["rest"]).strip())), None) \
        or next(((k, title) for k, words, title in ABOUT[:5] if re.search(words, s)), None)
    if not made:
        return None
    read, money = office.reader(desk), office.money(desk)
    parts = sections(desk, made[0], read, money)
    if not parts:
        return said("There is nothing in the records yet to put into that.", "A list of your orders or invoices is enough. Drop it here.")
    title = made[1]
    name = desk.ready()["name"]
    return said(f"Your page is ready. {parts[0]['say']}", "", [r if isinstance(r, tuple) else (r,) for r in parts[0]["rows"][:8]], "The report has this and more, all from your records.",
                paper={"name": f"{title}, {date.today():%Y-%m-%d}.pdf", "file": base64.b64encode(page(title, name, parts)).decode(), "type": "application/pdf", "label": "Save it as a PDF", "kept": bool(desk.names(*words(parts)))})


def words(parts):
    """Everything that the page says, so that somebody can look whether it may leave this computer."""
    return [str(c) for p in parts for c in (p["head"], p["say"], p["how"], *(x for r in p["rows"] for x in (r if isinstance(r, (tuple, list)) else (r,))))]


def said(say, more="", rows=(), how="", **rest):
    return {"say": say, "more": more, "rows": list(rows), "how": how, "room": None, "drawer": None, "id": "paper", **rest}


def part(head, found):
    """A part of a page from what `known` says: (the sentence, the rows, where it comes from)."""
    return {"head": head, "say": found[0], "rows": found[1], "how": found[2]}


def sections(desk, kind, read, money):
    bills, orders = read("invoices"), read("orders")
    out = []
    if kind in ("sales", "company") and bills:
        out.append(part("Money by month", known.earned(desk, read, money)))
    if kind == "sales" and (sold := best(orders, money)):
        out += sold
    if kind in ("owed", "company") and bills:
        out.append(part("Overdue", owed(bills, money)))
    if kind == "owed" and bills:
        out.append(part("Due next", soon(bills, money)))
    if kind == "suppliers" and read("suppliers"):
        out += [part("Late deliveries", known.late(desk, read, money)), part("On order", ordered(read, money))]
    if kind in ("stock", "company") and read("materials"):
        out.append(part("To order", known.buy(desk, read, money)))
    if kind == "stock" and read("products"):
        out.append(part("How long it lasts", known.runs_out(desk, read, money)))
    if kind in ("machines", "company") and read("machines"):
        out.append(part("Machine stops", known.stops(desk, read, money)))
    if kind == "company":
        out.insert(0, part("First", known.today(desk, read, money)))
    return out


def best(orders, money):
    """This month's customers and products by what was ordered."""
    month = [o for o in orders if o["status"] != "cancelled" and o["day"][:7] == f"{date.today():%Y-%m}"]
    if not month:
        return []
    who, what = {}, {}
    for o in month:
        who[o["customer"]] = who.get(o["customer"], 0) + o["total"]
        for line in o["lines"]:
            what[line["product"]] = what.get(line["product"], 0) + line["quantity"] * line["price"]
    top = lambda d: sorted(d.items(), key=lambda x: -x[1])  # noqa: E731
    return [part(head, (f"{top(d)[0][0]} {verb} most this month, {money(top(d)[0][1])} of {money(sum(d.values()))}.", [(k, money(v)) for k, v in top(d)[:6]], "By the orders of this month, before tax."))
            for head, d, verb in (("Customers", who, "ordered"), ("Products", what, "sold"))]


def short(iso):
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}"


def owed(bills, money):
    late = sorted((b for b in bills if b["status"] == "overdue"), key=lambda b: b["due"])
    if not late:
        return "Nothing is overdue.", [], ""
    whole = sum(b["total"] for b in late)
    return (f"{money(whole)} is overdue in {count(len(late), 'invoice')}.", [("Invoice", "Customer", "Due", "Amount"), *((str(b["id"]), b["customer"], short(b["due"]), money(b["total"])) for b in late[:12])], "")


def soon(bills, money):
    open_ = sorted((b for b in bills if not b["paid"] and b["status"] not in ("overdue", "cancelled")), key=lambda b: b["due"])
    if not open_:
        return "No other invoice is open.", [], ""
    return (f"{money(sum(b['total'] for b in open_))} more is open and not due yet.", [("Invoice", "Customer", "Due", "Amount"), *((str(b["id"]), b["customer"], short(b["due"]), money(b["total"])) for b in open_[:10])], "")


def ordered(read, money):
    open_ = [p for p in read("purchases") if p["status"] == "open"]
    if not open_:
        return "Nothing is on order.", [], ""
    by = {}
    for p in open_:
        by.setdefault(p["supplier"], []).append(p)
    return (f"{count(len(open_), 'purchase order')} worth {money(sum(p['total'] for p in open_))} {'is' if len(open_) == 1 else 'are'} open with {count(len(by), 'supplier')}.",
            [("Supplier", "Orders", "Worth"), *((k, str(len(v)), money(sum(p["total"] for p in v))) for k, v in sorted(by.items(), key=lambda x: -sum(p["total"] for p in x[1])))], "")


def meeting(desk, text):
    """What somebody should know about a customer or supplier before they talk to them."""
    who = next((f for f in desk.called(text) if f["kind"] in ("customer", "supplier")), None)
    if not who:
        return None
    with office.staff(desk).open() as db:  # A colleague is not the customer's person with the same first name.
        if not any(n.casefold() in text.casefold() for n in who["names"][:1]) and any(p["name"].casefold() in text.casefold() for p in office.staff(desk).people(db)):
            return None
    read, money, name = office.reader(desk), office.money(desk), who["names"][0]
    row = next(r for r in read(who["kind"] + "s") if r["name"] == name)
    person = f"You talk to {', '.join(filter(None, (row['contact'], row['phone'])))}. " if row["contact"] else ""
    if who["kind"] == "supplier":
        open_ = [p for p in read("purchases") if p["supplier"] == name and p["status"] == "open"]
        late = [p for p in open_ if p["late"]]
        rows = [(f"Purchase order {p['id']}", known.listed([line["material"] for line in p["lines"]]), "late" if p["late"] else "open", money(p["total"])) for p in open_]
        first = f"Ask when purchase order {late[0]['id']} comes. It is late" + (f", and so {'is' if len(late) == 2 else 'are'} {len(late) - 1} more." if len(late) > 1 else ".") if late else "Nothing of theirs is late, so there is room to talk about price and dates."
        return said(f"{first} {person}".strip(), f"{count(len(open_), 'purchase order')} worth {money(sum(p['total'] for p in open_))} {'is' if len(open_) == 1 else 'are'} open with them." if open_ else "No purchase order is open with them.", rows, "From your purchase orders.")
    bills, orders = [b for b in read("invoices") if b["customer"] == name], [o for o in read("orders") if o["customer"] == name and o["status"] != "cancelled"]
    late, waits = [b for b in bills if b["status"] == "overdue"], [o for o in orders if o["status"] == "open"]
    year = [o for o in orders if o["day"][:4] == str(date.today().year)]
    first = f"Bring up {money(sum(b['total'] for b in late))} that is overdue, since {near(min(b['due'] for b in late)).removeprefix('on ')}." if late else "They owe you nothing that is late."
    rows = [(f"Order {o['id']}", known.listed([line["product"] for line in o["lines"]]), money(o["total"])) for o in waits] + [(f"Invoice {b['id']}", "overdue" if b in late else f"due {near(b['due']).removeprefix('on ')}", money(b["total"])) for b in bills if not b["paid"]]
    return said(f"{first} {person}".strip(), (f"They wait for {'order ' if len(waits) == 1 else 'orders '}{known.listed([o['id'] for o in waits])}. " if waits else "") + (f"This year they ordered {count(len(year), 'time')}, for {money(sum(o['total'] for o in year))}." if year else ""), rows, "From your orders and invoices.")


# The PDF itself. Widths of Helvetica in thousandths of its size, for the letters from space to tilde, as every reader has them built in.
WIDE = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944,
        667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
WIDTH, HEIGHT, EDGE = 595, 842, 56  # An A4 page, in points.


def wide(text, size):
    return sum(WIDE[ord(c) - 32] if 32 <= ord(c) < 127 else 556 for c in text) * size / 1000


def cut(text, size, room):
    """The text in as many lines as it takes."""
    lines, now = [], ""
    for word in str(text).split():
        if now and wide(f"{now} {word}", size) > room:
            lines.append(now)
            now = word
        else:
            now = f"{now} {word}".strip()
    return [*lines, now] if now else lines


def shorter(text, size, room):
    if wide(text, size) <= room:
        return text
    while text and wide(text + "...", size) > room:
        text = text[:-1]
    return text.rstrip() + "..."


def amount(cell):
    """The number in a cell such as "$1,080.50", for a bar beside it."""
    m = re.fullmatch(r"[$€£]?(-?\d[\d,]*(?:\.\d+)?)(?: [A-Z]{3})?", cell)
    return float(m[1].replace(",", "")) if m else None


def page(title, company, parts):
    """The PDF as bytes. What doesn't fit on one page goes on to the next."""
    sheets, y = [[]], HEIGHT - EDGE

    def text(x, words, size=10, bold=False, grey=0.0, right=False):
        words = words.replace("−", "-")
        x -= wide(words, size) * (1.06 if bold else 1) if right else 0
        raw = words.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        sheets[-1].append(b"BT /%s %g Tf %g g %.1f %.1f Td (%s) Tj ET" % (b"B" if bold else b"R", size, grey, x, y, raw))

    def down(by):
        nonlocal y
        y -= by
        if y < EDGE + 20:
            sheets.append([])
            y = HEIGHT - EDGE

    room = WIDTH - 2 * EDGE
    y -= 12
    text(EDGE, title, 22, True)
    down(20)
    text(EDGE, f"{company}, {date.today():%B} {date.today().day}, {date.today().year}", 10, grey=.4)
    for p in parts:
        down(34)
        if y < EDGE + 90:  # A heading never stands alone at the foot of a page.
            sheets.append([])
            y = HEIGHT - EDGE
        text(EDGE, p["head"], 13, True)
        for line in cut(p["say"], 10.5, room):
            down(16)
            text(EDGE, line, 10.5)
        if p.get("bars"):  # Each row is a label, what is written, and how long its bar is.
            top, own = max(r[2] for r in p["rows"]), p["rows"]
            down(8)
            for label, words, n in own:
                down(20)
                text(EDGE, shorter(label, 9.5, 134), 9.5)
                sheets[-1].append(b"0.89 0.64 0.19 rg %.1f %.1f %.1f 9 re f" % (EDGE + 142, y - 1, max(1, 250 * n / top)))
                text(EDGE + room, words, 9.5, right=True)
        rows = [] if p.get("bars") else [[str(c) for c in (r if isinstance(r, (tuple, list)) else (r,))] for r in p["rows"]]
        if rows:
            down(6)
        many = max((len(r) for r in rows), default=0)
        head = many > 2 and len(rows) > 1 and not any(re.search(r"\d", c) for c in rows[0])
        bars = [amount(r[1]) if len(r) > 1 else None for r in rows[head:]] if p["head"] == "Money by month" else []
        top = max((b for b in bars if b), default=0)
        # Each column is as wide as what stands in it, and the first takes what is left.
        need = [max((wide(r[i], 9.5) * 1.06 for r in rows if len(r) > i), default=0) + 16 for i in range(many)]
        first = max(90, room - sum(need[1:]) - (130 if top else 0))
        for n, r in enumerate(rows):
            down(16)
            strong, x = head and n == 0, EDGE + min(first, need[0] + 130 if many > 2 and not top else first)
            text(EDGE, shorter(r[0], 9.5, first - 8), 9.5, strong, .35 if strong else 0)
            if top and n >= head and bars[n - head]:
                sheets[-1].append(b"0.89 0.64 0.19 rg %.1f %.1f %.1f 7 re f" % (EDGE + 62, y, 118 * bars[n - head] / top))
            if many == 2:
                text(EDGE + room, shorter(r[1], 9.5, room - first + 60) if len(r) > 1 else "", 9.5, right=True)
            else:
                for i, cell in enumerate(r[1:], 1):
                    number = i == many - 1 or all(amount(b[i]) is not None for b in rows[head:] if len(b) > i)  # The heading stands over its figures.
                    left = EDGE + room - sum(need[i:])
                    text(left + need[i] if number else max(left, x if i == 1 and not top else 0), cell, 9.5, strong, .35 if strong else 0, right=number)
        for line in cut(p["how"], 8.5, room):
            down(15)
            text(EDGE, line, 8.5, grey=.45)
    return bound(sheets, title)


def bound(sheets, title):
    """The parts of the file, with the table at the end that says where each of them begins."""
    kids = " ".join(f"{5 + 2 * i} 0 R" for i in range(len(sheets)))
    things = [b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {len(sheets)} >>".encode(),
              *(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % f for f in (b"Helvetica", b"Helvetica-Bold"))]
    for i, sheet in enumerate(sheets):
        packed = zlib.compress(b"\n".join(sheet))
        things += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDTH} {HEIGHT}] /Resources << /Font << /R 3 0 R /B 4 0 R >> >> /Contents {6 + 2 * i} 0 R >>".encode(), b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(packed), packed)]
    name = title.encode("cp1252", "replace").replace(b"(", b"").replace(b")", b"")
    things.append(b"<< /Title (%s) /Producer (Mello) >>" % name)
    out, at = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n", []
    for n, thing in enumerate(things, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, thing)
    start = len(out)
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(at) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(at) + 1, len(things), start)
