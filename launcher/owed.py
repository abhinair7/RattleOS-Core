"""Who owes money, when the records hold no invoices: read from the list or the database that the person brought.

The first reading says what is late. The next question is about the same invoices, so it is answered from them. While the records
are only the sample, what the person brought stands before it.
"""

from collections import Counter
from contextlib import closing
import csv
from datetime import date, timedelta
import io
import re

from apps import business

from . import bring, given, office, talk, theirs
from .ads import number
from .bases import ask

SHOWN = 6
SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥"}
# The words of a column's name. "AmountDue", "amount_due" and "Amount Due" are the same.
WHO = re.compile(r"\b(?:customer|client|debtor|patient|tenant|contact|account|company|member|party)\b|^name$")
NOT_WHO = re.compile(r"\b(?:id|no|number|code|email|mail|phone|address|type)\b")
OURS = re.compile(r"\b(?:supplier|vendor|payee)\b")  # Then we are the ones who owe.
PAYABLE = re.compile(r"(?i)suppliers?|vendors?|payables?|\ba/p\b|unpaid bills|we[ _-]?owe|to[ _-]?pay")
RECEIVABLE = re.compile(r"(?i)invoice|receivable|debtor|\ba/r\b|owed|ag[e]?ing")
PENDING = re.compile(r"\bpending\b")  # As Indian accounting programs call what is still owed.
REPORT = {"current", "balance", "open balance", "total", "due date", "num"}  # Columns by which a report of an accounting program is known.
AGE_OF = re.compile(r"(?i)\s*(?:(\d+)\s*(?:-|–|to)\s*\d+|(?:over\s+)?(\d+)\s*(?:\+|and over|and older)|over\s+(\d+))(?:\s*days)?\s*")
ABOUT_INVOICES = re.compile(r"\b(?:inv|invoice\w*|balance|outstanding|paid|receivable)\b|\bamount due\b")
MONEY = re.compile(r"\b(?:amount|amt|total|balance|outstanding|pending|due|owed|open|unpaid|remaining|value|sum|gross)\b")
NOT_MONEY = re.compile(r"\b(?:days?|age|ag[e]?ing|tax|vat|discount|limit|terms)\b")
PAID = re.compile(r"\b(?:paid|payments?|received)\b")
NUMBERED = re.compile(r"\b(?:inv|invoice|num|number|no|ref|reference|doc|document|bill)\b")
ISSUED = re.compile(r"\b(?:invoice date|date|issued|invoiced|created)\b")
EMAIL = re.compile(r"\be ?mail\b")
NEVER_OWED = re.compile(r"(?i)\b(?:draft|void(?:ed)?|deleted|cancel(?:l?ed)?|written off)\b")

# What is asked. The text has no punctuation by now.
LEAD = r"(?:(?:ok|okay|so|and|now|please|can you|could you|tell me|show me) )*"
TAIL = r"(?: (?:right now|now|today|please|at the moment))*"
ALL = re.compile(LEAD + r"(?:who (?:still )?owes(?: (?:us|me))?(?: (?:money|the most|most))*|who (?:hasnt|has not|havent|have not) paid(?: us)?(?: yet)?|"
                 r"who is (?:late|overdue|behind)(?: (?:on|with) (?:payments?|paying))?|(?:what|which invoices|which ones|what invoices) (?:is|are) (?:overdue|late|unpaid|outstanding)|"
                 r"(?:how much|what) (?:are we|am i) owed|how much (?:money )?(?:is|are) (?:overdue|outstanding|unpaid|owed(?: to us)?)|(?:how much (?:money )?|what )do (?:customers|people|they) owe(?: us)?|"
                 r"(?:overdue|unpaid|open) invoices|(?:what is |whats )?(?:our |the )?(?:total )?(?:outstanding|receivables)(?: total| amount)?|(?:what is |whats )?(?:our |the )?total (?:overdue|owed))" + TAIL)
CHASING = re.compile(LEAD + r"(?:who(?:m)? (?:should|do|shall|must) (?:i|we) (?:chase|call|remind|go after)(?: first)?|who to chase(?: first)?)" + TAIL)
OLDER = re.compile(LEAD + r"(?:how much|what|who|which invoices|anything|anyone)(?: money)?(?: (?:is|are))?(?: owed)? (?:over|more than|older than) (?P<days>\d{1,4}) days(?: (?:old|late|overdue))?" + TAIL)
THEM = {"them", "those", "these", "all of them"}
ONE = (re.compile(LEAD + r"(?:how much|what) (?:does|do|did) (?P<rest>.+?) (?:still )?owe(?: (?:us|me))?" + TAIL),
       re.compile(LEAD + r"does (?P<rest>.+?) (?:still )?owe (?:us|me)(?: (?:money|anything))?" + TAIL))


def words(name):
    return re.sub(r"[^\w ]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name)).replace("_", " ")).casefold().strip()


def money_in(desk, code):
    """How an amount in cents is said: in the currency that the list names, or else in the company's."""
    if not code:
        return office.money(desk)
    mark = SYMBOLS.get(code, code if len(code) == 1 else f"{code} ")
    return lambda cents: f"{mark}{cents / 100:,.2f}".replace(".00", "")


class Books:
    """Invoices that are still open, by customer. `open` and `late` are cents; `of` gives one customer's bills in the shape of the records.
    `older(days)` is what each is later than that with. `dated` says whether anything tells what is late, and `odd` is a day that reads two ways.
    `better` says that reading it as any list would get the sums wrong, so these are shown from the start."""

    def __init__(self, source, money, how, notes, open_, late, of, older, total=None, overdue=None, dated=True, odd=None, better=False):
        self.source, self.money, self.how, self.notes, self.open, self.late, self.of = source, money, how, notes, open_, late, of
        self.older, self.dated, self.odd, self.better = older, dated, odd, better
        self.total = sum(open_.values()) if total is None else total
        self.overdue = sum(late.values()) if overdue is None else overdue


def flat(title, text):
    """A report of an accounting program may leave the first column without a name, and name each customer once, above their
    invoices. Here that column says who it is, and every row names its own."""
    first = text.split("\n")[:20]
    mark = max("\t;,|", key=lambda m: sum(x.count(m) for x in first))
    head, *rows = list(csv.reader(io.StringIO(text), delimiter=mark)) or [[""]]
    if not head or head[0].strip() or not REPORT & {words(h) for h in head} or not (PAYABLE.search(title) or RECEIVABLE.search(title)):
        return text
    rows = [[*r, *[""] * (len(head) - len(r))] for r in rows if any(c.strip() for c in r)]
    if any(r[0].strip() and not any(c.strip() for c in r[1:]) for r in rows):
        name, out = "", []
        for r in rows:
            if r[0].strip() and not any(c.strip() for c in r[1:]):
                name = r[0].strip()
            elif not r[0].strip():  # Any other row that starts with words adds up the ones above.
                out.append([name, *r[1:]])
        rows = out
    made = io.StringIO()
    csv.writer(made, lineterminator="\n").writerows([["Supplier" if PAYABLE.search(title) else "Customer", *head[1:]], *rows])
    return made.getvalue()


def by_age(desk, name, head, rows):
    """An ageing summary has what each customer owes by age, and not the invoices."""
    from_ = {i: int(next(x for x in m.groups() if x)) for i, h in enumerate(head) if (m := AGE_OF.fullmatch(h))}
    current = next((i for i, h in enumerate(head) if words(h) in ("current", "not due", "not yet due")), None)
    if current is None or len(from_) < 2:
        return None
    open_, late, ages, signs = Counter(), Counter(), {}, set()
    for r in rows:
        who = " ".join(r[0].split())
        if not who or given.TOTAL.fullmatch(who):
            continue
        signs |= {m[0] for i in (current, *from_) if (m := re.search(r"[$€£₹¥]", r[i]))}
        aged = {i: round((number(r[i]) or 0) * 100) for i in from_}
        open_[who] += sum(aged.values()) + round((number(r[current]) or 0) * 100)
        late[who] += sum(aged.values())
        ages[who] = aged
    open_, late = {c: v for c, v in open_.items() if v}, {c: v for c, v in late.items() if v > 0}
    older = lambda days: {c: v for c, aged in ages.items() if (v := sum(x for i, x in aged.items() if from_[i] > days))}  # noqa: E731
    notes = ["This report has totals by age, not the invoices."]
    code = next((c for c, s in SYMBOLS.items() if s in signs), "") if len(signs) == 1 else ""
    return Books(name, money_in(desk, code), f"From {name}. Everything after “{head[current]}” counts as overdue.", notes, open_, late, lambda c: [], older, better=True)


def from_rows(desk, name, head, rows, first=None, usual="month", due_head=None, title=""):
    """The books in a list, or None if it isn't a list of money that customers owe."""
    names = [words(h) for h in head]
    about = f"{title} {name}"
    if PAYABLE.search(about) or any(OURS.search(n) for n in names) or not (RECEIVABLE.search(about) or any(ABOUT_INVOICES.search(n) for n in names)):
        return None
    if summed := by_age(desk, name, head, rows):
        return summed
    rows = [r for r in rows if not any(given.TOTAL.fullmatch(c.strip()) for c in r[:4] if c.strip())]
    filled = [[r[i] for r in rows if r[i].strip()] for i in range(len(head))]
    days = [bool(c) and given.dated(c) for c in filled]
    counted = [bool(c) and not days[i] and sum(number(x) is not None and not re.search(r"[A-Za-z]{4}", x) for x in c) * 2 > len(c) for i, c in enumerate(filled)]
    first_ = lambda test: next((i for i, n in enumerate(names) if test(i, n)), None)  # noqa: E731
    who = first_(lambda i, n: WHO.search(n) and not NOT_WHO.search(n) and not counted[i] and not days[i])
    amounts = [i for i, n in enumerate(names) if counted[i] and MONEY.search(n) and not NOT_MONEY.search(n) and (not PAID.search(n) or "unpaid" in n) and i != who]
    balance = next((i for i in amounts if given.OWED.search(names[i]) or PENDING.search(names[i])), None)
    amount = balance if balance is not None else next(iter(amounts), None)
    if who is None or amount is None:
        return None
    part = first_(lambda i, n: balance is None and counted[i] and PAID.search(n) and "unpaid" not in n and i != amount)
    due = head.index(due_head) if due_head in head else first_(lambda i, n: days[i] and re.search(r"\bdue\b|\bdeadline\b|\bpay by\b", n))
    flags = [i for i, n in enumerate(names) if i != part and re.fullmatch(given.HEADS["over"], n)]
    states = [i for i, n in enumerate(names) if re.fullmatch(given.HEADS["state"], n)]
    ref = first_(lambda i, n: NUMBERED.search(n) and not days[i] and i not in (who, amount) and not PAID.search(n) and not re.search(r"\b(?:type|total|amount|status)\b", n))
    issued = first_(lambda i, n: days[i] and i != due and ISSUED.search(n))
    mail = first_(lambda i, n: EMAIL.search(n))
    coin = first_(lambda i, n: given.CURRENCY.search(n))
    signs = {m[0] for r in rows if (m := re.search(r"[$€£₹¥]", r[amount]))}
    code = {r[coin].strip().upper() for r in rows if r[coin].strip()} if coin is not None else set()
    code |= {c for c in SYMBOLS if c.casefold() in names[amount].split()}
    codes = {next((c for c, s in SYMBOLS.items() if s == x), x) for x in signs} | code
    how_ = given.order([r[due] for r in rows]) if due is not None else None
    way = how_ or first or usual
    today = date.today()

    bills, seen, twice, nobody, unsure, odd = [], set(), [], 0, None, None
    for r in rows:
        if any(r[i].strip().casefold() not in given.NO for i in flags) or any(NEVER_OWED.search(r[i]) or given.DONE.search(r[i]) and not given.STILL.search(r[i]) for i in states):
            continue
        value = number(r[amount])
        if value is None:
            continue
        cents = round(value * 100) - (round((number(r[part]) or 0) * 100) if part is not None else 0)
        if not cents:
            continue
        customer = " ".join(r[who].split())
        if not customer:
            nobody += 1
            continue
        by = given.day(r[due], way) if due is not None else None
        bill = r[ref].strip() if ref is not None else ""
        key = (customer.casefold(), bill, by, cents) if bill else tuple(r)
        if key in seen:
            twice.append(bill or customer)
            continue
        seen.add(key)
        if unsure is None and due is not None and how_ is None and not first and (a := given.day(r[due], "month")) and (b := given.day(r[due], "day")) and a != b:
            unsure = f"I read {r[due].strip()} as {by:%B} {by.day}. The list doesn’t say whether the day or the month comes first."
            other = a if by != a else b
            odd = {"text": r[due].strip(), "is": f"{by:%B} {by.day}", "or": f"{other:%B} {other.day}", "first": "day" if way == "month" else "month"}
        made = given.day(r[issued], way) if issued is not None else None
        bills.append({"id": bill, "customer": customer, "contact": "", "email": r[mail].strip() if mail is not None else "", "day": made and made.isoformat(),
                      "due": by and by.isoformat(), "total": cents, "status": "overdue" if by and by < today and cents > 0 else "due"})
    notes = []
    if twice:
        notes.append(f"{'Invoice ' if ref is not None else ''}{twice[0]} stands there twice, so I counted it once." if len(twice) == 1 else f"{len(twice)} rows stand there twice, so I counted them once.")
    if unsure:
        notes.append(unsure)
    if nobody:
        notes.append(f"{given.many(nobody, 'open row')} {'has' if nobody == 1 else 'have'} no customer and {'isn’t' if nobody == 1 else 'aren’t'} in this.")
    if due is None:
        notes.append("No column says when they are due, so I can’t say what is late.")
    if not flags and not states and balance is None and part is None:
        notes.append("No column says what is paid already, so all of them count as open.")
    open_, late, of = Counter(), Counter(), {}
    for b in bills:
        open_[b["customer"]] += b["total"]
        of.setdefault(b["customer"], []).append(b)
        if b["status"] == "overdue":
            late[b["customer"]] += b["total"]
    if len(codes) > 1:
        notes, open_, late = ["The amounts are in more than one currency, so I didn’t add them up."], Counter(), Counter()
    how = f"From {name}. I took “{head[amount]}” as the amount" + (f" and “{head[due]}” as the day it is due." if due is not None else ".")
    def older(days):
        past = (today - timedelta(days)).isoformat()
        return {c: v for c, all_ in of.items() if (v := sum(b["total"] for b in all_ if b["due"] and b["due"] < past and b["total"] > 0))}

    return Books(name, money_in(desk, next(iter(codes), "") if len(codes) == 1 else ""), how, notes, dict(open_), dict(late), lambda c: of.get(c, []), older, dated=due is not None, odd=odd, better=bool(twice) or part is not None)


def from_database(desk, place, picked="", schema=""):
    """The books in a connected database. The database does the adding up, so the totals hold for any number of rows."""
    tables = theirs.said(desk, place, {"tables": True})["tables"]
    likely = sorted((t for t in tables if RECEIVABLE.search(t["table"]) and not PAYABLE.search(t["table"]) and not re.search(r"(?i)line|item", t["table"])),
                    key=lambda t: (t["table"] != picked or t["schema"] != schema, "invoice" not in t["table"].casefold()))
    for t in likely:
        table = theirs.Table(desk, place, t["schema"], t["table"])
        names = {c["name"]: words(c["name"]) for c in table.columns}
        kinds = table.kinds
        first_ = lambda test: next((h for h, n in names.items() if test(h, n)), None)  # noqa: E731
        dated_ = lambda h: kinds[h] in ("day", "time")  # noqa: E731
        due = first_(lambda h, n: dated_(h) and re.search(r"\bdue\b|\bdeadline\b|\bpay by\b", n))
        amounts = [h for h, n in names.items() if kinds[h] == "number" and MONEY.search(n) and not NOT_MONEY.search(n) and (not PAID.search(n) or "unpaid" in n)]
        balance = next((h for h in amounts if given.OWED.search(names[h])), None)
        amount = balance or next(iter(amounts), None)
        direct = first_(lambda h, n: kinds[h] == "text" and WHO.search(n) and not NOT_WHO.search(n))
        key = None if direct else first_(lambda h, n: re.fullmatch(r"(?:customer|client|account|debtor|company|contact)(?: ?(?:id|no|number|code))?", n))
        others = None
        if key:
            stem = names[key].split()[0]
            if found := next((o for o in tables if o["table"].casefold() in (stem, f"{stem}s", f"{stem[:-1]}ies")), None):
                others = theirs.Table(desk, place, found["schema"], found["table"])
        if not (due and amount and (direct or others)) or any(OURS.search(n) for n in names.values()):
            continue
        of_other = lambda test: next((c["name"] for c in others.columns if test(words(c["name"]))), None)  # noqa: E731
        ident = others and (of_other(lambda n: n == "id") or of_other(lambda n: n.endswith(" id")))
        called = others and of_other(lambda n: WHO.search(n) and not NOT_WHO.search(n) or n.endswith(" name"))
        mail = of_other(lambda n: EMAIL.search(n)) if others else first_(lambda h, n: EMAIL.search(n))
        if others and not (ident and called):
            continue
        where = [[h, "blank"] for h, n in names.items() if re.fullmatch(given.HEADS["over"], n) and kinds[h] in ("day", "time", "text")]
        where += [[h, "not", ["1", "true"]] for h, n in names.items() if n in ("paid", "is paid") and kinds[h] == "yes"]
        if state := first_(lambda h, n: kinds[h] == "text" and re.fullmatch(given.HEADS["state"], n)):
            done = [s for s, *_ in table.ask({"by": state, "top": 100})[0] if s and (NEVER_OWED.search(s) or given.DONE.search(s) and not given.STILL.search(s))]
            where += [[state, "not", done]] if done else []
        if balance:
            where.append([balance, "not", ["0"]])
        coin = first_(lambda h, n: given.CURRENCY.search(n))
        codes = {str(s).upper() for s, *_ in table.ask({"by": coin, "top": 10})[0] if s} if coin else set()
        small = 1 if re.search(r"\b(?:cents?|minor|pence)\b", names[amount]) else 100
        by, past = direct or key, [[due, "before", date.today().isoformat()]]
        all_, overdue, each, each_late = table.ask({"bad": [], "sum": amount, "where": where}, {"bad": past, "sum": amount, "where": where},
                                                   {"by": by, "bad": [], "sum": amount, "where": where}, {"by": by, "bad": past, "sum": amount, "where": where})
        keys = [k for k, *_ in (each_late + each) if k]
        keys, who, email = list(dict.fromkeys(keys))[:1000], {}, {}
        if others:
            for at in range(0, len(keys), 100):
                for got in others.ask({"cells": [ident, called, *([mail] if mail else [])], "where": [[ident, "is", keys[at:at + 100]]]})[0]:
                    who[got[0]], email[got[0]] = got[1], got[2] if mail else ""
        else:
            who = {k: k for k in keys}
        cents = lambda v: round(float(v or 0) * small)  # noqa: E731
        label = {k: who.get(k) or f"{names[by].split()[0].capitalize()} {k}" for k in keys}
        key_of = {v: k for k, v in label.items()}
        open_ = {label[k]: cents(total) for k, _, _, total in each if k in label and cents(total)}
        late = {label[k]: cents(total) for k, _, n, total in each_late if k in label and n and cents(total) > 0}
        ref = next((h for h, n in names.items() if n in ("number", "num", "no", "invoice no", "invoice number", "invoice num", "reference", "ref")), None) or next((h for h, n in names.items() if n in ("id", "invoice id")), None)
        made = first_(lambda h, n: dated_(h) and h != due and ISSUED.search(n))
        cells = [x for x in (ref, due, amount, made, None if others else mail) if x]
        today = date.today().isoformat()

        def of(customer, table=table, cells=cells, where=where, by=by, ref=ref, due=due, amount=amount, made=made, mail=mail, others=others, key_of=key_of, cents=cents, email=email):
            out = []
            for got in table.ask({"cells": cells, "where": [*where, [by, "is", [key_of[customer]]]], "order": due})[0]:
                one = dict(zip(cells, got))
                owed, on = cents(one[amount]), str(one[due] or "")[:10] or None
                out.append({"id": str(one[ref]) if ref else "", "customer": customer, "contact": "", "email": (email.get(key_of[customer]) if others else one.get(mail)) or "",
                            "day": str(one[made])[:10] if made and one[made] else None, "due": on, "total": owed, "status": "overdue" if on and on < today and owed > 0 else "due"})
            return out

        def older(days, table=table, by=by, due=due, amount=amount, where=where, label=label, cents=cents):
            past = [[due, "before", (date.today() - timedelta(days)).isoformat()]]
            return {label[k]: cents(total) for k, _, n, total in table.ask({"by": by, "bad": past, "sum": amount, "where": where})[0] if k in label and n and cents(total) > 0}

        source = f"{t['table']} in {theirs.where(place)}"
        notes = []
        if not balance and any(kinds[h] == "number" and PAID.search(n) for h, n in names.items()):
            notes.append("A column holds what was paid in part. I haven’t taken it off.")
        if len(codes) > 1:
            notes, open_, late, all_, overdue = ["The amounts are in more than one currency, so I didn’t add them up."], {}, {}, [], []
        how = f"From {source}. I took “{amount}” as the amount and “{due}” as the day it is due. The database did the adding up."
        return Books(source, money_in(desk, next(iter(codes), "") if len(codes) == 1 else ""), how, notes, open_, late, of, older,
                     cents(all_[0][3]) if all_ else 0, cents(overdue[0][3]) if overdue else 0)
    return None


def from_list(desk, one):
    seen = bring.read(ask, {"text": one["text"], **({"dates": one["dates"]} if one.get("dates") else {})})
    head, *rows = seen["raw"]
    return from_rows(desk, one["name"], head, rows, one.get("dates"), one.get("usual", "month"), one.get("due"), one.get("title", ""))


def books(desk, shared=False):
    """The newest thing that was brought and holds invoices: what was shown last, then what was kept. None if the records answer for themselves.
    Somebody whom IT let in gets only the company's own database, which was connected for all. A list that was dropped stays with who dropped it."""
    if not desk.ready():
        return None
    with closing(business.connect(desk.file)) as db:
        if db.execute("SELECT 1 FROM invoices LIMIT 1").fetchone() and not business.company(db)["sample"]:
            return None
    pins = [p for p in reversed(desk.pins.held()) if p.get("list") and (p.get("place") or not shared)]
    for one in ([desk.brought] if desk.brought and not shared else []) + pins:
        try:
            if one.get("place"):
                found = from_database(desk, theirs.known(one["place"]), one.get("table", ""), one.get("schema", ""))
            elif one.get("text"):
                found = from_list(desk, one)
            else:
                head, rows = given.held(desk, one)
                found = from_rows(desk, one["table"], head, rows, one.get("dates"), "month", one.get("due"))
        except (ValueError, RuntimeError, OSError):  # It is gone, or the database can't be reached. Then the next one.
            continue
        if found:
            return found
    return None


def asked(text):
    """(what, rest) of a question about money owed, or None."""
    s = talk.plain(text)
    if not s or len(s) > 300:
        return None
    if ALL.fullmatch(s):
        return "all", ""
    if CHASING.fullmatch(s):
        return "chase", ""
    if m := OLDER.fullmatch(s):
        return "older", m["days"]
    if m := next((m for p in ONE if (m := p.fullmatch(s))), None):
        return "one", m["rest"]
    if talk.OWING.match(s):
        return "letters", ""
    if m := talk.REMIND.match(s) or talk.CHASE.match(s):
        return "letter", m["rest"]
    return None


def everybody(held, today, chase=False):
    money = held.money
    if not held.open:
        return {"say": "I can’t give one total." if any("currency" in n for n in held.notes) else "Nothing is open.", "more": " ".join(held.notes), "rows": []}
    order = sorted(held.open, key=lambda c: (-held.late.get(c, 0), -held.open[c]))
    late = [c for c in order if held.late.get(c)]
    rows, oldest = [], {}
    for c in order[:SHOWN]:
        bills = held.of(c)
        days = [(today - date.fromisoformat(b["due"])).days for b in bills if b["status"] == "overdue"]
        coming = min((b["due"] for b in bills if b["due"] and b["status"] != "overdue"), default=None)
        oldest[c] = max(days, default=0)
        say = f"{money(held.late[c])} overdue" + (f", {given.many(oldest[c], 'day')} late" if days else "") if held.late.get(c) else f"due {talk.day(coming)}" if coming else ""
        rows.append([c, money(held.open[c]), say])
    say = f"Customers owe {money(held.total)}" + (f", {money(held.overdue)} of it overdue." if held.overdue else ". None of it is overdue." if held.dated else ".")
    more = ""
    if late:
        top = late[0]
        most = len(late) > 1 and held.late[top] * 2 > held.overdue
        more = f"Most of what is late is {top}: {money(held.late[top])}." if most else f"Start with {top}: {money(held.late[top])} is late."
        if chase:
            say, more = f"Start with {top}: {money(held.late[top])} is late" + (f", by up to {given.many(oldest[top], 'day')}." if oldest.get(top) else "."), f"In all, customers owe {money(held.total)}, {money(held.overdue)} of it overdue."
    elif chase:
        say = "Nobody is late with a payment." if held.dated else "I can’t say who is late."
    return {"say": say, "more": " ".join([more, *held.notes]).strip(), "rows": rows, "asks": [f"Write a reminder to {c}" for c in late[:3]]}


def older_than(held, days):
    if not held.dated:
        return {"say": "No column says when they are due, so I can’t say what is late.", "rows": []}
    found = held.older(days)
    order = sorted(found, key=lambda c: -found[c])
    if not found:
        return {"say": f"Nothing is more than {given.many(days, 'day')} overdue.", "more": " ".join(held.notes), "rows": []}
    return {"say": f"{held.money(sum(found.values()))} is more than {given.many(days, 'day')} overdue.", "more": " ".join([f"Most of it is {order[0]}." if len(order) > 1 else f"All of it is {order[0]}.", *held.notes]),
            "rows": [[c, held.money(found[c])] for c in order[:SHOWN]], "asks": [f"Write a reminder to {c}" for c in order[:3]]}


def single(held, customer, today):
    money, bills = held.money, sorted(held.of(customer), key=lambda b: b["due"] or "9")
    late = held.late.get(customer, 0)
    part = ("all of it overdue" if late == held.open[customer] else f"{money(late)} of it overdue" if late else "none of it overdue") if held.dated else ""
    rows = [[f"Invoice {b['id']}" if b["id"] else "An invoice", money(b["total"]), "" if not b["due"] else given.when(date.fromisoformat(b["due"]), today)] for b in bills[:SHOWN]]
    return {"say": f"{customer} owes {money(held.open[customer])}{', ' if part else ''}{part}.", "more": " ".join(held.notes), "rows": rows, "asks": [f"Write a reminder to {customer}"] if late else []}


def first(desk, one):
    """What a list of money that is owed to us says when it is shown, where reading it as any list would say other sums than
    the next question gets: a summary by age, a bill that stands there twice, a part payment. None otherwise."""
    held = from_list(desk, one)
    if not held or not held.better or not held.dated:
        return None
    return {"id": "given", "drawer": None, "called": "Invoices", "keep": True, **everybody(held, date.today()), "asks": [], "how": held.how, **({"odd": held.odd} if held.odd else {})}


def named(desk, at, said):
    """The reading of a connected table of invoices names the customer, not an invoice number, with the sums that the next question gets."""
    try:
        held = from_database(desk, theirs.known(at["place"]), at["table"], at.get("schema", ""))
    except (ValueError, RuntimeError, OSError):
        return said
    if not held or not held.open or not held.source.startswith(f"{at['table']} in "):
        return said
    told = everybody(held, date.today())
    return {**said, "say": told["say"], "more": told["more"], "rows": told["rows"], "calm": not held.overdue}


def answer(desk, text, before="", shared=False):
    """The answer from what was brought, or None if this isn't such a question, or the records answer it."""
    found = asked(text)
    if not found:
        return None
    what, rest = found
    held = books(desk, shared)
    if not held:
        return None
    today = date.today()
    base = {"kind": "known", "talk": True, "room": None, "how": held.how, "rows": [], "asks": [], "more": ""}
    if what in ("all", "chase"):
        return {**base, **everybody(held, today, what == "chase")}
    if what == "older":
        return {**base, **older_than(held, int(rest))}
    if what == "one":
        named = talk.meant(rest, held.open)
        return {**base, **single(held, named[0], today)} if len(named) == 1 else None
    them = what == "letter" and talk.plain(rest) in THEM
    rest = "" if them or what == "letters" else rest
    named = talk.meant(rest, held.open) or talk.meant(before or "", held.late)
    bills = [b for c in (named or list(held.late)) for b in held.of(c)]
    if not bills and held.late and (named or not rest.strip()):
        return {**base, "say": "What you brought has totals by age, not the invoices, so I can’t list them in a letter.", "more": "Bring the detail report, which lists each invoice, and I’ll write it."}
    plain = talk.plain(text)
    every = them and not named or what == "letters" or bool(re.search(r"\b(?:every ?one|every ?body|every customer|all|each|reminders|follow ?ups)\b", plain))
    said = talk.reminder(desk, rest, before or "", talk.CHASE.match(plain) if rest else None, every, (bills, list(held.open), held.money, held.how))
    return said and {**base, **said, "room": None, "more": " ".join([said.get("more", ""), *held.notes]).strip()}
