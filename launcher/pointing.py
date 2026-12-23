"""Point at a record and say what should happen to it. No model is needed.

A few words are enough, because it is known what they are about: "7 left" at a product is a count, and "paid" at an invoice closes it.
What comes out is a change, or a question for what is missing. The change is tried on the records and taken back again, so that a
person sees each record before and after, and says yes to that.
"""

from datetime import date, timedelta
import re

from apps import business
from . import voice

# Where a record is listed, how it is called in a sentence, and which argument of a change names it.
KINDS = {
    "order": ("orders", "order {id}", "order"), "invoice": ("invoices", "invoice {id}", "invoice"), "job": ("work_orders", "work order {id}", "work_order"),
    "purchase": ("purchases", "purchase order {id}", "purchase"), "customer": ("customers", "{name}", "customer"), "supplier": ("suppliers", "{name}", "supplier"),
    "product": ("products", "{name}", "product"), "material": ("materials", "{name}", "material"), "machine": ("machines", "{name}", "machine"),
}
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def when(words, today=None):
    """A date as people say it: friday, tomorrow, in 3 days, jan 5, 2027-01-05. None if it isn't one. It is never in the past."""
    today, s = today or date.today(), voice.clean(words).removeprefix("on ").removeprefix("the ")
    try:
        return date.fromisoformat(s)
    except ValueError:
        pass
    if s in ("today", "tomorrow"):
        return today + timedelta(days=s == "tomorrow")
    if (m := re.fullmatch(r"(?:next )?(\w+day)", s)) and m[1] in DAYS:
        return today + timedelta(days=(DAYS.index(m[1]) - today.weekday() - 1) % 7 + 1)
    if m := re.fullmatch(r"in (.+) (day|week)s?", s):
        n = voice.number(m[1])
        return today + timedelta(days=n * (7 if m[2] == "week" else 1)) if n is not None and n < 1000 else None
    m = re.fullmatch(r"([a-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?(?: (\d{4}))?", s)
    month, number, year = (m[1], m[2], m[3]) if m else (None, None, None)
    if not m and (m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)? (?:of )?([a-z]{3,9})\.?(?: (\d{4}))?", s)):
        month, number, year = m[2], m[1], m[3]
    if not month or month[:3] not in MONTHS:
        return None
    try:
        said = date(int(year or today.year), MONTHS.index(month[:3]) + 1, int(number))
    except ValueError:
        return None
    return said if year or said >= today else said.replace(year=said.year + 1)


def missing(name, arguments, field, question, kind="text", value=None):
    return {"kind": "more", "say": question, "question": question, "into": {"name": name, "arguments": arguments, "field": field}, "type": kind, "value": value}


def can(kind, r, state):
    """What can be done with it now, most likely first: (words, operation, arguments, what is still missing)."""
    i, out = r["id"], []
    add = lambda words, name, more=None, **arguments: out.append((words, name, arguments, more))  # noqa: E731
    if kind == "order":
        if r["status"] == "open":
            add("Ship it", "ship_order", order=i)
        if r["status"] != "cancelled" and not r["invoice"]:
            add("Invoice it", "create_invoice", order=i)
        if r["status"] == "open" and not r["invoice"]:
            add("Cancel it", "cancel_order", order=i)
        if r["invoice"] and any(b["id"] == r["invoice"] and b["status"] != "paid" for b in state("invoices")):
            add("It was paid", "mark_paid", invoice=r["invoice"])
    elif kind == "invoice" and r["status"] != "paid":
        add("It was paid", "mark_paid", invoice=i)
    elif kind == "machine":
        if r["stopped"]:
            add("It’s running", "restart_machine", machine=i)
        else:
            add("It stopped", "stop_machine", ("reason", "Why did it stop?", "text"), machine=i)
        if r["job"]:
            left = r["job"]["quantity"] - r["job"]["good"]
            add("Parts were made", "report_output", ("good", f"How many good parts? {left:,} to go", "number"), work_order=r["job"]["id"])
        add("Plan work on it", "create_work_order", ("product", "What should it make? Such as: 20 star trackers by friday", "text"), machine=i)
    elif kind == "job" and not r["finished"]:
        add("Parts were made", "report_output", ("good", f"How many good parts? {r['quantity'] - r['good']:,} to go", "number"), work_order=i)
        add("The rest is made", "report_output", good=r["quantity"] - r["good"], work_order=i)
    elif kind == "product":
        add("Count it", "set_stock", ("stock", "How many are there now?", "number"), product=i)
        add("Make more", "create_work_order", ("quantity", "How many, on which machine, by when? Such as: 20 on mill 1 by friday", "text"), product=i)
        add("Warn me sooner or later", "set_reorder", ("reorder_at", f"Warn at how many? Now it is {r['reorder']:,}", "number"), product=i)
    elif kind == "material":
        add("Count it", "count_material", ("stock", f"How many {r['unit']} are there now?", "number"), material=i)
        add("Warn me sooner or later", "set_level", ("reorder_at", f"Warn at how many {r['unit']}? Now it is {r['reorder']:,}", "number"), material=i)
    elif kind == "purchase" and r["status"] == "open":
        add("All of it arrived", "receive", purchase=i)
        add("Cancel it", "cancel_purchase", purchase=i)
    elif kind in ("customer", "supplier"):
        if kind == "customer":
            add("New order", "create_order", ("lines", "What do they order? Such as: 2 star trackers and 1 radio", "text"), customer=i)
            add("Change the email", "update_customer", ("email", "What is the new email?", "email"), customer=i)
            add("Change the phone", "update_customer", ("phone", "What is the new phone number?", "tel"), customer=i)
        else:
            add("Buy something", "create_purchase", ("lines", "What do you buy? Such as: 40 titanium bars", "text"), supplier=i)
        held = i in state("kept")[kind]
        add("Let other models read it" if held else "Keep it on this computer", "keep_here", stays=not held, **{kind: i})
    return out


def arrivals(r):
    """Everything on a purchase order that still has to come."""
    return [{"name": "receive", "arguments": {"purchase": r["id"], "material": x["material"], "good": x["quantity"] - x["good"], "line": x["id"]}} for x in r["lines"] if x["good"] < x["quantity"]]


def do(name, arguments, **more):
    return {"kind": "do", "changes": [{"name": name, "arguments": arguments}], **more}


def shortened(kind, r, s, raw, state):
    """Words that mean something only because it is known what they are about. `s` is what was said, cleaned, and `raw` as it was."""
    n = voice.number(s)
    i = r["id"]
    if kind == "machine":
        if m := re.fullmatch(r"(?:it |it's |its |is |has )*(?:stopped|stop|down|broke|broken|standing still)(?: (?:down|again))?(?: (?:because(?: of)?|since|for|due to))?(?: (.+))?", s):
            reason = raw[-len(m[1]):] if m[1] and raw.casefold().endswith(m[1]) else m[1]
            return do("stop_machine", {"machine": i, "reason": reason}) if reason else missing("stop_machine", {"machine": i}, "reason", "Why did it stop?")
        if re.fullmatch(r"(?:it |it's |its |is )*(?:runs|running|back|going|works|working|start|started|restart|restarted|on)(?: (?:again|now|up))*", s):
            return do("restart_machine", {"machine": i})
        if m := re.fullmatch(r"(?:make|plan|build|produce) (?:another )?(.+)", s):
            return planned({"machine": i}, m[1], state)
        if r["job"] and (n is not None or re.search(r"\b(good|scrap|made|done|finished)\b", s)):
            return shortened("job", {**r["job"]}, s, raw, state)
    if kind == "job":
        left = r["quantity"] - r["good"]
        if re.fullmatch(r"(?:all |it's |it is |the rest |is )*(?:done|finished|made|complete)", s):
            return do("report_output", {"work_order": i, "good": left})
        m = re.fullmatch(r"(?:made )?(.+?)(?: more)?(?: (?:good|made|done|finished|parts))*(?: (?:and )?(.+?) (?:scrap(?:ped)?|bad|broken))?", s)
        good, bad = voice.number(m[1]) if m else None, voice.number(m[2]) if m and m[2] else 0
        if good is not None and bad is not None:
            return do("report_output", {"work_order": i, "good": good, "scrap": bad})
        if m := re.fullmatch(r"(.+?) (?:scrap(?:ped)?|bad|broken)", s):
            if (bad := voice.number(m[1])) is not None:
                return do("report_output", {"work_order": i, "good": 0, "scrap": bad})
    if kind == "order":
        if re.fullmatch(r"(?:it )?(?:ship|shipped|send|sent|dispatch|gone|left)(?: (?:it|now|today))*", s):
            return do("ship_order", {"order": i})
        if re.fullmatch(r"cancel(?:led)?(?: it)?", s):
            return do("cancel_order", {"order": i})
        if m := re.fullmatch(r"(?:invoice|bill)(?: (?:it|them))?(?:(?: due)? in (.+) days?)?", s):
            days = voice.number(m[1]) if m[1] else None
            return do("create_invoice", {"order": i, **({"due_in_days": days} if days is not None else {})})
        if re.fullmatch(r"(?:it |it's |was |is |they )*paid", s) and r["invoice"]:
            return do("mark_paid", {"invoice": r["invoice"]})
    if kind == "invoice" and re.fullmatch(r"(?:it |it's |was |is |they )*paid(?: (?:it|now|today))?", s):
        return do("mark_paid", {"invoice": i})
    if kind == "purchase":
        if re.fullmatch(r"(?:it |it's |all |of |everything |has |is )*(?:arrived|here|came|came in|received|delivered)", s) and arrivals(r):
            return {"kind": "do", "changes": arrivals(r)}
        if re.fullmatch(r"(?:cancel|close)(?: it)?", s):
            return do("cancel_purchase", {"purchase": i})
    if kind in ("product", "material"):
        name, level, own = ("set_stock", "set_reorder", "product") if kind == "product" else ("count_material", "set_level", "material")
        m = re.fullmatch(r"(?:count |counted |there are |there is |we have |only |now |just |it's )*(.+?)(?: (?:left|now|in stock|there|on hand|pieces|remain|remaining))*", s)
        if n is None and m:
            n = voice.number(m[1])
        if n is not None:
            return do(name, {own: i, "stock": n})
        if m := re.fullmatch(r"(?:warn(?: me)?|reorder)(?: (?:when|if|it|there|are|is|only|at|below|under|drops|falls|to))* (.+?)(?: left)?", s):
            if (n := voice.number(m[1])) is not None:
                return do(level, {own: i, "reorder_at": n})
        if kind == "product" and (m := re.fullmatch(r"(?:make|plan|build|produce) (?:another )?(.+)", s)):
            return planned({"product": i}, m[1], state)
    if kind in ("customer", "supplier"):
        if re.fullmatch(r"(?:keep|leave|hold) (?:it|them|this)?(?: ?(?:here|on this computer|private|secret))+", s) or s == "private":
            return do("keep_here", {kind: i, "stays": True})
        if kind == "customer" and (m := re.fullmatch(r"(?:new |change )?(?:the )?(email|phone|contact|person)(?: number| address| person)?(?: (?:is|to|now))* (.+)", s)):
            value = raw.strip().rstrip(".").split()[-len(m[2].split()):]
            return do("update_customer", {"customer": i, {"person": "contact"}.get(m[1], m[1]): " ".join(value)})
        if m := re.fullmatch(r"(?:new order |they )?(?:order|orders|want|wants|need|needs|buy|buys)(?: for)?(?: more)? (.+)", s):
            return listed(kind, i, m[1], state)
    return None


def listed(kind, i, words, state):
    """The lines of an order, such as "2 star trackers and 1 radio"."""
    field, op = ("product", "create_order") if kind == "customer" else ("material", "create_purchase")
    lines, parts, at = [], [], 0
    for gap in re.finditer(r"\s*,\s*(?:and\s+)?|\s+(?:and|plus)\s+", words.strip()):
        if voice.count(voice.clean(words.strip()[gap.end():]).split())[0]:  # A name may hold a comma, so only a number starts the next line.
            parts.append(words.strip()[at:gap.start()])
            at = gap.end()
    for part in [*parts, words.strip()[at:]]:
        said = voice.clean(part).split()
        n, used = voice.count(said)
        name = re.sub(r"^(?:x |times |meters? of |metres? of |m of |kilos? of |kg of |pieces? of |of )", "", " ".join(said[used:]))
        found = voice.matches(state("said"), field, name) if name else []
        if len(found) != 1 or not n:
            return {"kind": "help", "say": f"Which {field} is “{part.strip()}”?" if not found else f"That could be {' or '.join(found[:3])}."}
        lines.append({field: found[0], "quantity": n})
    return do(op, {kind: i, "lines": lines})


def planned(known, words, state):
    """A work order in words: "20 star trackers on mill 1 by friday", without what is known already."""
    s = voice.clean(words)
    m = re.fullmatch(r"(.+?)(?: on (.+?))?(?: (?:by|due|for|before|until) (.+))?", s) or re.fullmatch(r"(.+)()()", s)
    said = m[1].split()
    n, used = voice.count(said)
    given = {**known}
    if n:
        given["quantity"] = n
    rest = " ".join(said[used:])
    if "product" not in given:
        found = voice.matches(state("said"), "product", rest) if rest else []
        if len(found) != 1:
            return {"kind": "help", "say": f"That could be {' or '.join(found[:3])}." if found else "What should it make? Such as: 20 star trackers by friday"}
        given["product"] = found[0]
    if "machine" not in given:
        found = voice.matches(state("said"), "machine", m[2]) if m[2] else [x["name"] for x in state("machines") if x["status"] == "free"][:1]
        if len(found) != 1:
            return {"kind": "help", "say": "On which machine? Such as: 20 on mill 1 by friday"}
        given["machine"] = found[0]
    if "quantity" not in given:
        return missing("create_work_order", given, "quantity", "How many?", "number")
    due = when(m[3]) if m[3] else None
    if not due:
        return missing("create_work_order", given, "due", "By when? Such as: friday", "text")
    return do("create_work_order", {**given, "due": due.isoformat()})


def filled(into, text, kind, r, state):
    """The answer to a question that was asked before, put where it belongs."""
    name, given, field = into.get("name"), into.get("arguments"), into.get("field")
    if name not in {**business.OPERATIONS, **business.PERSONAL} or not isinstance(given, dict) or not isinstance(field, str):
        raise ValueError("Start again from the record.")
    s = voice.clean(text)
    if name == "create_work_order":
        if field == "due":
            due = when(text)
            return do(name, {**given, "due": due.isoformat()}) if due else {"kind": "help", "say": "Which day? Such as: friday, jan 5 or in 3 days"}
        return planned({k: v for k, v in given.items()}, text, state)
    if field == "lines":
        return listed(kind, r["id"], text, state)
    if business.operation(name)[4][field]["type"] == "integer":
        if name == "report_output" and (said := shortened("job", {"id": given["work_order"], "quantity": 0, "good": 0}, s, text, state)):
            return said
        n = voice.number(re.sub(r"^(?:only|just|now) | (?:left|now|pieces|good|parts)$", "", s))
        return do(name, {**given, field: n}) if n is not None else {"kind": "help", "say": "Give a whole number, such as 12."}
    return do(name, {**given, field: text.strip()})


class Records:
    """The lists of the company, each read once, and only if someone asks for it."""

    def __init__(self, read):
        self.read, self.held = read, {}

    def __getitem__(self, name):
        if name not in self.held:
            self.held[name] = self.read(name)
        return self.held[name]

    def __call__(self, name):
        return self if name == "said" else self[name]

    def __contains__(self, name):
        return name in business.OPERATIONS and not business.OPERATIONS[name][1]

    def get(self, name, otherwise=None):
        return self[name] if name in self else otherwise


def meaning(on, text, into, read):
    """What the words mean for the record `on`, {kind, id}. `read(name)` gives a list of records, "kept", or "said": the names as speech knows them."""
    if not isinstance(on, dict) or on.get("kind") not in KINDS or type(on.get("id")) is not int:
        raise ValueError("Point at a record first.")
    kind, (where, called, own) = on["kind"], KINDS[on["kind"]]
    r = next((x for x in read(where) if x["id"] == on["id"]), None)
    if not r:
        raise ValueError("That record is gone.")
    ways = can(kind, r, read)
    if on.get("way") is not None:  # One of the things that were offered, picked by hand.
        found = next((w for w in ways if w[0] == on["way"]), None)
        if not found:
            raise ValueError("That isn’t possible any more. Look at the record again.")
        _, name, arguments, more = found
        if name == "receive":
            return {"kind": "do", "changes": arrivals(r)}
        return missing(name, arguments, *more) if more else do(name, arguments)
    if not text.strip():
        return {"kind": "offer", "ways": [w[0] for w in ways]}
    if len(text) > 1000:
        raise ValueError("Say something shorter.")
    if into:
        return filled(into, text, kind, r, read)
    s = voice.clean(text)
    s = re.sub(r"^(?:please|just|um+|uh+) | please$", "", s)
    picked = next((w[0] for w in ways if voice.clean(w[0]) == s), None)
    if picked:
        return meaning({**on, "way": picked}, "", None, read)
    if re.search(r"\b(?:not|never|don't|dont|cannot|can't|unless|except|maybe)\b", s):
        return {"kind": "help", "say": "Nothing will happen. Say what should."}
    said = shortened(kind, r, s, text, read)
    if said:
        return said
    if re.match(r"^(?:who|what|which|when|where|why|how|do|does|is|are|did|has|have|can|could|will|should)\b", s) or text.rstrip().endswith("?"):
        return {"kind": "ask", "say": "Ask the assistant about it.", "text": f"About {called.format(**r)}: {text.strip()}"}
    # A whole sentence, as it would be spoken, with "it" standing for this record.
    name = called.format(**r)
    for sentence in dict.fromkeys((re.sub(r"\b(?:it|this|that)\b", lambda _: name, text), f"{text} {name}", f"{name} {text}", text)):
        found = voice.understand(sentence, read("said"))
        if found["kind"] == "do" and about(found["arguments"], own, r):
            return do(found["name"], found["arguments"])
    return {"kind": "help", "say": "That isn’t clear. " + (f"You can say: {ways[0][0].lower()}." if ways else "Nothing can be done with it now.")}


def about(arguments, own, r):
    """Whether a change is about the record that was pointed at, and not about another one that was named."""
    named = [arguments.get(own), *(line.get(own) for line in arguments.get("lines", ()) if isinstance(line, dict))]
    return r["id"] in named or r.get("name") in named and r.get("name") is not None

