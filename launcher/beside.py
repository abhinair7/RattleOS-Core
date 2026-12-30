"""Help while somebody writes, wherever that is: what they write about an order or an invoice is held against the records, and a gap is filled.

It speaks only when it's sure: one order or invoice by its number, and one date or amount beside it in the same sentence. If the records say something
else, it shows what. `??` is a gap, and gets what the words before it ask for. Everything else passes without a word, for whoever is interrupted for
nothing twice switches a helper off. The text is compared and nothing more: no model reads it, and nothing is kept."""

from datetime import date
import re

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DAY = re.compile(rf"(?i)\b(?:(?P<iso>\d{{4}}-\d\d-\d\d)|(?P<m1>{MONTH})\.? (?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (?P<y1>\d{{4}}))?|(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\.? (?:of )?(?P<m2>{MONTH})\b(?:,? (?P<y2>\d{{4}}))?)")
SUM = re.compile(r"(?P<sign>[$€£])\s?(?P<n>\d[\d,]*(?:\.\d\d)?)(?![\d,.]*\d)(?!\s?(?:k|m|million|thousand)\b)", re.I)
NAMED = re.compile(r"(?i)\b(?P<kind>order|invoice)(?:\s+(?:number|no\.?|nr\.?))?\s*#?\s*(?P<n>\d{1,9})\b(?![.,/-]\d)")
GAP = re.compile(r"\?\?+")
# Which day is meant, and which sentences leave open whether the whole amount is.
WHICH = {"order": (("due", r"ship\w*|deliver\w*|arriv\w*|ready|due|promis\w*|expect\w*|reach\w*|leav\w*"), ("day", r"ordered|placed|came in")), "invoice": (("due", r"due|payable|pay by|payment by|falls"), ("day", r"issued|dated|sent|written"), ("paid", r"paid on|received on"))}
PART = re.compile(r"(?i)\b(?:deposit|part\w*|half|rest|remain\w*|discount|each|per|shipping|fees?|tax|vat|plus|instead|less|off|credit|refund\w*|was|were|would|could|if|until|before|after|not|\w+n[’']t|from|changed?|moved?)\b")
MAYBE = re.compile(r"(?i)\b(?:if|once|when|until|unless|after|before|should|please|will|would|can|could|not|\w+n[’']t|whether)\b|\?")
ASKS = (("total", r"[$€£]|amount|total|sum|costs?|price|comes to|is for|owes?|balance"), ("customer", r"customer|client|who|belongs to"), ("status", r"status|state"), ("day", r"ordered on|placed on|dated|issued on"), ("due", r"ship\w*|deliver\w*|arriv\w*|ready|due|promis\w*|expect\w*|date|day|on|by|until"))
MOST, LONG = 5, 5000


def units(text):
    """Places as a browser counts them, where some signs take two."""
    return len(text.encode("utf-16-le")) // 2


def parsed(m):
    """(month, day, year or None), or None if there's no such day."""
    try:
        if m["iso"]:
            d = date.fromisoformat(m["iso"])
            return d.month, d.day, d.year
        month = next(i for i, name in enumerate(MONTHS, 1) if name.startswith((m["m1"] or m["m2"]).lower()[:3]))
        day, year = int(m["d1"] or m["d2"]), m["y1"] or m["y2"]
        date(int(year or 2028), month, day)
        return month, day, int(year) if year else None
    except ValueError:
        return None


def spoken(iso, like=None, today=None):
    """A day in the shape in which it was written."""
    d = date.fromisoformat(iso[:10])
    name = MONTHS[d.month - 1].capitalize()
    if like and like["iso"]:
        return d.isoformat()
    year = f" {d.year}" if (like["y1"] or like["y2"] if like else d.year != (today or date.today()).year) else ""
    if like and like["m2"]:
        return f"{d.day} {name}{year}"
    return f"{name} {d.day}{',' if year else ''}{year}"


def sentences(text):
    at = 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z#“\"])|\n+", text):
        if not re.search(rf"(?i)\b(?:no|nr|{MONTH})\.$", text[at : m.start()]):
            yield at, text[at : m.start()]
            at = m.end()
    yield at, text[at:]


def look(text, one, money, today=None):
    """`one(kind, number)` gives the record or None. What comes back is [{at, to, was, now, say}], with `now` None where there is nothing to put in."""
    text, today, out, last = str(text)[:LONG], today or date.today(), [], None

    def add(start, end, now, say):
        out.append({"at": units(text[:start]), "to": units(text[:end]), "was": text[start:end], "now": now, "say": say})

    for at, said in sentences(text):
        named = list({(m["kind"].lower(), int(m["n"])): m for m in NAMED.finditer(said)}.items())
        last = named[-1][0] if named else last
        for gap in GAP.finditer(said):
            before = [k for k, _ in named if said.index(next(m for q, m in named if q == k)[0]) < gap.start()]
            key = before[-1] if before else last
            if not key or not (r := one(*key)):
                continue
            title, words = f"{key[0].capitalize()} {key[1]}", said[: gap.start()]
            near = max(((m.end(), what) for what, w in ASKS for m in re.finditer(rf"(?i)(?<!\w)(?:{w})(?!\w)|[$€£]\s*$", words) if what == "total" or m[0].strip() not in "$€£"), default=(0, None))[1]
            if not near:
                continue
            value = r.get(near)
            if value is None:
                add(at + gap.start(), at + gap.end(), None, f"{title} has no {'promised day' if key[0] == 'order' else 'due day'} in your records.")
            elif near == "total":
                now = money(value)
                add(at + gap.start(), at + gap.end(), now[1:] if words.rstrip()[-1:] in "$€£" and now[:1] in "$€£" else now, f"{title} comes to {now}.")
            elif near in ("due", "day"):
                add(at + gap.start(), at + gap.end(), spoken(value, today=today), f"{title} {'is promised for' if key[0] == 'order' and near == 'due' else 'is due' if near == 'due' else 'is from'} {spoken(value, today=today)}.")
            else:
                add(at + gap.start(), at + gap.end(), str(value), f"{title}: {value}.")
        if len(named) != 1:
            continue
        (kind, number), _ = named[0]
        title, days, sums = f"{kind.capitalize()} {number}", list(DAY.finditer(said)), list(SUM.finditer(said))
        if not days and not sums and not (kind == "invoice" and re.search(r"(?i)\bpaid\b", said)):
            continue
        if not (r := one(kind, number)):
            continue
        which = [k for k, words in WHICH[kind] if re.search(rf"(?i)\b(?:{words})\b", said)]
        if len(days) == 1 and len(which) == 1 and r.get(which[0]) and (given := parsed(days[0])) and not re.search(r"(?i)\b(?:not|\w+n[’']t|instead|was|were|from|moved?|changed?|since)\b", said):
            true = date.fromisoformat(r[which[0]][:10])
            if (given[0], given[1]) != (true.month, true.day) or given[2] not in (None, true.year):
                now = spoken(r[which[0]], days[0])
                add(at + days[0].start(), at + days[0].end(), now, f"{title} {'is promised for' if kind == 'order' and which[0] == 'due' else 'is due' if which[0] == 'due' else 'was paid on' if which[0] == 'paid' else 'is from'} {now}.")
        if len(sums) == 1 and not PART.search(said):
            n = sums[0]["n"].replace(",", "")
            cents = round(float(n) * 100)
            true = r["total"]
            if cents != true and not ("." not in n and cents == true // 100 * 100) and money(0)[:1] == sums[0]["sign"]:
                add(at + sums[0].start(), at + sums[0].end(), money(true), f"{title} comes to {money(true)}.")
        if kind == "invoice" and not days and (m := re.search(r"(?i)\b(?:is|was|has been|have been|already|fully) (?:already |fully )?paid\b", said)) and r["status"] != "paid" and not MAYBE.search(said):
            add(at + m.start(), at + m.end(), None, f"{title} isn’t marked as paid in your records.")
    return sorted(out, key=lambda x: x["at"])[:MOST]
