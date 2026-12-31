"""The list of customers, kept in order: who is in there twice, who can't be reached, and a new address written down after a yes. No model is asked."""

import re

from . import complaint, mistakes, office
from .colleagues import count
from .known import listed

TIDY = re.compile(r"(?i)\b(?:clean ?up|tidy(?: up)?|sort out|fix|check|go through|look (?:through|over)|dedup\w*|merge)\b.{0,24}\b(?:customers?|clients?|contacts?|address(?:es)?|crm)\b(?: ?(?:list|data|records?|base|book|entries|file))?[.!]?$"
                  r"|\b(?:customers?|clients?|contacts?)\b.{0,30}\b(?:twice|duplicate[sd]?|double|two times)\b|\bduplicate (?:customers?|clients?|contacts?)\b|\b(?:customers?|clients?|contacts?) (?:without|with no|missing|have no|has no) (?:an? )?(?:e-?mail|phone|address|contact)")
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w.$])\+?\(?\d[\d ()./-]{5,18}\d(?![\w%])")
ASKS = re.compile(r"(?i)^(?:please )?(?:write|send|e-?mail|mail|forward|reply|answer|call|remind|tell|ask|what|which|who|whose|where|when|why|how|is|are|does|do|did|can you (?:tell|say|find)|give me|show|tell me|find)\b|\?\s*$")
RINGS = re.compile(r"(?i)\b(?:phone|tel|telephone|mobile|cell)\b")
IS = re.compile(r"(?i):|=|\b(?:is|to|has|now)\b")
WAYS = (("contact", "a person"), ("email", "an email address"), ("phone", "a phone number"))


def answer(desk, text):
    line = " ".join(str(text).split())
    if len(line) > 300 or not desk.ready():
        return None
    if re.match(r"(?i)(?:how|why|should|when)\b", line):  # That is a question of the trade.
        return None
    return tidy(desk) if TIDY.search(line) and not MAIL.search(line) else noted(desk, line)


def said(say, more="", rows=(), how="", **rest):
    return {"say": say, "more": more, "rows": list(rows), "how": how, "room": None, "drawer": "customer", "id": "contacts", **rest}


def tidy(desk):
    all_ = office.reader(desk)("customers")
    if not all_:
        return said("No customer is written down yet.", "A list from another program is enough. Drop it here.")
    twins = [f["which"] for f in mistakes.findings(desk.file) if f["name"] == "Customers that look the same"]
    pairs, seen = list(twins[0]) if twins else [], {}
    for r in all_:  # Two names with one address are most likely one customer too.
        for way in ("email", "phone"):
            if r[way].strip():
                seen.setdefault((way, re.sub(r"[\s()./-]", "", r[way].casefold())), []).append(r["name"])
    pairs += [p for p in dict.fromkeys(listed(sorted(names)) for names in seen.values() if len(names) > 1) if p not in pairs]
    bare = [(r["name"], [word for way, word in WAYS if not r[way].strip()]) for r in all_]
    bare = [(name, lacks) for name, lacks in bare if lacks]
    how = f"I looked at {count(len(all_), 'customer')}: names that differ only in their form, and the same address or number in two entries."
    if not pairs and not bare:
        return said(f"Your list is in order. Nobody of your {len(all_)} customers is in there twice, and each has a person, an email address and a phone number.", how=how)
    first = [f"{pairs[0]} look like the same customer" + (f", and so do {count(len(pairs) - 1, 'more pair')}" if len(pairs) > 1 else "") + "."] if pairs else []
    if bare:
        name, lacks = bare[0]
        first.append(f"{name} has no {listed([w.split(' ', 1)[1] for w in lacks])}." + (f" {len(bare) - 1} more lack something too." if len(bare) > 1 else ""))
    more = f"Tell me, such as “{bare[0][0]}: ann@example.com”, and I write it down." if bare else "I can’t join two entries yet. Say which one is right, and use only that one for new orders."
    return said(" ".join(first), more, [("Twice", p) for p in pairs] + [(name, "no " + listed([w.split(" ", 1)[1] for w in lacks])) for name, lacks in bare], how)


def noted(desk, line):
    """"Lone Star's email is ann@lonestar.example" is prepared as a change, with what was there before."""
    mail = MAIL.search(line)
    phone = not mail and RINGS.search(line) and PHONE.search(line)
    if not (mail or phone) or ASKS.search(line) or len(line.split()) > 16:
        return None
    who = [f for f in desk.called(MAIL.sub(" ", line)) if f["kind"] == "customer"]
    if len(who) != 1 or not IS.search(line):
        return None
    name, way, new = who[0]["names"][0], "email" if mail else "phone", (mail or phone)[0].strip()
    row = next(r for r in office.reader(desk)("customers") if r["name"] == name)
    word = "email address" if mail else "phone number"
    if row[way].casefold() == new.casefold():
        return said(f"That is what I have. {name}: {new}.")
    ready = complaint.prepared(desk, [("update_customer", {"customer": name, way: new})], "Write it down", f"{name} has the new {word}.")
    return said(f"{name}: the {word} becomes {new}.", f"Until now it was {row[way]}." if row[way].strip() else "There was none until now.", **ready) if ready else None
