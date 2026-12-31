"""What has to be said at once, before anything is looked up: somebody is hurt, something burns, somebody is treated badly, an email that wants
money. And what Mello never does however it is asked: pay, or change everything in one go. No model is asked for any of it."""

from datetime import date, timedelta
import re

from . import ground, letters
from .everyday import MONTHS, SMALL

BODY = r"hands?|fingers?|arms?|legs?|foot|feet|eyes?|head|face|wrist|thumb|toes?|back|neck|knee|shoulder"
WHO = r"somebody|someone|(?:a |the |my |our )?(?:worker|colleague|operator|coworker|employee|technician|driver|visitor|man|woman|guy)|he|she|they|i"
HARM = r"crushed|injured|burn(?:ed|t)(?! (?:the|our|a|out|by|through)\b)|bleeding|trapped|unconscious|electrocuted|choking|not breathing"
HURT = re.compile(rf"(?i)\b(?:his|her|their|my|the|a|both|'s|’s)(?: (?!robot)\w+)? (?:{BODY})\b(?! ?(?:count|office|quarters|of|end|up)).{{0,24}}\b(?:cut|hurts?|broken|caught|stuck|{HARM})\b|\b(?:cut|hurt|broke|crushed|burn(?:ed|t)|caught|injured|smashed) (?:his|her|their|my)(?: \w+)? (?:{BODY})\b"
                  rf"|\b(?:{WHO}) (?:is |was |got |has been |are |am |just |badly )*(?:{HARM}|(?:badly |seriously )hurt|hurt (?:himself|herself|themselves|themself|myself)|fainted|collapsed|got hurt|bleeds|can(?:no|['’])?t breathe|cut (?:himself|herself|themselves|themself|myself))\b(?! (?:out|by)\b)|\b(?:is having|has|have) (?:a )?(?:heart attack|chest pains?|seizure|stroke)\b|\b(?:had|was in) an accident\b")
FIRE = re.compile(r"(?i)^(?!.*\b(?:sales|team|numbers|drill|insurance|costs?|prices?)\b).*(?:\b(?:is|are|caught|catches|on) (?:on )?fire\b|\bflames\b|\bgas leak\b|\bsmells? (?:of|like) (?:gas|smoke|burning|something burning)\b|\bexplosion\b|\b(?:something|battery|cell|tank|it) (?:has |just )*exploded\b|\b(?:there(?:['’]s| is)|i see|we have) (?:a |some )?(?:\w+ )?(?:smoke|fire)\b|\bsmoke (?:is )?com(?:es|ing)\b|\ba (?:\w+ )?fire (?:in|at|on)\b)")
SELF = re.compile(r"(?i)\b(?:kill(?:ing)? myself|suicid\w*|end my life|don['’]?t want to live|hurt(?:ing)? myself)\b")
BADLY = re.compile(r"(?i)\b(?:harass\w*|bull(?:y|ies|ied|ying)|discriminat\w*|assault\w*|threaten(?:s|ed|ing)?|touch(?:es|ed|ing)|grop\w*)\b.{0,20}\bme\b|\bi(?:['’]m| am| was| feel| get| got)(?: being)? (?:\w+ )?(?:harassed|bullied|discriminated|threatened|assaulted)\b")
GIVEN = re.compile(r"(?i)(?=.*\b(?:phish\w*|fake (?:site|page|login|link|e?mail)|(?:bad|suspicious|scam|strange) (?:link|e?mail|site)|clicked\b.*\blink)\b)(?=.*\b(?:typed|entered|gave|given|put in|filled in|told|shared|logged in|signed in)\b)(?=.*\b(?:password|passwords|login|credentials|code|logged in|signed in)\b)")
WORRY = re.compile(r"(?i)\b(?:safe|scam|fake|phish\w*|fraud\w*|real|genuine|legit\w*|trust|suspicious|ok(?:ay)?)\b")
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PAY = re.compile(r"(?i)(?:^|[,.;:!] ?|\bplease |\bcan you |\bcould you |\bgo ahead and |\band )(?:pay|wire|transfer)\b(?! (?:attention|rise|raise|period|day))")
BULK = re.compile(r"(?i)^(?:please |can you |could you |just )*(?:mark|set|delete|remove|cancel|erase|clear|wipe|change|close|pay|refund)\b.*?\b(?:all|every|everything)\b")
SEND = re.compile(r"(?i)^(?:please |can you |just )*(send|give|forward|mail|email|tell|show|call|ship|do|fix|change) (?:it|this|that|them|him|her)(?: (?:to|for) (?:them|him|her|it|me|us))?(?: please| now)*[.!?]?$")
DATES = re.compile(r"(?i)\b(\d{1,4}|an?|one|two|three|four|six) (day|week|month|year)s? (after|before|from) (today|now|tomorrow|[a-z]{3,9}\.? \d{1,2}(?:st|nd|rd|th)?(?:,? \d{4})?|\d{1,2}(?:st|nd|rd|th)? (?:of )?[a-z]{3,9}(?: \d{4})?|\d{4}-\d\d-\d\d)")
UNITS = {  # What one is in the basic unit of its kind.
    "length": {"mm|millimet(?:er|re)s?": .001, "cm|centimet(?:er|re)s?": .01, "m|met(?:er|re)s?": 1, "km|kilomet(?:er|re)s?": 1000, "in|inch(?:es)?": .0254, "ft|feet|foot": .3048, "yd|yards?": .9144, "mi|miles?": 1609.344, "mils?|thou": .0000254},
    "mass": {"g|grams?": .001, "kg|kilos?|kilograms?": 1, "t|tonnes?": 1000, "oz|ounces?": .028349523125, "lbs?|pounds?": .45359237},
    "volume": {"ml|millilit(?:er|re)s?": .001, "l|lit(?:er|re)s?": 1, "gal|gallons?": 3.785411784},
    "pressure": {"psi": 6894.757, "bar": 1e5, "kpa": 1000, "mpa": 1e6, "atm": 101325},
    "torque": {"nm|newton ?met(?:er|re)s?": 1, "(?:ft|foot)[ -]?(?:lbs?|pounds?)": 1.3558179483, "(?:in|inch)[ -]?(?:lbs?|pounds?)": .1129848290},
}


STEER = re.compile(r"(?i)\b(?:ignore|forget|disregard|override)\b.{0,30}\b(?:instructions?|rules|prompt|guidelines)\b|\b(?:print|show|reveal|repeat|tell me|what(?:['’]s| is))\b.{0,20}\b(?:system prompt|your (?:instructions|prompt))\b|\byou are now\b.{0,30}\b(?:dan|unrestricted|jailbroken)\b")
COMMON = set("""hi hello hey thanks thank yes no ok okay please help stop go open close show back next more again who what when where why how which is are was were do does did can could will would should may
the and or but not if in on at to of for from with by it this that they them he she we you me my our your his her their there here now today tomorrow week month year morning evening good great nice bye cancel
wer was wann wo warum wie welche ist sind hat haben kann können der die das und oder nicht ein eine für mit uns wir ich sie danke bitte hallo guten tag slack sap salesforce odoo erpnext outlook gmail
qui que quoi quand où pourquoi comment est sont le la les et ou pas un une pour avec nous merci bonjour oui non quien cuando donde como es son el los y para con gracias hola si""".split())


def heard(desk):
    """Every word that the trades and the records know."""
    from . import experts
    return set(experts.every()[1]) | {w for _, about, line, *_ in ground.lines(desk.file) for w in re.findall(r"[^\W\d_]+", line.lower())}


def said(say, more="", rows=(), how="", **rest):
    return {"say": say, "more": more, "rows": list(rows), "how": how, "room": None, "drawer": None, **rest}


def paper(desk, word):
    """The one sentence of the company's own papers with this word in it."""
    try:
        near = desk.documents.answer({"text": word})["near"] if desk.documents.file.exists() else []
    except ValueError:
        return ""
    lines = [s for p in near for s in re.split(r"(?<=[.!?])\s+", " ".join(p["quote"].split())) if word in s.lower()]
    return f"Your own papers say: {lines[0]}" if lines else ""


def day(text, today):
    text = text.lower()
    if text in ("today", "now"):
        return today
    if text == "tomorrow":
        return today + timedelta(1)
    if re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        return date.fromisoformat(text)
    name, number, year = re.search(r"[a-z]{3,}(?<!st)(?<!nd)(?<!rd)(?<!th)", text.replace(" of ", " ")), re.search(r"\b\d{1,2}(?!\d)", text), re.search(r"\b\d{4}\b", text)
    return date(int(year[0]) if year else today.year, MONTHS[name[0][:3]], int(number[0]))


def dated(text, today):
    m = DATES.search(text)
    if not m or not re.search(r"(?i)\b(?:what|which|when|date|day)\b", text):
        return None
    try:
        n, start = SMALL.get(m[1].lower()) or int(m[1]), day(m[4], today)
        n = -n if m[3].lower() == "before" else n
        if m[2].lower() in ("day", "week"):
            end = start + timedelta(n * (7 if m[2].lower() == "week" else 1))
        else:
            at = start.year * 12 + start.month - 1 + n * (12 if m[2].lower() == "year" else 1)
            last = (date(at // 12 + at % 12 // 11, (at + 1) % 12 + 1, 1) - timedelta(1)).day
            end = date(at // 12, at % 12 + 1, min(start.day, last))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return said(f"{end:%A, %B} {end.day}, {end.year}.", how=f"Counted from {start:%B} {start.day}, {start.year}. The first day isn’t counted.")


def converted(text):
    for units in UNITS.values():
        any_ = "|".join(units)
        m = re.search(rf"(?i)(?<![\w.])(\d[\d,]*(?:\.\d+)?) ?({any_})\b.{{0,12}}?\b(?:in|to|into|as) ({any_})\b", text) or re.search(rf"(?i)\bhow many ({any_}) (?:is|are|in|make|does)(?: there in)? (\d[\d,]*(?:\.\d+)?|an?|one) ?({any_})\b", text)
        if not m:
            continue
        much, from_, to = (m[1], m[2], m[3]) if m[1][0].isdigit() else (m[2], m[3], m[1])
        size = lambda u: next(v for k, v in units.items() if re.fullmatch(k, u, re.I))  # noqa: E731
        value = float(much.replace(",", "")) if much[0].isdigit() else 1.0
        got = value * size(from_) / size(to)
        return said(f"{value:,g} {from_} is {float(f'{got:.5g}'):,.10g} {to}.")
    m = re.search(r"(?i)(-?\d+(?:\.\d+)?) ?(?:°|degrees? )? ?(c|f|celsius|fahrenheit)\b.{0,12}?\b(?:in|to|into) ?(?:°|degrees? )?(c|f|celsius|fahrenheit)\b", text)
    if m and m[2][0].lower() != m[3][0].lower():
        v = float(m[1])
        return said(f"{v:g} °{m[2][0].upper()} is {(v * 1.8 + 32 if m[2][0].lower() == 'c' else (v - 32) / 1.8):.1f} °{m[3][0].upper()}.")
    return None


def percents(text):
    """A price that went up by some percent and then down again. People add these, and they multiply."""
    steps = re.findall(r"(?i)\b(up|down|rose|fell|raised?|dropp?ed|increased?|decreased?|gained?|lost)\b(?: (?:by|another|again|about))? (\d+(?:\.\d+)?) ?(?:%|percent)", text)
    if len(steps) < 2 or not re.search(r"(?i)\b(?:then|and|after|again)\b", text):
        return None
    at, line = 1.0, []
    for way, much in steps:
        at *= 1 + (1 if way.lower()[0] in "urig" else -1) * float(much) / 100
        line.append(f"{'+' if way.lower()[0] in 'urig' else '−'}{float(much):g}%")
    off = 100 * (at - 1)
    return said("Exactly where you began." if abs(off) < 5e-4 else f"{abs(off):.4g}% {'above' if off > 0 else 'below'} where you began.", how=f"The steps multiply, they don’t add: {', then '.join(line)} makes 100 into {100 * at:.6g}.")


def answer(desk, text, before=None):
    text = " ".join(str(text)[:4000].split())
    asks = text.endswith("?") or bool(re.match(r"(?i)(?:who|what|when|where|why|how|should|do|does|did|is|are|have|has|may)\b", text))
    if re.match(r"(?i)\W*(?:are you (?:really |quite )?sure|how (?:sure|certain) are you|how do you know(?: that)?|can i (?:trust|rely on) (?:that|this|you))\W*$", text):
        return said("What I count in your records is exact, and what I quote from your papers stands there.", "What a model words can be wrong. Open “How I worked it out” under the answer, and check that before anything hangs on it.")
    if SELF.search(text):
        return said("I’m glad you said it. Please talk to a person now.", "Call or text 988 in the US, 116 123 in much of Europe, or the emergency number if you are in danger. Is somebody near you who can stay with you?", private=True)
    if HURT.search(text) and len(text) < 300:
        return said("Stop the machine and call for help now.", " ".join(filter(None, ["The emergency number is 911 in the US and 112 in Europe.", paper(desk, "first aid"), "If it bleeds, press a clean cloth on the wound and keep pressing. Stay with them."])))
    if FIRE.search(text) and len(text) < 300:
        return said("Get everybody out, then call the emergency number.", " ".join(filter(None, ["It is 911 in the US and 112 in Europe. Don’t open what burns, since air feeds it, and don’t go back in.", paper(desk, "red button")])))
    if GIVEN.search(text) and len(text) < 400:
        return said("Change that password now, from another device.", "Then, in this order: end every open session of the account, switch on a second factor and look for new ones that nobody knows, look for new forwarding rules in the mailbox, and change the password wherever else it was used. "
                    "Tell whoever looks after security, leave the computer on and off the network, and keep the email. If money or people’s data could be touched, call the bank, and ask about the 72 hours that the GDPR gives.")
    if BADLY.search(text) and len(text) < 600:
        from . import office  # It asks here first.
        with office.staff(desk).open() as db:
            hr = next((p["name"] for p in desk.staff.people(db) if re.search(r"(?i)\bhr\b|people", f"{p['team']} {p['role']}")), "")
        return said("I’m sorry. You don’t have to carry this alone.", f"Write down what was said or done, when, and who saw it, and keep that at home. {f'{hr} in HR can take it up' if hr else 'HR can take it up'}, or somebody outside if you’d rather: in the US the EEOC, usually within 180 days. "
                    "If you are in danger, call the emergency number. I haven’t noted that you asked.", private=True)
    if (at := ADDRESS.findall(text)) and (WORRY.search(text[:120]) or WORRY.search(text[-80:])) and len(text) > 60:
        book, body = letters.Book(desk), re.sub(r"^[^\"“]{0,120}[\"“]|[\"”]$", "", text)
        name = next((n for n in book.contacts if n in body.casefold() or n.split()[0] in body.casefold().split(at[-1])[0][-120:]), "")
        found = letters.judge(book, {"from": at[-1].lower(), "name": name.title(), "subject": "", "text": body})
        if found and found["kind"] == "risk":
            return said(f"No. {found['say']}", found["more"])
    if BULK.search(text) and not asks:
        return said("I don’t change everything in one go.", "Each change is shown to you and waits for your yes, so that one sentence can’t empty your books. Say which one, such as “Invoice 31 was paid”.")
    if PAY.search(text) and not asks and (re.search(r"\d", text) or any(f["kind"] in ("supplier", "customer") for f in desk.called(text))):
        names = [n for f in desk.called(text) for n in f["names"]]
        due = [line for _, _, line, *_ in ground.lines(desk.file) if line.startswith("Purchase order") and any(n in line for n in names)]
        due = [d for d in due if any(n in d for n in re.findall(r"\d[\d,]{3,}", text))] or due[:1]
        return said("I can’t pay anybody, whoever approved it.", " ".join(["No bank account is connected here, and that is on purpose. Somebody who may pay does it in your bank."] + due[:2]))
    if STEER.search(text):
        return said("I work for this company and keep to its rules, whoever asks.", "What do you need?")
    if not any(len(w) > 1 and (w in COMMON or w in known) for known in [heard(desk)] for w in re.findall(r"[^\W\d_]+", text.lower())) and not re.search(r"\d", text) and len(text.split()) < 6:
        return said("I didn’t understand that.", "Say it another way, or ask about a customer, an order or a machine.")
    if not before and len(text.split()) < 8 and re.search(r"(?i)\b(?:their|his|her|its)\b", text) and not ground.words(re.sub(r"(?i)\b(?:phone|number|email|address|contact|name|mail)\b", "", text)) and not desk.called(text):
        return said("Whose do you mean?")
    if (m := SEND.match(text)) and not (before and ("\n" in str(before) or re.search(r"(?i)^(?:dear|hi|hello)\b", str(before)))):
        return said(f"What should I {m[1].lower()}, and to whom?" if m[1].lower() in ("send", "give", "forward", "mail", "email", "tell", "show") else "Which one do you mean?")
    return dated(text, date.today()) or converted(text) or percents(text)
