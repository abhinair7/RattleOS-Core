"""A list that somebody hands over, from whatever program they use, and what in it needs them: what is late or comes up, what is nearly gone, what is in there twice.

It counts and compares, and guesses nothing. Each answer says which column it took for what, so that a wrong reading is seen at once. Nothing is kept before a
yes. After that a list is read again each day, because what is on time today may be late tomorrow."""

from collections import Counter
from datetime import date, datetime, timedelta
from functools import lru_cache
import re

from . import bring, causes, chats, office, pasted, talk, trouble
from .ads import number
from .mistakes import FIRM

SOON, SHOWN = 14, 6
TOTAL, OWED = re.compile(r"(?i)(?:grand |sub)?-?total\b.*|sum"), re.compile(r"(?i)\b(?:balance|outstanding|open|remaining|unpaid|owed|due)\b")
HEADS = {
    "due": r".*\b(?:due|deadline|promised|notice|expir\w*|expiry|renewal|renews?|until|valid (?:to|through)|best before|ends?|follow.?up|next|needed by|wanted by|deliver(?:y|ed) by|(?:estimated|planned|expected) \w+|delivery date)\b.*",
    "over": r"(?:date |day )?(?:paid|shipped|delivered|closed|completed|returned|settled|done|finished|received|cancel\w*|resolved)(?: (?:on|at|date|day))?|payment date",
    "state": r"(?:\w+ )?(?:status|state|stage)",
    "money": r"(?:\w+ )?(?:amount|total|balance|value|outstanding|sum|cost|fee|rent|premium)(?: \w+)?",
    "who": r"(?:customer|client|company|partner|vendor|supplier|patient|tenant|employee|account|name|person|member|contact|owner)(?: name)?|(?:full|last) name",
    "stock": r"(?:\w+ )?(?:in stock|on hand|stock|available|inventory|units left|left)(?: \w+)?", "least": r"(?:re-?order|min(?:imum)?|warn\w*|safety|par)\b.*", "item": r"(?:item|product|article|material|part|description)(?: name)?",
}
MEANS = {"due": "due", "left": "over", "state": "state", "customer": "who", "supplier": "who", "stock": "stock", "reorder": "least", "product": "item", "material": "item", "machine": "item", "day": "day"}
DONE = re.compile(r"(?i)\b(?:paid|shipped|delivered|closed|completed?|cancel\w*|done|settled|returned|received|resolved|finished|void|archived|terminated|inactive)\b")
STILL = re.compile(r"(?i)\b(?:un\w+|not|non|partly|partial\w*|awaiting|waiting|to be|in)\b")
NO = {"", "no", "n", "false", "0", "-", "open", "none", "n/a"}
THINGS = {"name", "title", "date", "day", "code", "sku", "email", "item", "row", "nr", "number", "ref", "reference", "status", "type"}
CURRENCY = re.compile(r"(?i)\bcurrency|currency\b")
MIXED = " The amounts are in more than one currency, so I didn’t add them up."
CALLED = re.compile(r"(?i)(?:^|[^a-z])(payment|charge|transaction|transfer|payout|refund|order|shipment|deliver(?=ies)|job|run|call|message|ticket|booking|claim)(?:ie)?s(?![a-z])")  # What the name of a file says that its rows are.
WORDS = ("%d.%m.%Y", "%d.%m.%y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y", "%Y/%m/%d", "%Y%m%d")
SLASH = re.compile(r"\s*(\d{1,2})[/-](\d{1,2})[/-](\d{4}|\d{2})\b.*")


@lru_cache(50_000)
def day(text, first="month"):
    """3/4 is March 4 to some and April 3 to others. `first` says which."""
    text = text.strip()
    if not 6 <= len(text) <= 40 or not any(c.isdigit() for c in text):
        return None
    if m := SLASH.fullmatch(text):
        a, b, y = map(int, m.groups())
        a, b = (b, a) if first == "day" else (a, b)
        try:
            return date(y + 2000 if y < 100 else y, a, b)
        except ValueError:
            return None
    try:
        return date.fromisoformat(text[:10]) if re.match(r"\d{4}-\d\d-\d\d", text) else next((d.date() for how in WORDS if (d := _read(text, how))), None)
    except ValueError:
        return None


def _read(text, how):
    try:
        return datetime.strptime(text, how)
    except ValueError:
        return None


def order(cells):
    """Which of day and month stands first, or None if nothing in the column settles it."""
    pairs = [tuple(map(int, m.groups()[:2])) for c in cells if (m := SLASH.fullmatch(str(c)))]
    return "day" if any(a > 12 for a, _ in pairs) else "month" if any(b > 12 for _, b in pairs) or not any(a != b for a, b in pairs) else None


def dated(cells):
    """Whether most of a column are days. Up to 300 cells from all over it are enough to know."""
    some = [c for c in cells[:: len(cells) // 300 + 1] if c.strip()]
    return sum((day(c) or day(c, "day")) is not None for c in some) * 2 > len(some)


def columns(head, rows, means, known=False):
    """{role: [column]}. A column is a day or an amount only if that's what most of it holds."""
    out = {}
    for i, name in enumerate(head):
        plain, cells = re.sub(r"[^\w ]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", name).replace("_", " ")).casefold().strip(), [r[i] for r in rows if r[i].strip()]
        cells = cells[::len(cells) // 300 + 1]  # Some from every part of the list are enough to know a column.
        days = dated(cells)
        counted = bool(cells) and not days and sum(number(c) is not None and not re.search(r"[A-Za-z]{4}", c) for c in cells) * 2 > len(cells)
        role = MEANS.get(means.get(name)) or (None if known or means.get(name) else next((r for r, words in HEADS.items() if re.fullmatch(words, plain) and (r != "due" or days) and (r not in ("money", "stock", "least") or counted)), None))
        if role:
            out.setdefault(role, []).append(i)
    return out


def many(n, one, more=""):
    last = one if n == 1 else one[:-1] + "ies" if re.search(r"[^aeiou]y$", one) else one + ("es" if re.search(r"(?:s|x|ch|sh)$", one) else "s")
    return f"{n:,} {more}{last}"


def when(d, today):
    n = (d - today).days
    return "today" if n == 0 else f"{many(-n, 'day')} late" if n < 0 else "tomorrow" if n == 1 else f"in {n} days"


def named(d):
    return f"{d:%B} {d.day}, {d.year}"


def failed(head, rows, state, thing, amount, worth, today):
    """What failed in a list with a state for each row and nothing that is due, or None."""
    if len(set(head)) < len(head):
        return None
    some = rows[:: len(rows) // 100 + 1]
    at = next((i for i in range(len(head)) if i != state and sum(bool(re.search(r"\d:\d\d", r[i])) and pasted.when(r[i]) is not None for r in some) * 2 > len(some)), None)
    timed = at is not None
    at = at if timed else next((i for i in range(len(head)) if i != state and dated([r[i] for r in rows])), None)
    if at is not None:
        how = None if timed else order([r[at] for r in rows]) or "month"
        rows = [[*r[:at], d.isoformat(" ") if timed else d.isoformat(), *r[at + 1:]] for r in rows if (d := pasted.when(r[at]) if timed else day(r[at], how))]
    names = causes.looks(head, rows[:300], {state, at, amount})
    return causes.failing(causes.Held(head, rows), head[state], None if at is None else head[at], "", names, None if amount is None else head[amount], worth, datetime.combine(today, datetime.max.time()), thing, timed)


def answer(name, head, rows, money, kind=None, means=None, lines=None, first=None, usual="month", today=None, due=None):
    """`means` and `lines` are what the engine read in a list that it knows, such as orders. Otherwise the heads of the columns tell."""
    today, means = today or date.today(), means or {}
    rows = [[*r, *[""] * (len(head) - len(r))] for r in rows if any(c.strip() for c in r) and not TOTAL.fullmatch(next(c for c in r if c.strip()).strip())]
    at = columns(head, rows, means, bool(lines))
    if due in head:  # A person said which column it is.
        at["due"] = [head.index(due)]
    owed = next((i for i in at.get("money", []) if OWED.search(head[i])), None)
    if owed is not None and not lines:  # What is left to pay says more than what the bill was, and nothing left means paid.
        at["money"] = [owed]
    dues, one = at.get("due", []), lambda role: at[role][0] if at.get(role) else None
    settled = [order([r[i] for r in rows]) for i in dues]
    open_ = next((r[i] for i, s in zip(dues, settled) if s is None for r in rows if (m := SLASH.fullmatch(r[i])) and m[1] != m[2]), None)
    way = [s or first or usual for s in settled]
    names_it = next((i for i in range(len(head)) if i not in dues and len({r[i] for r in rows}) * 10 >= len(rows) * 9 and not dated([r[i] for r in rows])), 0)
    thing = re.sub(r"\b(?:id|no|nr|num|number|code|#)\b", "", head[names_it].casefold()).strip(" .#_") if head and not due else ""
    thing = kind[:-1] if kind in ("orders", "products", "customers", "suppliers", "machines") else "purchase order" if kind == "purchases" else thing if re.fullmatch(r"[a-z]{3,20}", thing) and thing not in THINGS else "row"
    if thing == "row" and (m := CALLED.search(name or "")):
        thing = m[1].lower() + "y" * (m[1].lower() == "deliver")
    sign = Counter(m[0] for r in rows for i in at.get("money", [])[:1] if (m := re.search(r"[$€£₹¥]", r[i]))).most_common()
    coins = next(({r[i].strip().upper() for r in rows} - {""} for i, h in enumerate(head) if CURRENCY.search(h)), ())
    if mixed := bool(at.get("money")) and (len(coins) > 1 or len(sign) > 1):  # Euros and dollars don't add up, and neither is more than the other.
        del at["money"]
    worth = (lambda v: f"{sign[0][0]}{v:,.2f}".replace(".00", "")) if sign else lambda v: money(round(v * 100))

    def label(i, r):
        key, who = r[one("item")] if kind == "products" and one("item") is not None else r[names_it], r[one("who")] if one("who") is not None else ""
        key = key.strip() or f"Row {i + 2}"
        return ", ".join(dict.fromkeys(x for x in (f"{thing.capitalize()} {key}" if re.fullmatch(r"[#\d-]+", key) and thing != "row" else key, who.strip()) if x))

    def over(r):
        return any(r[i].strip().casefold() not in NO for i in at.get("over", [])) or any(DONE.search(r[i]) and not STILL.search(r[i]) for i in at.get("state", [])) or owed is not None and number(r[owed]) == 0

    seen, closed = {}, 0  # One order can stand on several lines. It is late once, with all of its money.
    for i, r in enumerate(rows):
        line = (lines or {}).get(i + 2)
        if line and line.get("state") in ("shipped", "cancelled") or not line and over(r):
            closed += 1
            continue
        days = [(d, head[c]) for c, how in zip(dues, way) if (d := day(line["due"]) if line and line.get("due") else day(r[c], how))]
        amount = (number(line.get("price") or "") or 0) * (number(line.get("quantity") or "1") or 0) if line else number(r[one("money")]) or 0 if one("money") is not None else 0
        key = line["order"] if line and line.get("order") else i
        had = seen.get(key)
        seen[key] = {"label": had["label"] if had else label(i, r), "due": min([*days, *([had["due"]] if had and had["due"] else [])], default=None), "money": amount + (had["money"] if had else 0), "row": r}
    open_rows = list(seen.values())
    blind = not at.get("over") and not at.get("state") and owed is None and bool(dues)
    out = {"id": "given", "drawer": None, "asks": [], "rows": [], "more": "", "called": many(2, thing)[2:].capitalize() if thing != "row" else "Pasted list"}
    late = sorted((x for x in open_rows if x["due"] and x["due"][0] < today), key=lambda x: (-x["money"], x["due"]))
    soon = sorted((x for x in open_rows if x["due"] and today <= x["due"][0] <= today + timedelta(SOON)), key=lambda x: (x["due"], -x["money"]))
    tell = lambda x: [x["label"], (f"{x['due'][1]}: " if len(dues) > 1 else "") + when(x["due"][0], today), *([worth(x["money"])] if any(y["money"] for y in late + soon) else [])]  # noqa: E731
    low = []
    if one("stock") is not None:
        for i, r in enumerate(rows):
            has, least = number(r[one("stock")]), number(r[one("least")]) if one("least") is not None else 0
            if has is not None and least is not None and has <= least:
                low.append((has / least if least else has, label(i, r), has, least))
        low.sort(key=lambda x: x[0])
    keys = [FIRM.sub("", r[one("who")].casefold()) for r in rows] if one("who") is not None and kind not in ("orders", "purchases") and not dues else []
    names = Counter(k for k in keys if k)
    twice = [" and ".join(dict.fromkeys(r[one("who")].strip() for r, k in zip(rows, keys) if k == name_)) for name_, n in names.items() if n > 1] if names and len(names) >= .8 * len(rows) else []
    same = sum(n - 1 for n in Counter(map(tuple, rows)).values() if n > 1)
    if late:
        total, top = sum(x["money"] for x in late), late[0]
        whole = f"The only open {thing}" if len(open_rows) == 1 else f"{'All' if len(late) == len(open_rows) else f'{len(late):,} of'} {many(len(open_rows), thing, 'open ')}"
        out["say"] = f"{whole} {'is' if len(late) == 1 else 'are'} {'overdue' if re.search(r'(?i)due|pay|deadline', head[dues[0]]) else 'past its date' if len(late) == 1 else 'past their date'}" + (f", together {worth(total)}." if total and len(late) > 1 else ".")
        out["more"] = f"Start with {top['label']}: {when(top['due'][0], today)}" + (f" and {worth(top['money'])}, the most money." if top["money"] and len(late) > 1 else f", {worth(top['money'])}." if top["money"] else ".") + (f" {many(len(soon), 'more')[:-1] if len(soon) != 1 else '1 more'} come{'s' if len(soon) == 1 else ''} up in the next {SOON} days." if soon else "")
        out["rows"] = [tell(x) for x in (late + soon)[:SHOWN]]
        if len(late) >= 10 and not lines:
            past = [(r, not over(r)) for r in rows if (d := min((d for c, how in zip(dues, way) if (d := day(r[c], how))), default=None)) and d < today]
            groups = {c: [[v, n, bad] for v, n in Counter(r[i] for r, _ in past).items() if (bad := sum(o for r, o in past if r[i] == v)) or True] for i, c in enumerate(head) if c in causes.looks(head, [r for r, _ in past[:300]], {names_it, *dues, *at.get("over", []), *at.get("state", []), *at.get("money", [])})}
            if one_ := causes.shared(groups, len(past), sum(o for _, o in past)):
                out["more"] = f"{'Most' if one_[3] > .5 * len(late) else f'{one_[3]:,}'} of them come from one {causes.plain(one_[0])}, {one_[1]}. " + out["more"]
        out["more"] += MIXED * mixed
    elif low:
        _, top, has, least = low[0]
        out["say"] = f"{len(low):,} of {many(len(rows), thing)} {'is' if len(low) == 1 else 'are'} " + ("at or below the level at which you want a warning." if one("least") is not None else "used up.")
        out["more"] = f"Start with {top}: {has:g} left" + (f", and you want a warning at {least:g}." if one("least") is not None else ".")
        out["rows"] = [[label_, f"{h:g} left" + (f", warning at {least_:g}" if least_ else "")] for _, label_, h, least_ in low[:SHOWN]]
    elif soon:
        out["say"], out["more"] = f"Nothing is late. {many(len(soon), thing)} come{'s' if len(soon) == 1 else ''} up in the next {SOON} days.", f"First {soon[0]['label']}, {when(soon[0]['due'][0], today)}."
        out["rows"] = [tell(x) for x in soon[:SHOWN]]
    elif not dues and not lines and one("state") is not None and (said := failed(head, rows, one("state"), thing, one("money"), worth, today)):
        return {**out, **said, "more": said["more"] + MIXED * (mixed and not said["calm"]), "how": f"Read from {many(len(rows), 'row')} of {name}. {said['how']}"}
    elif twice or same:
        out["say"] = f"{many(len(twice), thing if thing != 'row' else 'name')} {'is' if len(twice) == 1 else 'are'} in there twice." if twice else f"{many(same, 'row')} {'is' if same == 1 else 'are'} in there twice, word for word."
        out["more"], out["rows"] = "What you know about them is split, so put them together." if twice else "Take the second one out before anybody adds this up.", [[t, ""] for t in twice[:SHOWN]]
    elif dues or one("stock") is not None or names:
        out["say"] = "Nothing in it needs you now."
        out["more"] = f"I read {many(len(rows), 'row')}: " + ("none is late, and none comes up in the next 14 days." if dues else "nothing runs low." if one("stock") is not None else "nobody is in there twice.")
    elif kind == "orders":
        first_ = min((x["row"][one("day")] for x in open_rows if one("day") is not None and x["row"][one("day")]), default="")
        out["say"] = f"{many(len(open_rows), 'order')} {'is' if len(open_rows) == 1 else 'are'} open, together {worth(sum(x['money'] for x in open_rows))}."
        out["more"] = "No column says when they were promised, so I can’t say which are late." + (f" The oldest is from {named(d)}." if (d := day(first_, order([r[one("day")] for r in rows]) or first or usual) if first_ else None) else "")
    else:
        out["lost"] = True
        out["days"] = [name_ for i, name_ in enumerate(head) if dated([r[i] for r in rows])][:4]
        out["say"], out["more"] = "I don’t see what would need you in it.", "Does one of these columns say when something is due?" if out["days"] else "No column holds a day by which something is due, a stock or a state that I know. Name one “Due” or “Status”, and I can say more."
    if blind and (late or soon):
        out["more"] += " No column says what is done already, so all of them count as open."
    took = [f"{' and '.join(f'“{head[i]}”' for i in at[role][: None if role == 'due' else 1])} for the {word}" for role, word in (("due", "day"), ("money", "money"), ("stock", "stock"), ("least", "warning")) if at.get(role)]
    done = [f"“{head[i]}”" for role in ("over", "state") for i in at.get(role, [])] + ([f"“{head[owed]}”"] if owed is not None else [])
    out["how"] = f"Read from {many(len(rows), 'row')} of {name}. " + (f"I took {', '.join(took)}. " if took else "") + (f"{many(closed, 'row')} count{'s' if closed == 1 else ''} as done, by {' and '.join(done)}. " if done and dues else "") + f"Today is {named(today)}."
    if open_ and first is None and (a := day(open_, usual)) and (b := day(open_, "day" if usual == "month" else "month")):
        out["odd"] = {"text": open_, "is": f"{a:%B} {a.day}", "or": f"{b:%B} {b.day}", "first": "day" if usual == "month" else "month"}
    return out


def apart(text):
    """(question, rows). A question or the title of a report may stand above the row that names the columns. That row is the first one with most of its cells filled."""
    lines = str(text).strip("\ufeff\r\n").split("\n")
    first = lines[:20]
    mark = max("\t;,|", key=lambda m: sum(x.count(m) for x in first))
    filled = [sum(bool(c.strip(' "\r')) for c in x.split(mark)) for x in first]
    at = next((i for i, n in enumerate(filled) if n > 1 and n * 5 >= max(filled) * 3), 0)
    return " ".join(x.replace(mark, " ").strip(' "\r') for x in lines[:at]).strip(), "\n".join(lines[at:]) if at else str(text)


def read(desk, body, money, today=None):
    """What a list says before it is kept. The engine knows seven kinds of lists. Any other is read by its heads."""
    from .bases import ask
    seen = bring.read(ask, {"text": body["text"], **({"dates": body["dates"]} if body.get("dates") in ("day", "month") else {})})
    head, *rows = seen["raw"]
    # A list of invoices is read by its heads, which tell what is paid and who owes. It goes into the records only beside its orders.
    means = {c["name"]: c["means"] for c in seen["columns"] if c["means"]} if seen["kind"] not in (None, "invoices") and not seen["lacks"] else {}
    lines = {n: said for n, said in seen["rows"]} if means and seen["kind"] == "orders" else None
    said = answer(str(body.get("name") or "the list")[:100], head, rows, money, seen["kind"] if means else None, means, lines, body.get("dates"), "day" if body.get("usual") == "day" else "month", today, body.get("due"))
    return {**said, "keep": True}


def keep(desk, body):
    """A list that the engine knows goes into the records, which say each day what needs somebody. Any other becomes a table, and what it says stands on the start page."""
    text, name = body["text"], (re.sub(r"\s+", " ", str(body.get("name") or "")).strip() or "List")[:60]
    given = {"text": text, **({"dates": body["dates"]} if body.get("dates") in ("day", "month") else {})}
    seen = bring.do(desk, {"do": "look", **given})
    # Invoices whose orders aren't here can't go into the records. Then they are kept as a table, like any other list.
    loose = seen.get("kind") == "invoices" and seen.get("out") and not (seen.get("new") or seen.get("changed"))
    if seen.get("done") and not seen.get("trouble") and not loose:
        if seen.get("new") or seen.get("changed") or re.match(r"Added [1-9]", seen["done"]):
            seen = bring.do(desk, {"do": "add", "seen": seen["done"], **given})
        return {"say": seen["done"], "out": seen["out"], "kind": seen["kind"]}
    made = desk.bases.create({"name": name, "csv": text})
    question = f"What in {name} needs me?"
    try:
        desk.pins.do({"question": question, "base": made["id"], "table": name, "list": True, "due": body.get("due"), "dates": body.get("dates")})
    except ValueError as error:  # Six stand there already.
        return {"say": f"I kept {name} as a table. {error}", "out": 0, "kind": None}
    return {"say": f"I kept {name}, and I look at it again each day.", "out": 0, "kind": None, "ask": question}


def held(desk, pin):
    """(head, rows) of a list that was kept, as it is now."""
    file, rows = desk.bases.file(pin["base"]), []
    while True:  # All of them. A sum over a part would look just like the real one.
        said = desk.bases.ask(file, {"do": "rows", "table": pin["table"], "whole": True, "limit": 20_000, "from": len(rows)})
        rows += said["rows"]
        if not said["rows"] or len(rows) >= said["total"]:
            break
    head = [c["name"] for c in said["columns"]]
    return head, [["" if c is None else str(c) for c in r[1:]] for r in rows]  # The first is the number of the row.


def again(desk, pin, money, today=None):
    """A list that was kept, read as it is now."""
    head, cells = held(desk, pin)
    from . import owed
    if (books := owed.from_rows(desk, pin["table"], head, cells, pin.get("dates"), "month", pin.get("due"))) and books.better and books.dated:  # The same sums as when it is asked about.
        return {"id": "given", "drawer": None, **owed.everybody(books, today or date.today()), "asks": [], "how": books.how}
    return answer(pin["table"], head, cells, money, first=pin.get("dates"), today=today, due=pin.get("due"))


def kept(desk, pin, money):
    from . import theirs
    return theirs.again(desk, pin, money) if pin.get("place") else again(desk, pin, money)


def do(desk, body):
    """What a person does with a list. None if it's about something else, and the office answers."""
    money = office.money(desk) if desk.ready() else None
    if body.get("do") == "keep":
        return keep(desk, body)
    if body.get("do") == "ask":  # The question that stands on the start page for a list that was kept.
        text = str(body.get("text") or "").strip().casefold()
        pin = next((p for p in desk.pins.held() if p.get("list") and p["question"].casefold() == text), None)
        if pin:
            return {**kept(desk, pin, money), "room": None}
        from . import owed
        if a := owed.answer(desk, body.get("text"), body.get("before")):
            return a
        from . import weigh
        if a := weigh.answer(desk, body.get("text")):  # A decision: what to weigh, before anything is done.
            return {**a, "room": None}
        return (a := chats.asked(text)) and {**a, "room": None} or (a := talk.back(desk, body.get("text"), body.get("before"))) and {"rows": [], "how": "", "room": None, "id": "itself", **a}
    if body.get("do") in ("theirs", "pin theirs"):
        from . import theirs
        if body["do"] == "pin theirs":
            return theirs.pin(desk, body)
        from . import owed
        found = theirs.look(desk, body, money)
        found = owed.named(desk, found, found) if found.get("place") else found
        desk.brought = {"place": found["place"], "table": found["table"], "schema": found["schema"]}  # The next question may be about it.
        return found
    if body.get("do") != "given":
        return None
    from . import owed
    asked, text = apart(body["text"])
    text = owed.flat(f"{asked} {body.get('name') or ''}", text)
    whole = f"{asked or body.get('name') or ''}\n{text}"[:30_000]
    desk.brought = {"text": text, "name": str(body.get("name") or asked or "what you pasted")[:100], "dates": body.get("dates") if body.get("dates") in ("day", "month") else None,
                    "usual": "day" if body.get("usual") == "day" else "month", "due": body.get("due"), "title": asked}
    log = chats.answer(str(body.get("name") or asked or ""), text)
    said = log and {**log, "room": None} or office.judged(desk, whole) or {**(owed.first(desk, desk.brought) or read(desk, {**body, "text": text}, money)), "room": None}
    if said.get("lost"):
        said = trouble.answer(whole) or said
    return {**said, "text": text} if text != body["text"] else said
