"""What somebody wants to take along: a list as a spreadsheet, a chart as a page, slides for a meeting, or two spans of time held side by side.

Every figure comes from the records. No model writes any of it, and nothing has to be installed: a spreadsheet and slides are a few plain files, packed together.
"""

import base64
from datetime import date, timedelta
import io
import re
from xml.sax.saxutils import escape
import zipfile

from apps import business

from . import office, paper
from .colleagues import count

SHEET = r"(?:(?:excel|google) )?(?:spread ?sheet|work ?sheet|excel(?: (?:file|sheet|list|table))?|xlsx|csv(?: file)?)"
SLIDES = r"(?:presentation|power ?point(?: (?:presentation|deck|file))?|slide ?(?:deck|show)|slides|pitch deck|deck)"
CHART = r"(?:bar )?(?:chart|graph)"
VERB = r"(?:make|create|prepare|write|build|give|send|draft|generate|do|put together|show|draw|plot|export|download|get|save|put|turn|i need|i want|need|want)"
FIRST = re.compile(rf"^{paper.LEAD}(?:{VERB} (?:me |us |up |my boss |the board )*)?(?:(?:a|an|the|my|our|new|quick|short|small|simple|full) )*(?P<form>{SHEET}|{SLIDES}|{CHART})s?\b(?: (?:of|with|about|on|for|from|showing|that shows))?(?P<rest>.*)$")
LAST = re.compile(rf"^{paper.LEAD}{VERB} (?:me |us )?(?P<rest>.+?) (?:to|as|into|in|on) (?:a |an |the )?(?P<form>{SHEET}|{SLIDES}|{CHART})s?$")
AGAINST = re.compile(r"\b(?:compare|how (?:does|did|do|is|are)|versus|vs|against|better than|more than|up on|down on)\b.*\b(?:last|previous|before|year ago)\b|\b(?:last|previous) (?:month|quarter|year)\b.*\b(?:versus|vs|against|compared (?:to|with))\b")
DAY, MONEY, NUMBER, TEXT = "day", "money", "number", "text"


def day(iso):
    return str(iso or "")[:10]


def lines(desk, name):
    """Every record of a kind. What Mello reads for its answers leaves out the purchase orders that are done."""
    return business.run(desk.file, "purchases", {"open_only": False}) if name == "purchases" else office.reader(desk)(name)


def goods(o):
    return ", ".join(f"{line['quantity']:g} x {line.get('product') or line.get('material')}" for line in o["lines"])


# What can be a list: the words for it, its name, where it lies, its columns, and whom a row belongs to.
LISTS = (
    ("invoices", r"\b(?:invoices?|bills|owes?|owed|overdue|unpaid|receivables?)\b", "Invoices", [("Invoice", NUMBER, "id"), ("Customer", TEXT, "customer"), ("Contact", TEXT, "contact"), ("Email", TEXT, "email"), ("Date", DAY, "day"), ("Due", DAY, "due"), ("Paid on", DAY, "paid"), ("Status", TEXT, "status"), ("Amount", MONEY, "total")]),
    ("purchases", r"\b(?:purchase orders?|purchases|purchasing)\b", "Purchase orders", [("Order", NUMBER, "id"), ("Supplier", TEXT, "supplier"), ("Ordered on", DAY, "day"), ("Due", DAY, lambda p: min((day(x["due"]) for x in p["lines"] if x["due"]), default="")), ("Goods", TEXT, goods), ("Status", TEXT, lambda p: "late" if p["late"] else p["status"]), ("Amount", MONEY, "total")]),
    ("orders", r"\b(?:orders?|sales)\b", "Orders", [("Order", NUMBER, "id"), ("Customer", TEXT, "customer"), ("Ordered on", DAY, "day"), ("Due", DAY, "due"), ("Goods", TEXT, goods), ("Status", TEXT, "status"), ("Amount", MONEY, "total")]),
    ("customers", r"\b(?:customers?|clients?|contacts?)\b", "Customers", [("Customer", TEXT, "name"), ("Contact", TEXT, "contact"), ("Email", TEXT, "email"), ("Phone", TEXT, "phone"), ("Orders", NUMBER, "orders"), ("Owes", MONEY, "owes")]),
    ("suppliers", r"\b(?:suppliers?|vendors?)\b", "Suppliers", [("Supplier", TEXT, "name"), ("Contact", TEXT, "contact"), ("Email", TEXT, "email"), ("Phone", TEXT, "phone"), ("Open purchase orders", NUMBER, "open_purchases")]),
    ("materials", r"\b(?:materials?|components?|raw)\b", "Materials", [("Code", TEXT, "code"), ("Material", TEXT, "name"), ("In stock", NUMBER, "stock"), ("Unit", TEXT, "unit"), ("Reorder at", NUMBER, "reorder"), ("On order", NUMBER, "on_order"), ("Cost", MONEY, "cost")]),
    ("machines", r"\b(?:machines?|downtime)\b", "Machines", [("Machine", TEXT, "name"), ("Kind", TEXT, "kind"), ("Status", TEXT, "status"), ("Since", DAY, "since"), ("Works on", TEXT, lambda m: (m["job"] or {}).get("product", "")), ("Minutes lost today", NUMBER, "minutes_lost")]),
    ("products", r"\b(?:products?|stock|inventory|price ?list|prices|items|parts)\b", "Products", [("Number", TEXT, "sku"), ("Product", TEXT, "name"), ("Price", MONEY, "price"), ("In stock", NUMBER, "stock"), ("Reorder at", NUMBER, "reorder")]),
)
# A word that leaves some rows out: how it is said, what the file is then called, and which rows stay.
ONLY = (
    (r"\b(?:overdue|late)\b", "late", lambda r: r.get("status") == "overdue" or r.get("late") is True or r.get("status") == "late"),
    (r"\b(?:unpaid|open|outstanding|owes?|owed)\b", "open", lambda r: not r["paid"] and r["status"] != "cancelled" if "paid" in r else r["owes"] > 0 if "owes" in r else r.get("status") == "open" or bool(r.get("open_purchases"))),
    (r"\bpaid\b", "paid", lambda r: bool(r.get("paid"))),
    (r"\b(?:low|short|to (?:re)?order)\b", "running low", lambda r: bool(r.get("low"))),
    (r"\b(?:stopped|down|standing)\b", "stopped", lambda r: bool(r.get("stopped"))),
    (r"\bthis year\b", "this year", lambda r: day(r.get("day"))[:4] == str(date.today().year)),
    (r"\bthis month\b", "this month", lambda r: day(r.get("day"))[:7] == f"{date.today():%Y-%m}"),
)


def answer(desk, text):
    s = " ".join(str(text).casefold().replace("’", "'").split()).strip(" .!?")
    if len(s) > 200 or not desk.ready() or re.search(r"\b(?:every|each|daily|weekly)\b", s):
        return None
    if span := AGAINST.search(s) and re.search(r"\b(month|quarter|year)\b", s):
        return beside(desk, s, span[1])
    if not (m := LAST.match(s) or FIRST.match(s)):
        return None
    form, rest = m["form"], m["rest"].strip()
    return chart(desk, rest) if re.fullmatch(CHART, form) else slides(desk, rest) if re.fullmatch(SLIDES, form) else sheet(desk, rest)


def handed(desk, say, name, raw, kind, label, seen, more="", rows=(), how=""):
    """The answer with the file. `kept` says whether it names somebody whose data stays on this computer."""
    return paper.said(say, more, rows, how or "All of it comes from your records.", paper={"name": re.sub(r"[^\w ,.-]", "", name), "file": base64.b64encode(raw).decode(), "type": kind, "label": label, "kept": bool(desk.names(*seen))})


# A list as a spreadsheet
def sheet(desk, rest):
    kind = next((k for k in LISTS if re.search(k[1], rest)), None) or (LISTS[5] if re.search(ONLY[3][0], rest) else None)  # What runs low is what the work needs.
    if not kind:
        return None
    name, _, title, columns = kind
    who = next((f["names"][0] for f in desk.called(rest) if f["kind"] in ("customer", "supplier")), None)
    keep = [(said, test) for words, said, test in ONLY if re.search(words, rest)]
    rows = [r for r in lines(desk, name) if all(test(r) for _, test in keep) and (not who or who in (r.get("customer"), r.get("supplier"), r.get("name")))]
    what = ", ".join([title, *(said for said, _ in keep), *([who] if who else [])])
    if not rows:
        return paper.said(f"There is nothing to put in it: {what.lower() if not who else what}.", "I looked in your records and found no line that fits.")
    columns = [c for c in columns if any(r.get(c[2]) if isinstance(c[2], str) else c[2](r) for r in rows)]  # A column that nobody filled in only takes room.
    table = [[r.get(get, "") if isinstance(get, str) else get(r) for _, _, get in columns] for r in rows]
    money, last = office.money(desk), columns[-1]
    whole = f", {money(sum(r[-1] or 0 for r in table))} in all" if last[1] == MONEY and last[0] in ("Amount", "Owes") else ""
    return handed(desk, f"Your spreadsheet is ready: {count(len(rows), 'line')}{whole}.", f"{what}, {date.today():%Y-%m-%d}.xlsx", book(title, columns, table), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "Save the spreadsheet",
                  [c for r in table for c in r if isinstance(c, str)], rows=[tuple(c[0] for c in columns[:2]) + (last[0],)] + [(str(r[0]), str(r[1]), money(r[-1] or 0) if last[1] == MONEY else f"{r[-1]}") for r in table[:6]] if len(columns) > 2 else ())


def letters(n):
    return chr(65 + n)  # No list here has more than 26 columns.


def clean(text):
    return escape(re.sub(r"[^\t\n\x20-\ud7ff\ue000-\ufffd]", "", str(text)))


def packed(files):
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as z:
        for name, words in files.items():
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + words, zipfile.ZIP_DEFLATED)
    return box.getvalue()


OPEN = "http://schemas.openxmlformats.org"
REL = f"{OPEN}/officeDocument/2006/relationships"


def rels(*to):
    return f'<Relationships xmlns="{OPEN}/package/2006/relationships">' + "".join(f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target="{where}"/>' for i, (kind, where) in enumerate(to, 1)) + "</Relationships>"


def types(*more):
    return f'<Types xmlns="{OPEN}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>' + \
        "".join(f'<Override PartName="{where}" ContentType="application/vnd.openxmlformats-officedocument.{kind}+xml"/>' for where, kind in more) + "</Types>"


def book(title, columns, rows):
    """An .xlsx. Words go in as words, so that a name that begins with "=" is never a formula. The sums at the end follow whatever is filtered."""
    def cell(at, kind, value):
        if value in (None, ""):
            return ""
        if kind == TEXT:
            return f'<c r="{at}" t="inlineStr"><is><t xml:space="preserve">{clean(value)}</t></is></c>'
        if kind == DAY:
            return f'<c r="{at}" s="3"><v>{(date.fromisoformat(day(value)) - date(1899, 12, 30)).days}</v></c>'
        return f'<c r="{at}"{" s=" + chr(34) + "2" + chr(34) if kind == MONEY else ""}><v>{value / 100 if kind == MONEY else value}</v></c>'

    end, far = len(rows) + 1, letters(len(columns) - 1)
    wide = [min(60, max([len(name), *(len(str(r[i] or "")) if kind == TEXT else 12 for r in rows)]) + 2) for i, (name, kind, _) in enumerate(columns)]
    lines = ["<row r=\"1\">" + "".join(f'<c r="{letters(i)}1" s="1" t="inlineStr"><is><t>{clean(name)}</t></is></c>' for i, (name, *_) in enumerate(columns)) + "</row>"]
    lines += [f'<row r="{n}">' + "".join(cell(f"{letters(i)}{n}", kind, r[i]) for i, (_, kind, _) in enumerate(columns)) + "</row>" for n, r in enumerate(rows, 2)]
    if sums := [i for i, (name, kind, _) in enumerate(columns) if kind == MONEY and name in ("Amount", "Owes")]:
        lines.append(f'<row r="{end + 2}">' + "".join(f'<c r="{letters(i)}{end + 2}" s="4"><f>SUBTOTAL(109,{letters(i)}2:{letters(i)}{end})</f><v>{sum(r[i] or 0 for r in rows) / 100}</v></c>' for i in sums) + "</row>")
    main = f'xmlns="{OPEN}/spreadsheetml/2006/main"'
    fonts = '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    looks = "".join(f'<xf numFmtId="{form}" fontId="{font}" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>' for form, font in ((0, 0), (0, 1), (4, 0), (14, 0), (4, 1)))
    return packed({
        "[Content_Types].xml": types(("/xl/workbook.xml", "spreadsheetml.sheet.main"), ("/xl/worksheets/sheet1.xml", "spreadsheetml.worksheet"), ("/xl/styles.xml", "spreadsheetml.styles")),
        "_rels/.rels": rels(("officeDocument", "xl/workbook.xml")), "xl/_rels/workbook.xml.rels": rels(("worksheet", "worksheets/sheet1.xml"), ("styles", "styles.xml")),
        "xl/workbook.xml": f'<workbook {main} xmlns:r="{REL}"><sheets><sheet name="{clean(title)[:31]}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/styles.xml": f'<styleSheet {main}>{fonts}<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="5">{looks}</cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": f'<worksheet {main}><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>'
        + "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(wide, 1)) + f'</cols><sheetData>{"".join(lines)}</sheetData><autoFilter ref="A1:{far}{end}"/></worksheet>',
    })


# A chart
def series(desk, rest):
    """What a chart shows: (its name, [(label, cents or minutes)], how to write one of them), or None."""
    read, money, now = office.reader(desk), office.money(desk), date.today()
    good = [o for o in read("orders") if o["status"] != "cancelled"]
    if re.search(r"\b(?:machines?|downtime|stops)\b", rest):
        since, sums = f"{now - timedelta(90)}", {}
        for x in read("stops"):
            if x["began"] >= since:
                sums[x["machine"]] = sums.get(x["machine"], 0) + 1
        return "Machine stops in 90 days", ranked(sums), lambda n: count(n, "stop")
    if re.search(r"\b(?:suppliers?|purchas\w+|spend\w*|spent|vendors?)\b", rest):
        return "Purchases by supplier", ranked(total((p["supplier"], p["total"]) for p in lines(desk, "purchases") if p["status"] != "cancelled")), money
    if re.search(r"\b(?:products?|parts|items)\b", rest):
        return "Sales by product", ranked(total((x["product"], x["quantity"] * x["price"]) for o in good for x in o["lines"])), money
    if re.search(r"\b(?:customers?|clients?)\b", rest):
        return "Sales by customer", ranked(total((o["customer"], o["total"]) for o in good)), money
    if re.search(r"\b(?:sales|revenue|orders?|turnover|months?|business|growth)\b", rest):
        months = [(now.year - (now.month - 1 - i < 0), (now.month - 1 - i) % 12 + 1) for i in range(11, -1, -1)]
        sums = [(f"{date(y, m, 1):%B %Y}", sum(o["total"] for o in good if o["day"].startswith(f"{y}-{m:02d}"))) for y, m in months]
        return "Sales by month", sums[next((i for i, (_, n) in enumerate(sums) if n), len(sums)):], money  # From the first month that has any.
    return None


def total(pairs):
    out = {}
    for k, n in pairs:
        out[k] = out.get(k, 0) + n
    return out


def ranked(sums, most=11):
    rows = sorted(((k, n) for k, n in sums.items() if n), key=lambda x: -x[1])
    return rows if len(rows) <= most + 1 else [*rows[:most], (f"{len(rows) - most} others", sum(n for _, n in rows[most:]))]


def tells(name, rows, write):
    """What the chart shows, in one sentence. A chart without one leaves the work to whoever looks at it."""
    whole, top = sum(n for _, n in rows), max(rows, key=lambda r: r[1])
    if name == "Sales by month":
        return f"{top[0]} was the strongest month with {write(top[1])}, of {write(whole)} in {count(len(rows), 'month')}."
    return f"{top[0]} is the largest with {write(top[1])}, {round(100 * top[1] / whole)}% of all."


def chart(desk, rest):
    found = series(desk, rest or "sales")
    if not found:
        return None
    name, rows, write = found
    if not rows:
        return paper.said("There is nothing in the records yet to draw.", "A list of your orders is enough. Drop it here.")
    say = tells(name, rows, write)
    part = {"head": name, "say": say, "rows": [(k, write(n), n) for k, n in rows], "how": "Cancelled orders are left out, and tax too." if name.startswith("Sales") else "", "bars": True}
    return handed(desk, say, f"{name}, {date.today():%Y-%m-%d}.pdf", paper.page(name, desk.ready()["name"], [part]), "application/pdf", "Save it as a PDF", paper.words([part]), rows=[(k, write(n)) for k, n in rows])


# Two spans of time side by side
def start(when, span):
    """The first day of the month, quarter or year that a day lies in."""
    return when.replace(day=1) if span == "month" else date(when.year, 3 * ((when.month - 1) // 3) + 1, 1) if span == "quarter" else date(when.year, 1, 1)


def beside(desk, s, span):
    """This month, quarter or year against the one before, or the same one a year ago. Both are counted over the same number of days, since a month that has just begun always looks bad.
    Its first days say nothing at all, so then the last full one stands for it."""
    today, read, money = date.today(), office.reader(desk), office.money(desk)
    first, end = start(today, span), today
    old_days = (today - first).days + 1
    if fresh := old_days < 7:
        end = first - timedelta(1)
        first = start(end, span)
    year_ago = span == "year" or re.search(r"\blast year\b|\byear ago\b", s)
    old = date(first.year - 1, first.month, 1) if year_ago else start(first - timedelta(1), span)
    long = (end - first).days
    until = first - timedelta(1) if fresh and not year_ago else min(old + timedelta(long), first - timedelta(1))
    within = lambda d, a, b: f"{a}" <= day(d) <= f"{b}"  # noqa: E731
    orders, bills = [o for o in read("orders") if o["status"] != "cancelled"], [b for b in read("invoices") if b["status"] != "cancelled"]
    met = {}
    for o in sorted(orders, key=lambda o: o["day"]):
        met.setdefault(o["customer"], o["day"])
    figures = lambda a, b: [sum(o["total"] for o in orders if within(o["day"], a, b)), sum(within(o["day"], a, b) for o in orders), sum(x["total"] for x in bills if within(x["day"], a, b)), sum(x["total"] for x in bills if x["paid"] and within(x["paid"], a, b)), sum(within(d, a, b) for d in met.values())]  # noqa: E731
    new, was = figures(first, end), figures(old, until)
    begun = f"This {span} is {count(old_days, 'day')} old, so I took the last full one. " if fresh else ""
    if not was[1]:
        none = "Nothing was ordered in the same days of" if any(within(o["day"], old, first - timedelta(1)) for o in orders) else "I have no orders from"
        return paper.said(f"{none} the {span} before, so there is nothing to compare with.", f"{begun}{'In it' if fresh else f'This {span}'} {count(new[1], 'order')} came in, worth {money(new[0])}.")
    change = lambda a, b: "the same" if a == b else "new" if not b else f"{abs(round(100 * (a - b) / b))}% {'more' if a > b else 'less'}"  # noqa: E731
    by = total([*((o["customer"], o["total"]) for o in orders if within(o["day"], first, end)), *((o["customer"], -o["total"]) for o in orders if within(o["day"], old, until))])
    who, most = max(by.items(), key=lambda x: x[1] if new[0] >= was[0] else -x[1])
    say = f"{begun}Customers ordered {money(new[0])} {'in it' if fresh else f'this {span}'}, " + (f"{change(new[0], was[0])} than before." if new[0] != was[0] else "the same as before.")
    drives = f"{who} makes the largest difference, {money(abs(most))} {'more' if most > 0 else 'less'}." if most else ""
    rows = [("", f"From {first:%b} {first.day}", f"From {old:%b} {old.day}" + (f", {old.year}" if old.year != first.year else ""), "Change")]
    rows += [(k, write(a), write(b), change(a, b)) for k, a, b, write in zip(("Ordered", "Orders", "Invoiced", "Paid", "New customers"), new, was, (money, str, money, money, str))]
    how = f"Two full {span}s." if fresh else f"Both are counted over {count(min(long, (until - old).days) + 1, 'day')}, so neither looks better for having had more time."
    return paper.said(say, drives, rows, how)


# Slides
def slides(desk, rest):
    kind = next(((k, title) for k, words, title in paper.ABOUT if re.search(words, rest)), None) or (("company", "The company at a glance") if re.search(r"\bquarter\b", rest) or not rest else None)
    if not kind:
        return None
    read, money = office.reader(desk), office.money(desk)
    parts = [p for p in paper.sections(desk, kind[0], read, money) if p["say"]]
    if kind[0] in ("sales", "company") and (found := series(desk, "sales")) and found[1]:
        name, rows, write = found
        parts.insert(0, {"head": name, "say": tells(name, rows, write), "rows": [(k, write(n), n) for k, n in rows], "how": "Cancelled orders are left out, and tax too.", "bars": True})
    if not parts:
        return paper.said("There is nothing in the records yet to put on slides.", "A list of your orders or invoices is enough. Drop it here.")
    return handed(desk, f"Your slides are ready, {len(parts) + 1} of them. {parts[0]['say']}", f"{kind[1]}, {date.today():%Y-%m-%d}.pptx", deck(kind[1], desk.ready()["name"], parts), "application/vnd.openxmlformats-officedocument.presentationml.presentation", "Save the slides", paper.words(parts),
                  "Each slide says one thing in its title, so you can read only those.", [(p["head"], p["say"]) for p in parts])


INCH = 914400
MAINS = f'xmlns:a="{OPEN}/drawingml/2006/main" xmlns:r="{REL}" xmlns:p="{OPEN}/presentationml/2006/main"'
TREE = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'


def shape(n, x, y, w, h, words="", size=14, bold=False, ink="0E1830", fill=None, right=False):
    """One box on a slide, in inches."""
    paint = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
    line = f'<a:p><a:pPr algn="{"r" if right else "l"}"/><a:r><a:rPr lang="en-US" sz="{size * 100}" b="{int(bold)}"><a:solidFill><a:srgbClr val="{ink}"/></a:solidFill></a:rPr><a:t>{clean(words)}</a:t></a:r></a:p>' if words else '<a:p><a:endParaRPr lang="en-US"/></a:p>'
    return f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="Box {n}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{int(x * INCH)}" y="{int(y * INCH)}"/><a:ext cx="{int(w * INCH)}" cy="{int(h * INCH)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{paint}<a:ln><a:noFill/></a:ln></p:spPr>' \
           f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{"t" if size > 20 else "ctr"}"/><a:lstStyle/>{line}</p:txBody></p:sp>'


def slide(boxes):
    return f'<p:sld {MAINS}><p:cSld><p:spTree>{TREE}{"".join(shape(n, *b[0], **b[1]) for n, b in enumerate(boxes, 2))}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'


def drawn(p):
    """The boxes of one slide: its one sentence as the title, then bars or a short table, and where the figures come from."""
    rows, room = [[str(c) for c in (r if isinstance(r, (tuple, list)) else (r,))] for r in p["rows"]], 11.93
    head = next(iter(paper.cut(p["say"], 28, 1e9)), p["say"])
    first = re.split(r"(?<=[.!?]) (?=[A-Z0-9$€£])", head)
    out = [((.7, .6, room, 1.3, first[0]), {"size": 28, "bold": True})]
    if len(first) > 1:
        out.append(((.7, 1.85, room, .45, " ".join(first[1:])[:170]), {"size": 14, "ink": "5C574A"}))
    if p.get("bars"):
        top, step = max(r[2] for r in p["rows"]), min(.5, 4.3 / len(rows))
        for i, r in enumerate(p["rows"]):
            y = 2.45 + i * step
            out += [((.7, y, 2.7, step * .8, r[0]), {}), ((3.5, y + step * .14, max(.03, 6.6 * r[2] / top), step * .52), {"fill": "E2A430"}), ((10.3, y, 2.33, step * .8, r[1]), {"right": True})]
    elif rows:
        many, shown = max(map(len, rows)), rows[:9]
        named = many > 2 and len(rows) > 1 and not any(re.search(r"\d", c) for c in rows[0])
        lefts = [.7 + (room if many == 1 else room * .36) * bool(i) + (room * .64 / max(1, many - 1)) * max(0, i - 1) for i in range(many)]
        for n, r in enumerate(shown):
            for i, c in enumerate(r):
                wide = room if len(r) == 1 else room * .35 if i == 0 else room * .64 / (many - 1) - .1
                out.append(((lefts[i], 2.45 + n * .46, wide, .4, paper.shorter(c, 14, wide * 72)), {"bold": named and n == 0, "ink": "5C574A" if named and n == 0 else "0E1830", "right": i > 0 and (i == many - 1 or all(paper.amount(x[i]) is not None for x in shown[named:] if len(x) > i))}))
    if p["how"]:
        out.append(((.7, 6.85, room, .35, p["how"][:200]), {"size": 11, "ink": "5C574A"}))
    return out


def deck(title, company, parts):
    """A .pptx of wide slides, white with one color, which every program for slides opens."""
    now = date.today()
    pages = [slide([((.7, 2.7, 11.9, 1.2, title), {"size": 44, "bold": True}), ((.7, 3.95, 11.9, .5, f"{company}, {now:%B} {now.day}, {now.year}"), {"size": 20, "ink": "5C574A"}), ((.7, 2.35, 1.2, .06), {"fill": "E2A430"})]), *(slide(drawn(p)) for p in parts)]
    blank = f'<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{TREE}</p:spTree></p:cSld>'
    colors = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in (("dk1", "0E1830"), ("lt1", "FFFFFF"), ("dk2", "5C574A"), ("lt2", "F3F1EA"), ("accent1", "E2A430"), ("accent2", "B5822E"), ("accent3", "0E1830"), ("accent4", "8D8570"), ("accent5", "FFC45C"), ("accent6", "5C574A"), ("hlink", "8A5A00"), ("folHlink", "8A5A00")))
    font = '<a:latin typeface="Helvetica Neue"/><a:ea typeface=""/><a:cs typeface=""/>'
    flat, edge, none = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3, '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>' * 3, "<a:effectStyle><a:effectLst/></a:effectStyle>" * 3
    files = {
        "[Content_Types].xml": types(("/ppt/presentation.xml", "presentationml.presentation.main"), ("/ppt/slideMasters/slideMaster1.xml", "presentationml.slideMaster"), ("/ppt/slideLayouts/slideLayout1.xml", "presentationml.slideLayout"), ("/ppt/theme/theme1.xml", "theme"), *((f"/ppt/slides/slide{i}.xml", "presentationml.slide") for i in range(1, len(pages) + 1))),
        "_rels/.rels": rels(("officeDocument", "ppt/presentation.xml")),
        "ppt/_rels/presentation.xml.rels": rels(("slideMaster", "slideMasters/slideMaster1.xml"), *(("slide", f"slides/slide{i}.xml") for i in range(1, len(pages) + 1))),
        "ppt/presentation.xml": f'<p:presentation {MAINS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>' + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 1}"/>' for i in range(1, len(pages) + 1)) + '</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/slideMasters/slideMaster1.xml": f'<p:sldMaster {MAINS}>{blank}<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml")),
        "ppt/slideLayouts/slideLayout1.xml": f'<p:sldLayout {MAINS} type="blank"><p:cSld name="Blank"><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>',
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(("slideMaster", "../slideMasters/slideMaster1.xml")),
        "ppt/theme/theme1.xml": f'<a:theme xmlns:a="{OPEN}/drawingml/2006/main" name="Mello"><a:themeElements><a:clrScheme name="Mello">{colors}</a:clrScheme><a:fontScheme name="Mello"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme><a:fmtScheme name="Mello"><a:fillStyleLst>{flat}</a:fillStyleLst><a:lnStyleLst>{edge}</a:lnStyleLst><a:effectStyleLst>{none}</a:effectStyleLst><a:bgFillStyleLst>{flat}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>',
    }
    for i, words in enumerate(pages, 1):
        files |= {f"ppt/slides/slide{i}.xml": words, f"ppt/slides/_rels/slide{i}.xml.rels": rels(("slideLayout", "../slideLayouts/slideLayout1.xml"))}
    return packed(files)
