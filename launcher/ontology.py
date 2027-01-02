"""What a company has and how it connects: the things, the links between them, and what may be done to each.

There is one description, and everything reads it. The office lays its drawers out by it, the assistant finds its way with it, and the panel
in the browser looks up what somebody selected on a page. What can be done to a thing now is in pointing.py, and the Rattle kernel decides
each of those actions. No model is needed for any of it.
"""

from collections import namedtuple
from datetime import date
import re

from .pointing import KINDS

# How a kind is called, what a model has to read to answer about it, and the words that people use when they mean it.
Thing = namedtuple("Thing", "many reads words")
THINGS = {
    "customer": Thing("Customers", ("customers",), r"customers?|clients?|patients?|contacts?|buyers?|accounts?"),
    "order": Thing("Orders", ("orders",), r"(?<!work )(?<!purchase )orders?|ship(?:s|ped|ping|ment|ments)?|sold|sales?|go(?:es)? out|leave the building|quotes?"),
    "invoice": Thing("Invoices", ("invoices",), r"invoic\w*|bills?|owes?|owed|paid|unpaid|pays?|payments?|overdue|money|cash|revenue|turnover|profit|comes? in (?:this|next)|income|(?:we|company) (?:earn|make|lose)\w*|making a|margins?|balance|budget|costs? us"),
    "product": Thing("Products", ("products",), r"products?|in stock|stock|inventory|sells?(?: out)?|items?|shelf|shelves|warehouse|run(?:ning)? out|out of|minimum"),
    "material": Thing("Materials", ("materials",), r"materials?|parts?|running (?:low|out)|raw"),
    "machine": Thing("Machines", ("machines", "stops", "steps", "runs", "shifts", "closed"), r"machines?|downtime|stop(?:s|ped|ping)|broken?|breaks?|down|maintenance|lathes?|mills?|presses|runs? on|busy|idle|shop floor|shifts?|operators?"),
    "job": Thing("Work orders", ("work_orders", "faults", "measures", "runs"), r"work orders?|produc(?:e|es|ing|tion)|scrap|faults?|quality|yield|on the floor|pieces|(?:did|do|can|are|will) (?:we|you|they) mak(?:e|ing)|being made"),
    "supplier": Thing("Suppliers", ("suppliers",), r"suppliers?|vendors?|suppl(?:y|ies|ied)|who can (?:deliver|make|sell)|lead times?"),
    "purchase": Thing("Purchase orders", ("purchases", "trace_delivery", "planning"), r"purchas\w+|should we (?:order|buy)|(?:order|buy) next|reorder\w*|arriv\w+|deliver\w+|on its way|po|(?:did|do) we buy|bought"),
    "person": Thing("People", (), r"employees?|staff|people work|headcount|hired|colleagues?|who works"),
    "leave": Thing("Leave", (), r"vacations?|pto|sick|time off|days? off|on leave|leave requests?|(?:is|are|be|who's) (?:off|away|out|absent)|absen\w+"),
    "payroll": Thing("Payroll", (), r"payroll|pay ?days?|pay ?slips?|pay ?checks?|salar\w+|wages?|overtime|earns?|get paid|make an hour"),
    "holiday": Thing("Holidays", (), r"holidays?|(?:are|is|be) (?:we|it|the office) (?:closed|open)|new year\S*|thanksgiving|christmas|labor day|memorial day|juneteenth|presidents\S* day|veterans day|columbus day|independence day"),
    "documents": Thing("Documents", (), r"documents?|contracts?|files?|pdfs?|polic(?:y|ies)|manuals?|letters?|warrant(?:y|ies)|certificates?|agreements?|lease|handbook|nda|say about|written down"),
}
PAGES = {
    "pages:rules": r"(?:may|can|could|allowed?|let|stop|forbid\w*|did|is) (?:an? |any |the |all )?ais?|ai (?:do|try|tried|allowed|may)|permissions?|allowed|rules for|attack\w*|kernel|gate|secure|security|denied|refused|blocked|(?:ai|bot|agent)s? (?:see|read|open|touch)\w*",
    "pages:agents": r"agents?|bots?|chatbots?|workflows?|automat\w+|databases?|build (?:me|us|an?)|apps?",
    "pages:models": r"(?:ai |own |local |language |which |a |the |new |better |faster |cheaper |bigger |smaller )models?|gpus?|upload my|tokens?|fine-?tun\w+",
    "pages:figures": r"trends?|forecasts?|spreadsheets?|csv|import\w*|statistic\w*|significan\w+|sample sizes?|a/b tests?|charts?|own tables?|figures by|week by week|month by month|correlat\w+|outliers?",
    "pages:records": r"back(?:ed)? ?ups?|restor\w+|copy|copies|who changed|(?:somebody|someone|anybody|anyone|who) (?:has |have )?(?:chang|edit|delet|alter)\w*|change log|changed the records|undo",
}
OPEN = {"order": lambda r: r["status"] == "open", "invoice": lambda r: r["status"] != "paid", "purchase": lambda r: r["status"] == "open", "job": lambda r: not r["finished"]}


def near(day, today=None):
    """A day in words, such as "Friday, January 8"."""
    d, today = date.fromisoformat(day[:10]), today or date.today()
    away = {0: "today", 1: "tomorrow", -1: "yesterday"}.get((d - today).days)
    return away or f"on {d:%A}, {d:%B} {d.day}" + (f", {d.year}" if d.year != today.year else "")


def called(kind, r):
    name = KINDS[kind][1].format(**r)
    return name[:1].upper() + name[1:]


def one(kind, id_, read):
    if kind not in KINDS or type(id_) is not int:
        raise ValueError("That isn't something this company has.")
    found = next((r for r in read(KINDS[kind][0]) if r["id"] == id_), None)
    if not found:
        raise ValueError("That record is gone.")
    return found


def around(kind, id_, read, most=8):
    """Everything that one thing is connected to: [(how, kind, record)]. `read(list)` gives the records of a list."""
    r, out = one(kind, id_, read), []

    def add(how, other, test):
        found = [x for x in read(KINDS[other][0]) if test(x)]
        still = OPEN.get(other)
        out.extend((how, other, x) for x in (sorted(found, key=lambda x: not still(x)) if still else found)[:most])

    lines = lambda x, key: {line[key] for line in x["lines"]}  # noqa: E731
    if kind == "customer":
        add("Ordered", "order", lambda x: x["customer"] == r["name"])
        add("Has to pay", "invoice", lambda x: x["customer"] == r["name"] and x["status"] != "paid")
    elif kind == "order":
        add("Ordered by", "customer", lambda x: x["name"] == r["customer"])
        add("Billed with", "invoice", lambda x: x["id"] == r["invoice"])
        add("What is on it", "product", lambda x: x["name"] in lines(r, "product"))
    elif kind == "invoice":
        add("Goes to", "customer", lambda x: x["name"] == r["customer"])
        add("For", "order", lambda x: x["id"] == r["order"])
    elif kind == "product":
        add("Waited for by", "order", lambda x: x["status"] == "open" and r["name"] in lines(x, "product"))
        add("Being made in", "job", lambda x: x["product"] == r["name"] and not x["finished"])
        add("Made from", "material", lambda x: r["name"] in {g["product"] for g in x["goes_into"]})
    elif kind == "material":
        add("On its way with", "purchase", lambda x: x["status"] == "open" and r["name"] in lines(x, "material"))
        add("Goes into", "product", lambda x: x["name"] in {g["product"] for g in r["goes_into"]})
    elif kind == "machine":
        add("Working on", "job", lambda x: r["job"] and x["id"] == r["job"]["id"])
    elif kind == "job":
        add("Makes", "product", lambda x: x["name"] == r["product"])
        add("On", "machine", lambda x: x["name"] == r["machine"])
    elif kind == "supplier":
        add("Has to deliver", "purchase", lambda x: x["supplier"] == r["name"] and x["status"] == "open")
    elif kind == "purchase":
        add("Comes from", "supplier", lambda x: x["name"] == r["supplier"])
        add("Brings", "material", lambda x: x["name"] in lines(r, "material"))
    return out


NUMBERED = (("purchase", r"purchase orders?|po"), ("job", r"work orders?|wo"), ("invoice", r"invoices?|inv|bills?"), ("order", r"(?:sales )?orders?|so"))


def look(text, read, most=12):
    """The company's own things in any text, such as a paragraph of an email: [(kind, record)], in the order in which they are named."""
    if not isinstance(text, str) or len(text) > 20000:
        raise ValueError("Select less text.")
    said, found, taken = " ".join(text.split()).casefold(), {}, []

    def take(at, end, kind, r):
        if not any(a < end and at < b for a, b in taken):
            taken.append((at, end))
            found.setdefault((kind, r["id"]), (at, kind, r))

    for kind, words in NUMBERED:
        for m in re.finditer(rf"(?<!\w)(?:{words})(?: no\.?| number| nr\.?)?[ #:-]*(\d{{1,9}})(?!\w)", said):
            if r := next((x for x in read(KINDS[kind][0]) if x["id"] == int(m[1])), None):
                take(m.start(), m.end(), kind, r)
    names = [(r["name"].casefold(), kind, r) for kind in ("customer", "supplier", "product", "material", "machine") for r in read(KINDS[kind][0])]
    for name, kind, r in sorted(names, key=lambda n: -len(n[0])):  # A longer name goes before one that is a part of it.
        for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", said) if len(name) > 2 and name in said else ():
            take(m.start(), m.end(), kind, r)
    if not found and (m := re.fullmatch(r"#?(\d{1,9})", said)):  # Only a number. It can be any paper that has one.
        for kind, _ in NUMBERED:
            if r := next((x for x in read(KINDS[kind][0]) if x["id"] == int(m[1])), None):
                found[kind, r["id"]] = (0, kind, r)
    return [(kind, r) for _, kind, r in sorted(found.values(), key=lambda f: f[0])][:most]


def about(text, read):
    """How much a question is about each kind of thing. What it asks for counts more than whom it names."""
    said = " ".join(str(text).casefold().split())
    score = {kind: 3 * len(re.findall(rf"(?<!\w)(?:{t.words})(?!\w)", said)) for kind, t in THINGS.items()}
    for page, words in PAGES.items():  # Whoever says what they want built, checked or restored means that, and not the thing it is for.
        if re.search(rf"(?<!\w)(?:{words})(?!\w)", said):
            score[page] = 9
    if score["product"] == 0 and not any(score.values()) and "price" in said:
        score["product"] = 3
    if score["customer"] < 3 and re.search(r"(?<!\w)bought(?!\w)", said) and any(k == "customer" for k, _ in look(said[:2000], read)):
        score["order"], score["purchase"] = 6, 0  # A customer who bought something is about sales.
    if re.search(r"(?<!\w)we (?:earn|make|made)(?!\w)", said):
        score["payroll"] = 0
        if score["invoice"] >= 6:
            score["job"] = 0
    score["order"] -= 3 * len(re.findall(r"should we order|order next", said))  # Those are about buying.
    for kind, _ in look(said[:2000], read):
        score[kind] += 2
    return {k: v for k, v in score.items() if v > 0}
