"""What people say to Mello about Mello itself, and the letter that they ask for first: a reminder to a customer who pays late.
It needs no model, so it is there at once. A small model took "why so long waiting?" for a question about a customer.
"""

import re
import sqlite3
import time
from contextlib import closing
from datetime import date, timedelta

from apps import business
from . import calls, office
from .known import listed

# Such a sentence is about Mello only if every word of it is one of these. One word more, such as a customer or "order", and it's work.
FILL = set("""i im ive me my mean meant you your youre yours u r are is was were am be been it its this that these so such a an the as to of for at on in with and but or just only even still
    now today really actually please hey hi hello ok okay sorry no do does did dont can cant could would will should why how what whats when because get got getting give have had need needs answer answers answering
    answered reply replying replies respond responding response responses think thinking model ai llm assistant computer mello mellobell bot thing app chat interacted used tried asked asking again always every time
    man bro all here there take takes taking took taken very too much something seem seems make makes me us we like lol""".split())
SLOW = set("slow slowly slower long longer wait waiting waited lag laggy lagging fast faster quick quicker quickly forever ages speed loading delay seconds minutes".split())
POOR = set("stupid dumb useless terrible awful garbage trash crap crappy horrible idiot idiotic pathetic nonsense ridiculous silly sucks suck annoying disappointing disappointed bad worst poor".split())
ASKS = set("why how what always so too very such meant mean forever ages faster quicker slower lag laggy lagging".split())  # "Wait" alone is something else.
WHICH = re.compile(r"(?:what|which) (?:ai )?(?:model|llm|ai) (?:are|is|do|runs?|answers?|did) ?(?:you|this|that|it|here|behind|being|running|using|used|use|working|answering|me|in|now|currently| )*$|(?:what|which) (?:model|llm|ai) (?:is )?(?:behind|in) (?:you|this|it|here)$")
YES = re.compile(r"(?:(?:yes|yeah|yep|yup|ok|okay|sure|please|go ahead|proceed|do it|do that|go on|write it|please do|alright|all right|of course|and) ?)+$")
NO = re.compile(r"(?:no|nope|nah|not now|no thanks|no thank you)$")
# Work that takes running commands, changing code or a cloud account. Said plainly, so that nobody is led around. A move of data
# is left to the design answer, and what somebody only asks about ("how do we ...") is a question, not a job for me.
CANT = re.compile(r"(?!.*\b(?:data ?base|data|records)\b)(?:(?:can|could|will|would) you |please )*(?:migrate\b.*|(?:move|deploy)\b.*\b(?:app|application|code|site|website|server|system|cloud|aws|azure)\b.*|fix\b.*\b(?:bug|code|script|web ?page|login page)\b.*|(?:write|code|build|make|develop)(?: me| us)? (?:a |an |the |our )?(?:\w+ )?(?:script|code(?! of)|website|web ?site)\b.*|set ?up\b.*\b(?:ci|cd|pipeline|server|kubernetes|cluster)\b.*)")
SAFE = re.compile(r"(?:do|does) (?:you|it|this) (?:use|need) (?:the |a )?cloud$")

LETTER = r"(?:payment |friendly |polite |short |first |second |formal |another |new )*(?:reminders?|payment requests?|dunning letters?|chasers?|follow ?ups?(?: letters?| emails?| mails?)?)"
REMIND = re.compile(rf"^(?:(?:yes|ok|okay|now|then|and|so|hi|please|can you|could you|would you|will you|i want you to|i need you to|lets|you should|how (?:do|can|should|would) (?:i|we|you)) )*(?:(?:write|draft|make|prepare|create|send|compose|generate|give|do|need|i need|we need|want|i want|get) (?:(?:me|us|them|him|her|it|up|out|a|an|the|that|those|this|some) )*{LETTER}|{LETTER})\b(?P<rest>.*)$")
CHASE = re.compile(r"^(?:(?:ok|now|then|and|please|can you|could you) )*(?:remind|chase|nudge)(?: up)? (?!me\b|us\b|myself\b)(?P<rest>.+)$")
OWING = re.compile(r"^(?:(?:please|can you|could you|now|ok|and) )*(?:(?:write|send|draft|prepare) (?:(?:an?|the) )?(?:(?:emails?|mails?|letters?|messages?|notes?) )?(?:to )?|(?:email|mail|message|write to) )(?:everyone|everybody|all|every customer|each customer|the customers|our customers|customers|whoever|those|(?:the )?people)\b.*\b(?:overdue|late|owes?|not paid|havent paid|hasnt paid|didnt pay|past due|unpaid)\b")  # An email to all who owe is a reminder, whatever it is called.
MONEY = re.compile(r"\b(?:pay|pays|paid|payment|money|invoices?|bills?|overdue|late|due|owes?|owed|them|they|him|her|it|all|every|everyone|everybody|each|customers?|debtors?|please|now|today)\b")
# In a window, such a word means something that stands there, and so does a question of a word or two.
POINTS = re.compile(r"\b(?:this|that|these|those|here|it|its|they|them|their|he|she|his|her|one|ones|above|below|shown|shows?|see|window|screen|page|lists?|rows?|columns?|first|second|third|top|bottom|other)\b")
WEEK = 7  # Days. A letter needs a day by which it is answered, and a week is what most give.


def plain(text):
    return " ".join(re.sub(r"[^\w\s]", " ", re.sub(r"['’]", "", str(text or "").casefold())).split())


def owing(text):
    return bool(OWING.match(plain(text)))


def back(desk, text, before=""):
    """The answer, or None if it's about something else. `before` is what was answered just before."""
    s = plain(text)
    if not s or len(s) > 300:
        return None
    if said := itself(desk, s):
        return {"kind": "help", "say": said, "talk": True}
    if not desk.ready():
        return None
    if OWING.match(s) and (letter := reminder(desk, "", "", None, True)):
        return letter
    if (m := REMIND.match(s) or CHASE.match(s)) and (letter := reminder(desk, m["rest"], before, CHASE.match(s), bool(re.search(r"\b(?:every ?one|every ?body|every customer|all|each|reminders|follow ?ups)\b", s)))):
        return letter
    offered = re.search(r"(?i)\breminders?\b[^.?!]*\?", str(before or ""))
    if YES.fullmatch(s) and offered:
        return reminder(desk, "", before)
    if NO.fullmatch(s) or YES.fullmatch(s) and not str(before or "").rstrip().endswith("?"):
        return {"kind": "help", "say": "All right. Nothing was written." if offered else "All right. What do you need?", "talk": True}
    return None


def points(text):
    """Whether a question asked in a window is about what stands there, and not about the records at large."""
    s = plain(text)
    return len(s.split()) < 3 or bool(POINTS.search(s))


def itself(desk, s):
    words = set(s.split())
    if WHICH.fullmatch(s):
        model = next((m for m in desk.choices()), None)
        where = "" if not model else " on this computer" if model["place"] == "here" else " on your own server" if model["place"] == "server" else ", which isn’t on this computer"
        return "I’m Mello. What your records hold, Mellobell 1.0 answers here on this computer. " + (f"For the rest I ask {model['label']}{where}." if model else "No model is set up for the rest.")
    if CANT.fullmatch(s):
        return "I can’t do that. I don’t run commands, change code or touch a cloud account. I answer from your records, say what to weigh, and get things ready for your yes."
    if calls.ASKED.fullmatch(s):
        return "Listening along is for the people who take customer calls. Give one of them a job such as customer service or sales, and it is on their screen."
    if SAFE.fullmatch(s):
        return "Your records stay on your computer. Nothing goes to a cloud unless you connect it or say yes to it."
    trade = re.search(r"\ban? (?:ai|model|llm|bot|assistant|chat|app|answer)\b", s) and not words & {"you", "your", "youre", "u"}
    if trade or not words <= FILL | SLOW | POOR:  # "How fast does an AI answer?" is a question of the trade. "You, as a model" isn't.
        return None
    if words & SLOW and words & ASKS:
        return paced(desk)
    if words & POOR and words & {"you", "youre", "u", "your", "it", "its", "this", "that", "so"} and "not" not in words:
        return "Then I got that wrong. Tell me in your own words what you wanted, and I’ll answer that."
    return None


def paced(desk):
    """Why somebody had to wait: from what was measured, never a guess."""
    at_once = "What your records hold, I say at once."
    try:
        with closing(desk.traces.open()) as db:
            last = db.execute("SELECT model, place, total, at FROM traces ORDER BY at DESC LIMIT 1").fetchone()
    except sqlite3.Error:
        last = None
    if not last or time.time() * 1000 - last["at"] > 3600_000 or last["total"] < 3000:
        return f"{at_once} Only a question that needs a model takes longer, because the model has to read first."
    seconds, here = round(last["total"] / 1000), last["place"] == "here"
    return f"My last answer took {seconds} seconds. I asked {last['model']}{' on this computer' if here else ''}, and it has to read everything before it writes. {at_once}"


def note(who, bills, money, signed):
    """The letter about what is late, as it is read here and as an email that is ready to go."""
    bills = sorted(bills, key=lambda b: b["due"])
    many, contact, address = len(bills) > 1, bills[0]["contact"], bills[0]["email"]
    numbers = [str(b["id"]) for b in bills if b["id"] != ""]  # A list that somebody brought may not number them, or say when they were made.
    head = f"{'Invoices' if many else 'Invoice'}{' ' + listed(numbers) if len(numbers) == len(bills) else ''}: payment is late"
    lines = [f"{'Invoice ' + str(b['id']) if b['id'] != '' else 'An invoice'}{' of ' + day(b['day']) if b.get('day') else ''}: {money(b['total'])}, due on {day(b['due'])}" for b in bills]
    text = "\n".join([f"Dear {contact or who},", "", "According to our records, " + ("these invoices haven’t been paid yet:" if many else "this invoice hasn’t been paid yet:"), "", *lines, *([f"Together: {money(sum(b['total'] for b in bills))}"] if many else []), "",
                      f"Please pay {'them' if many else 'it'} by {day(date.today() + timedelta(WEEK))}, or tell us what is holding it up. If you have paid already, please ignore this letter.", "", "Kind regards", *([signed] if signed else [])])
    return "\n".join([*([f"To: {address}"] if address else []), f"Subject: {head}", "", text]), {"to": address, "subject": head, "text": text, "who": who}


def reminder(desk, rest, before="", chase=None, every_=False, brought=None):
    """A letter to the customer who is meant, or to the one who owes most that is late. None if the sentence is about another reminder.
    `brought` are (bills, customers, money, how) from a list or a database, when the records hold no invoices."""
    today = date.today()
    if brought:
        bills, customers, money, how = brought
    else:
        with closing(business.connect(desk.file)) as db:
            bills, customers = business.invoices(db, status="unpaid"), [c["name"] for c in business.customers(db)]
        money, how = office.money(desk), "From your unpaid invoices."
    company = desk.ready()
    signed = "" if brought and company["sample"] else company["name"]  # Their own invoices aren't signed by the example company.
    every, late = {c: [] for c in customers}, {}
    for b in bills:
        every.setdefault(b["customer"], []).append(b)
        if b["status"] == "overdue":
            late.setdefault(b["customer"], []).append(b)
    order = sorted(late, key=lambda c: -sum(b["total"] for b in late[c]))
    named = meant(rest, every)
    if not named and rest.strip() and (chase or not MONEY.search(rest)):
        return None  # "A reminder to call the dentist" isn't a letter.
    whom = named or [c for c in meant(before, every) if c in late] or order
    say = {"kind": "known", "talk": True, "rows": [], "text": "reminder", "room": "finance", "more": "", "how": f"{how} I send nothing: the letter is yours to change and to send."}
    if not whom:
        return {**say, "say": "Nobody is late with a payment, so no reminder is needed."}
    who = max(whom, key=lambda c: sum(b["total"] for b in late.get(c, [])))
    if who not in late:
        due = min((b["due"] for b in every[who] if b["due"]), default=None)
        return {**say, "say": f"{who} isn’t late. " + (f"The next payment is due on {day(due)}." if due else "No invoice is open.")}
    if every_ and not named and len(late) > 1:  # Each gets a letter, and the one that owes most comes first.
        notes = [note(c, late[c], money, signed) for c in order]
        return {**say, "say": f"Here are {len(notes)} reminders, over {money(sum(b['total'] for all_ in late.values() for b in all_))} together: {listed(order)}.", "more": "I gave them a week to pay.", "letter": "\n\n\n".join(n[0] for n in notes), "copy": "\n\n\n".join(n[0] for n in notes),
                "press": ["Copy the letters", "Copied."], "post": [n[1] for n in notes], "label": "Open the emails"}
    mine = sorted(late[who], key=lambda b: b["due"])
    total, others = sum(b["total"] for b in mine), [c for c in (whom if len(whom) > 1 else order) if c in late and c != who]
    letter, post = note(who, mine, money, signed)
    since = (today - date.fromisoformat(mine[0]["due"])).days
    why = "" if named else ", because they owe most of what is late" if len(whom) > 1 else ""
    return {**say, "say": f"Here is the reminder to {who}{why}.", "letter": letter, "copy": letter, "press": ["Copy the letter", "Copied."], "post": post, "label": "Open the email",
            "more": f"{money(total)} is late, by up to {since} {'day' if since == 1 else 'days'}. I gave them a week to pay." + (f" {listed(others[:3])} {'is' if len(others) == 1 else 'are'} late as well." if others and not named else ""),
            "asks": [f"Write a reminder to {c}" for c in others[:3]] if not named else []}


def meant(text, names):
    """Whose name stands in the text: whole, or by its first word if only one customer has that."""
    s = f" {plain(text)} "
    whole = [n for n in names if f" {plain(n)} " in s]
    first = {}
    for n in names:
        first.setdefault(plain(n).split()[0] if plain(n) else "", []).append(n)
    return whole or [found[0] for word, found in first.items() if len(word) > 2 and len(found) == 1 and f" {word} " in s]


def day(iso):
    d = date.fromisoformat(str(iso)[:10])
    return f"{d:%B} {d.day}, {d.year}"
