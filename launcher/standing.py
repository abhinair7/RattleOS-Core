"""What Mello does without being asked again: a briefing each morning, an eye on something, a reminder on a day.

One sentence begins it and one ends it. No model is asked. What is due is worked out from the records while Mello runs, or as soon as somebody opens it
again, since a computer that is off can't tell anybody anything. Each thing is told once, and with it why. What Mello did today, what it costs and who
can see what it is told are answered here too, from what is written down and set up.
"""

from contextlib import closing
from datetime import date, datetime, timedelta
import json
import re
import secrets
import sqlite3
import threading

from apps import business
from . import known, memory, office
from .colleagues import count
from .ontology import near

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MOST, KEPT = 20, 60  # Things that go on, and what was told that is still written down.
LOCK = threading.RLock()
ONE = "|".join(d.lower() for d in DAYS)
EVERY = re.compile(rf"\b(?:every|each) (?:single )?(?P<what>(?:{ONE})(?: (?:morning|evening|afternoon))?|morning|evening|afternoon|weekday|working day|workday|day|week|hour|month|quarter|year|minute)s?\b|\b(?P<on>daily|weekly|hourly|monthly|on weekdays|on (?:{ONE})s)\b")
TIME = re.compile(r"\b(?:at|by|around|from) (?:about )?(?P<hour>\d{1,2})(?:[:.](?P<minute>\d\d))? ?(?P<half>a\.?m\b\.?|p\.?m\b\.?|o'?clock)?|\b(?P<noon>at noon)\b")
LEAD = r"(?:(?:please|mello|hey|hi|ok|okay|now|and|also|can you|could you|will you|would you|i want you to|i need you to|i'd like you to) )*"
WATCH = re.compile(rf"^{LEAD}(?:(?:tell|warn|alert|notify|ping|inform|message|call) me|let me know|give me a (?:shout|heads up)|keep an eye (?:on it )?and tell me|watch and tell me) (?P<how>when|whenever|if|as soon as|once|every time) (?P<rest>.+)$")
EYE = re.compile(rf"^{LEAD}(?:keep an eye on|watch|monitor|look after|keep track of) (?P<rest>.+)$")
REMIND = re.compile(rf"^{LEAD}(?:remind me|set (?:me )?a reminder|give me a reminder)\b(?P<rest>.*)$")
GIVE = re.compile(rf"^{LEAD}(?:(?:give|send|show|tell|bring|get|read|write|make|email|prepare|run|do|check|look at|look through|go through|report|start|begin|i want|i need|i'd like)\b(?: (?:me|us|with|on|to me))*)? ?")
BRIEF = re.compile(r"\b(?:brief(?:ing)?|overview|rundown|run ?down|what (?:needs (?:me|us|doing|attention)|matters|is (?:important|urgent|going on)|(?:do )?i (?:need|have) to (?:know|do))|(?:the )?news|update|to ?do list|agenda|priorities)\b")
WEEK = re.compile(r"\b(?:week in|the week|weekly|this week|week's|last week)\b")
# What can be watched: the words that name it, and the verbs that make it something that happens.
KINDS = {
    "invoice": (r"\b(?:invoices?|bills?|customers?|clients?|payments?|money|who)\b.*\b(?:overdue|late|past due|(?:does|do|did)(?:n't| not) pay)\b|\boverdue\b", "an invoice is overdue"),
    "paid": (r"\b(?:pays?|paid|payment (?:comes|arrives|is in)|money (?:comes|arrives|is in))\b", "an invoice is paid"),
    "stock": (r"\b(?:stock|materials?|parts?|products?|inventory|something|anything|we|shelf|warehouse)\b.*\b(?:low|out|short|below|empty|reorder\w*)\b|\b(?:stock|inventory)\b", "a material or product runs low"),
    "order": (r"\borders?\b.*\b(?:comes?|came|arrives?|is placed|gets placed|in)\b|\b(?:new|big|large) orders?\b", "an order comes in"),
    "delivery": (r"\b(?:deliver\w*|suppliers?|purchases?|purchase orders?|shipments?)\b.*\b(?:late|delayed|overdue|slips?|miss\w*)\b|\bdeliver\w*\b", "a delivery is late"),
    "stop": (r"\b(?:machines?|mill|lathe|line|press|oven|production)\b.*\b(?:stops?|stopped|down|breaks?|fails?|stands? still)\b|\bmachines?\b", "a machine stops"),
}
HAPPENS = re.compile(r"\b(?:gets?|goes|becomes?|falls?|runs?|drops?|comes?|arrives?|stops?|breaks?|fails?|pays?|(?:does|do)(?:n't| not)|slips?|turns?)\b")
END = re.compile(rf"^{LEAD}(?:stop|end|cancel|turn off|switch off|drop|delete|no more|you can stop|don't (?:send|give|tell|show|remind)|do not (?:send|give|tell|show|remind))\b(?P<rest>.*)$")
OWN = re.compile(r"^(?:what|which)\b.*\b(?:do|are|will|can) you\b.*\b(?:check|checking|watch|watching|monitor|monitoring|doing|do|look at|remind|tell me)\b.*\b(?:on your own|by yourself|without (?:me|being) ask\w*|regularly|every (?:day|morning)|automatically|for me|unasked)\b|^what (?:are you (?:watching|checking|monitoring)|(?:reminders|checks|briefings|routines) (?:do i have|are (?:there|set|on))|is (?:scheduled|set up|standing))\b|^(?:show|list)(?: me)? (?:my|the|all) (?:reminders|routines|checks|briefings)$")
DID = re.compile(r"^(?:so )?what (?:did you do|have you (?:done|been doing|been up to)|did you get done|were you (?:doing|up to))(?: for (?:me|us))?(?P<when> today| yesterday| this week| so far| lately| this morning)*$|^(?:show me |give me )?(?:your|a) (?:log|diary|record) (?:of|for) (?:today|the day)$")
ABOUT = re.compile(r"^(?:so )?what do you (?:know|remember|have (?:stored|saved|kept))(?: about (?:me|us|my company|our company))?$|^what have you (?:remembered|stored|saved|kept|learn(?:ed|t))(?: about (?:me|us))?(?: so far)?$")
SHORT = re.compile(r"\b(?:(?:keep|make) (?:your |the |all )?(?:answers?|replies|it|them|responses?) (?:short|shorter|brief|briefer|to the point)|(?:short|shorter|brief) (?:answers?|replies)|(?:answer|write|reply|talk|speak|send \w+) (?:to me )?(?:in short|shortly|briefly|in (?:a|one) sentence|in short sentences)|be (?:brief|short|briefer)|too long|(?:don't|do not) write so much|less text)\b")
LONG = re.compile(r"\b(?:longer (?:answers?|replies)|(?:more detail|answer in full|full answers?)(?: again)? (?:from now on|again|always|please)|(?:you can|you may) (?:write|say) more)\b")
COSTS = re.compile(r"\b(?:what|how much) (?:do|does|will|would) (?:it|this|that|you|mello|using you|asking you)\b.*\bcosts?\b.*(?:\b(?:me|us|use|using|ask|asking|you|question|month|run)\b|$)|\bhow (?:much|expensive) are you\b|\b(?:do|does|are|is) (?:you|there|it|this)\b.*\b(?:credits?|tokens? limit|usage limit|a limit)\b|\b(?:will|can|do) (?:i|we) run out of (?:credits?|questions|tokens)\b")
SEES = re.compile(r"\bwho (?:can|could|may|else)?\b ?.*\b(?:see|sees|read|reads|hear|hears|know|knows)\b.*\bwhat (?:i|we)\b.*\b(?:tell|say|type|ask|write|told|asked|said)\b|\bwhere (?:does|do|is|goes)\b.*\bwhat (?:i|we) (?:tell|say|type|ask|write)\b|\b(?:is|stays?) (?:this|it|that|what i (?:say|tell you|type|ask)) (?:private|confidential|between us)\b|\bdo you (?:send|share|upload|sell)\b.*\b(?:data|anything|this|what i)\b")
OFFER = re.compile(r"\bwhat (?:can|could|would) you (?:take off my (?:plate|hands|desk)|do for me(?: today| now)?$|help me with(?: today| now)?$|take over)|\b(?:take|get) (?:something|some work|work) off my (?:plate|hands|desk)\b")


def held(desk):
    try:
        said = json.loads((desk.home / "standing.json").read_text())
        return {"all": [a for a in said["all"] if a["kind"] in {"brief", "week", "ask", "remind", *KINDS}], "told": said["told"], "short": said.get("short") is True}
    except (OSError, ValueError, KeyError, TypeError):
        return {"all": [], "told": [], "short": False}


def keep(desk, state):
    new = desk.home / "standing.new"
    new.write_text(json.dumps({**state, "told": state["told"][-KEPT:]}))
    new.chmod(0o600)
    new.replace(desk.home / "standing.json")


def reply(say, more="", rows=(), how="", **rest):
    return {"say": say, "more": more, "rows": list(rows), "how": how, "room": None, "drawer": None, "id": "standing", **rest}


def plain(text):
    return " ".join(str(text).casefold().replace("’", "'").split()).strip(" .!?")


def clock(at):
    hour, minute = map(int, at.split(":"))
    return "noon" if (hour, minute) == (12, 0) else f"{hour % 12 or 12}{f':{minute:02d}' if minute else ''} {'am' if hour < 12 else 'pm'}"


def often(days, at):
    which = "Every day" if len(days) == 7 else "Every working day" if days == [0, 1, 2, 3, 4] else "Every " + known.listed([DAYS[d] for d in days])
    return f"{which} at {clock(at)}"


def when(s):
    """(the days, the time, the sentence without them), a word for what is too often or too seldom, or None."""
    m = EVERY.search(s)
    if not m:
        return None
    what = m["what"] or {"daily": "day", "weekly": "week", "hourly": "hour", "monthly": "month", "on weekdays": "weekday"}.get(m["on"], (m["on"] or "")[3:].rstrip("s"))
    if what in ("hour", "minute", "month", "quarter", "year"):
        return what
    t, day = TIME.search(s), next((i for i, d in enumerate(DAYS) if what.startswith(d.lower())), None)
    days = [day] if day is not None else [0, 1, 2, 3, 4] if what in ("weekday", "working day", "workday") else [0] if what == "week" else list(range(7))
    if what == "week" and (n := re.search(rf"\bon (?:a |the )?({ONE})\b", s)):
        days = [[d.lower() for d in DAYS].index(n[1])]
        s = s.replace(n[0], " ")
    late = "evening" in what or "afternoon" in what
    at = hour(t, late) if t else "17:00" if late else "08:00"
    rest = TIME.sub(" ", EVERY.sub(" ", s)) if t else EVERY.sub(" ", s)
    return days, at, " ".join(rest.split())


def hour(t, late=False):
    """"At 5" is five in the afternoon, since nobody means the night."""
    if t["noon"]:
        return "12:00"
    h, half = int(t["hour"]), (t["half"] or "").replace(".", "")
    h = h % 12 + 12 * (half == "pm") if half in ("am", "pm") else h + 12 if h < 7 or late and h < 12 else h
    return f"{min(h, 23):02d}:{int(t['minute'] or 0) % 60:02d}"


# What is there now, as {a key that stays the same: what is said about it}.
def there(desk, kind, read, money):
    if kind in ("invoice", "paid"):
        return {f"{kind}:{b['id']}": (f"Invoice {b['id']} to {b['customer']} over {money(b['total'])} " + (f"is overdue since {near(b['due']).removeprefix('on ')}." if kind == "invoice" else "is paid."), b["customer"], b["id"], b["total"])
                for b in read("invoices") if (b["status"] == "overdue" if kind == "invoice" else b["paid"])}
    if kind == "stock":
        low = {f"material:{m['id']}": (f"{m['name']} runs low: {m['stock']:g} {m['unit']} left, reorder at {m['reorder']:g}." + (" More is on its way." if m["on_order"] else " None is on its way."), m["name"], None, 0) for m in read("materials") if m["low"]}
        return low | {f"product:{p['id']}": (f"{p['name']} runs low: {p['stock']:,} left, reorder at {p['reorder']:,}.", p["name"], None, 0) for p in read("products") if p["low"]}
    if kind == "order":
        return {f"order:{o['id']}": (f"Order {o['id']} from {o['customer']} is in, worth {money(o['total'])}.", o["customer"], o["id"], o["total"]) for o in read("orders") if o["status"] != "cancelled"}
    if kind == "delivery":
        return {f"purchase:{p['id']}": (f"Purchase order {p['id']} from {p['supplier']} is late: {known.listed([line['material'] for line in p['lines']])}.", p["supplier"], p["id"], p["total"]) for p in read("purchases") if p["late"]}
    return {f"stop:{s['machine']}:{s['began']}": (f"{s['machine']} stands still since {s['began'][11:16]}: {s['reason'][:1].lower()}{s['reason'][1:]}.", s["machine"], None, 0) for s in read("stops") if not s["ended"]}


def fits(one, about):
    _, name, number, worth = about
    return (not one.get("who") or name == one["who"]) and (not one.get("number") or number == one["number"]) and worth >= one.get("least", 0)


def names(one):
    """What it's called when somebody asks what goes on."""
    if one["kind"] == "remind":
        return f"Remind you of “{one['what']}”"
    if one["kind"] in KINDS:
        return f"Tell you when {one['what']}"
    return {"brief": "Tell you what needs you", "week": "Sum up the week"}.get(one["kind"]) or f"Look up “{one['what']}”"


def rhythm(one):
    return f"{near(one['on']).removeprefix('on ')} at {clock(one['at'])}"[:80] if one["kind"] == "remind" else "As soon as it happens" if one["kind"] in KINDS else often(one["days"], one["at"])


def week(desk, read, money, today=None):
    """The last seven days, in the figures that people ask for on a Friday."""
    today = today or date.today()
    since = (today - timedelta(6)).isoformat()
    orders, bills = [o for o in read("orders") if o["day"] >= since and o["status"] != "cancelled"], read("invoices")
    out, came, over = [b for b in bills if b["day"] >= since], [b for b in bills if (b["paid"] or "") >= since], [b for b in bills if b["status"] == "overdue"]
    halts = [s for s in read("stops") if s["began"][:10] >= since]
    rows = [("New orders", f"{len(orders)}, {money(sum(o['total'] for o in orders))}"), ("Invoiced", f"{len(out)}, {money(sum(b['total'] for b in out))}"), ("Paid by customers", f"{len(came)}, {money(sum(b['total'] for b in came))}"),
            ("Overdue now", f"{len(over)}, {money(sum(b['total'] for b in over))}"), ("Late deliveries now", str(sum(1 for p in read("purchases") if p["late"]))), ("Machine stops", str(len(halts)))]
    say = f"In the last seven days {count(len(orders), 'order')} came in, worth {money(sum(o['total'] for o in orders))}, and customers paid {money(sum(b['total'] for b in came))}." + (f" {money(sum(b['total'] for b in over))} is overdue." if over else " Nothing is overdue.")
    return say, rows


def content(desk, one, read, money):
    """What is said when its time has come."""
    if one["kind"] == "brief":
        say, rows, _ = known.today(desk, read, money)
        return say, rows
    if one["kind"] == "week":
        return week(desk, read, money)
    found = look_up(desk, one["what"])
    return (found, []) if found else (f"I can’t find “{one['what']}” in the records any more.", [])


def look_up(desk, text):
    found = desk.asked({"text": text})
    if found["records"]:
        return found["records"][0]["text"]
    say = (known.answer(desk, text, office.reader(desk), office.money(desk), once=True) or {}).get("say")
    return say or (office.do(desk, {"do": "ask", "text": text}).get("say") if re.match(r"(?:who|what|which|how|where|when)\b", text) else None)


def last(one, now):
    """The latest moment up to now at which it was due."""
    h, m = map(int, one["at"].split(":"))
    for back in range(8):
        at = datetime.combine(now.date() - timedelta(back), datetime.min.time()).replace(hour=h, minute=m)
        if at <= now and at.weekday() in one["days"]:
            return at.isoformat(timespec="minutes")
    return ""


def due(desk, now=None):
    """What has to be told now. Each is told once, and nothing is told about what was there before somebody asked for it."""
    now, out = now or datetime.now(), []
    if not desk.ready():
        return out
    with LOCK:
        state = held(desk)
        if not state["all"]:
            return out
        read, money, stamp = office.reader(desk), office.money(desk), now.isoformat(timespec="minutes")
        for one in list(state["all"]):
            if one["kind"] == "remind":
                if f"{one['on']}T{one['at']}" <= stamp:
                    out.append({"say": f"You wanted me to remind you: {one['what']}.", "more": contact(desk, one["what"], read), "rows": [], "how": f"You asked for it {near(one['made'][:10])}."})
                    state["all"].remove(one)
            elif one["kind"] in KINDS:
                now_ = there(desk, one["kind"], read, money)
                new = [v[0] for k, v in now_.items() if k not in one["seen"] and fits(one, v)]
                if new:
                    out.append({"say": new[0] + (f" {count(len(new) - 1, 'more')[:-1] if len(new) > 2 else '1 more'} like it." if len(new) > 1 else ""), "more": "", "rows": [[n] for n in new[1:12]], "how": f"You asked me to tell you when {one['what']}."})
                one["seen"] = sorted(now_)  # What went away and comes back is news again.
            elif (at := last(one, now)) and at > max(one["last"], one["made"]):
                say, rows = content(desk, one, read, money)
                out.append({"say": f"Good morning. {say}" if one["kind"] == "brief" and now.hour < 12 else say, "more": "", "rows": [list(r) for r in rows], "how": f"You wanted this {often(one['days'], one['at']).lower().replace('monday', 'Monday')}."})
                one["last"] = at
        for told in out:
            told.update(id="standing", room=None, drawer=None, how=re.sub(rf"\b({ONE})\b", lambda m: m[0].capitalize(), told["how"]))
            state["told"].append({"at": stamp, "say": told["say"]})
        keep(desk, state)
    return out


def contact(desk, text, read):
    """How to reach whoever is named in it."""
    for f in desk.called(text):
        if f["kind"] in ("customer", "supplier") and (row := next((r for r in read(f["kind"] + "s") if r["name"] == f["names"][0]), None)):
            ways = [w for w in (row.get("phone"), row.get("email")) if w]
            return f"{row['contact'] or row['name']}: {' or '.join(ways)}." if ways else ""
    return ""


def begin(desk, state, one, say, more, **rest):
    if len(state["all"]) >= MOST:
        return reply(f"I already look after {MOST} things for you.", "End one first: say “What do you check on your own?” to see them.")
    now = datetime.now().isoformat(timespec="minutes")
    state["all"].append({"id": secrets.token_hex(4), "made": now, "last": "", **one})
    keep(desk, state)
    return reply(say, more, **rest)


def answer(desk, text, before=None, now=None):
    """The answer to a sentence about what goes on by itself, or None."""
    s, now = plain(text), now or datetime.now()
    if not s or len(s) > 300 or not desk.ready():
        return None
    with LOCK:
        return ways(desk, s, " ".join(str(text).split()).strip(" .!?"), now, held(desk))


def ways(desk, s, whole, now, state):
    if COSTS.search(s) and not re.search(r"\b(?:order|invoice|material|part|hire|shipping|build|make)\b", s):
        paid = [m["label"] for m in desk.choices() if m["place"] not in ("here", "server")]
        return reply("Nothing, however much you ask.", "I run on this computer, so there are no credits and no limit. It takes a little power, and that is all." + (f" Only {known.listed(paid)} would charge you, and I use that only if you pick it." if paid else ""))
    if SEES.search(s):
        away = [m["label"] for m in desk.choices() if m["place"] != "here"]
        return reply("Only you. What you tell me stays on this computer.", "Whoever can log in to this computer as you could open it too. A colleague sees only what you gave them." + (f" What you ask {known.listed(away)} leaves this computer, and I say so each time." if away else " Nothing goes to a model outside, because none is connected.") + (" Only what you write to me in Slack, and what I answer there, goes through Slack." if desk.slack.load() else ""))
    if ABOUT.search(s):
        facts = memory.held(desk)
        return reply(f"What you asked me to remember: {count(len(facts), 'thing')}." + (f" The latest is “{facts[0]['text'].rstrip('.')}”." if facts else " So far there is nothing."), "Say “forget” and what it is, and it’s gone for good." if facts else "Say “Remember that …”, and I keep it.", [(f["text"], near(f["day"]).removeprefix("on ")) for f in facts[:20]])
    if DID.search(s):
        return done(desk, s, now, state)
    if LONG.search(s) and state["short"]:
        keep(desk, {**state, "short": False})
        return reply("All right, I’ll say more again.")
    if SHORT.search(s) and len(s.split()) < 14:
        keep(desk, {**state, "short": True})
        return reply("Short from now on.", "Say “longer answers” to change it back.")
    if OWN.search(s):
        return listing(state)
    if (m := END.match(s)) and (said := ended(desk, state, m["rest"])):
        return said
    if OFFER.search(s):
        return offer(desk, state)
    if m := REMIND.match(s):
        return remind(desk, state, m["rest"], whole, now)
    if (m := WATCH.match(s)) and (said := watch(desk, state, m["rest"], m["how"], whole)):
        return said
    if (found := when(s)) is None:
        return watch(desk, state, m["rest"], "when", whole) if (m := EYE.match(s)) else None
    if not re.match(rf"^{LEAD}(?:give|send|show|tell|bring|get|read|write|make|email|prepare|run|do|check|look|go through|report|start|begin|i want|i need|i'd like|every|each|daily|weekly|on |a |an )", s) or s.startswith(("do we", "do i", "do they", "do our", "do the")):
        return None  # "How many orders do we get every week?" is a question.
    if isinstance(found, str):
        return reply(f"I can do that by the day or by the week, not every {found}.", "Say “every Monday at 8”, for example. Something that happens, such as a machine that stops, I tell you as soon as it does.")
    days, at, rest = found
    if re.search(r"\b(?:tell|warn|alert|let) me\b.*\b(?:when|if)\b|^check\b|^look at\b", rest) and (kind := next((k for k, (words, _) in KINDS.items() if re.search(words, rest)), None)):
        return watch(desk, state, rest, "when", whole, kind)
    what = re.sub(r"^(?:a|an|the|my|our|with|on|of|me) ", "", GIVE.sub("", rest)).strip()
    if WEEK.search(what) and not BRIEF.search(what.replace("the week", "")) or re.fullmatch(r"(?:summary|report|sum up)?(?: of)?(?: the)?(?: week)?", what) and len(days) == 1:
        say = week(desk, office.reader(desk), office.money(desk))[0]
        return begin(desk, state, {"kind": "week", "what": "the week", "days": days, "at": at}, f"{often(days, at)}, I’ll sum up the week for you.", f"Today it would be: {say}", how=HOW)
    if not what or BRIEF.search(what) or re.fullmatch(r"(?:short |quick |morning |daily )*(?:summary|report)", what):
        if any(a["kind"] == "brief" for a in state["all"]):
            state["all"] = [a for a in state["all"] if a["kind"] != "brief"]
        say = known.today(desk, office.reader(desk), office.money(desk))[0]
        return begin(desk, state, {"kind": "brief", "what": "what needs you", "days": days, "at": at}, f"{often(days, at)}, I’ll tell you what needs you first.", f"Today it would be: {say}", how=HOW)
    what = re.sub(r"^(?:(?:short |quick |full |daily |weekly |pdf )*(?:report|list|summary|overview|status|table|update)s? (?:of|on|about|with|for) )(?:all )?(?:the |our |my )?", "", what)
    if say := look_up(desk, what):
        return begin(desk, state, {"kind": "ask", "what": what, "days": days, "at": at}, f"{often(days, at)}, I’ll tell you: {what}.", f"Today it is: {say}", how=HOW)
    return None


HOW = "I say it here at that time. If this computer is off or asleep then, I say it as soon as you open me again. Say “stop” and its name to end it."


def watch(desk, state, rest, how, whole, kind=None):
    if how == "if" and not HAPPENS.search(rest) or re.match(r"(?:we|i|you) (?:can|could|should|have|are)\b", rest):  # "Tell me if we can ship order 12" is a question.
        return None
    kind = kind or next((k for k, (words, _) in KINDS.items() if re.search(words, rest)), None)
    if not kind:
        return None
    read, money = office.reader(desk), office.money(desk)
    one = {"kind": kind, "what": KINDS[kind][1], "days": [], "at": ""}
    who = next((f["names"][0] for f in desk.called(whole) if f["kind"] in {"invoice": ("customer",), "paid": ("customer",), "order": ("customer",), "delivery": ("supplier",), "stock": ("material", "product"), "stop": ("machine",)}[kind]), None)
    if number := re.search(r"\b(?:invoice|order|purchase order|bill) (?:number |no\.? )?(\d+)\b", rest):
        one.update(number=int(number[1]), what=KINDS[kind][1].replace("an invoice", f"invoice {number[1]}").replace("a delivery", f"purchase order {number[1]}").replace("an order", f"order {number[1]}"))
    elif who:
        one.update(who=who, what={"invoice": f"an invoice to {who} is overdue", "paid": f"{who} pays", "order": f"{who} orders", "delivery": f"a delivery from {who} is late", "stock": f"{who} runs low", "stop": f"{who} stops"}[kind])
    if kind == "order" and not who and not number:
        if m := re.search(r"\b(?:over|above|more than|worth|from|bigger than|larger than) [$€£]?(\d[\d,.]*)(k| thousand)?\b", rest):
            one["least"] = round(float(m[1].replace(",", "")) * (1000 if m[2] else 1) * 100)
        elif re.search(r"\b(?:big|large|huge|major|important)\b", rest):  # What is big is seen from the orders that there are: one in ten is as large.
            sums = sorted(o["total"] for o in read("orders") if o["status"] != "cancelled")
            one["least"] = sums[int(len(sums) * .9)] if len(sums) >= 10 else 0
        if one.get("least"):
            one["what"] = f"an order over {money(one['least'])} comes in"
    now_ = there(desk, kind, read, money)
    state["all"] = [a for a in state["all"] if (a["kind"], a["what"]) != (kind, one["what"])]
    is_ = [v[0] for v in now_.values() if fits(one, v)] if kind not in ("paid", "order") else []
    big = "I took that from your own orders: only one in ten is as large." if one.get("least") and "over" not in rest else ""
    return begin(desk, state, {**one, "seen": sorted(now_)}, f"I’ll tell you when {one['what']}.", " ".join(filter(None, [big, "" if not is_ else f"Already now: {is_[0]}" + (f" And {len(is_) - 1} more." if len(is_) > 1 else "")])), rows=[[i] for i in is_[1:12]] if len(is_) > 1 else [],
                 how="Each is told once. I look while I’m running, and again as soon as you open me.")


def remind(desk, state, rest, whole, now):
    s, t = rest, TIME.search(rest)
    on, at = None, hour(t) if t else None
    if m := re.search(rf"\b(?:on |next |this |coming )*({ONE})\b", s):
        on = now.date() + timedelta(([d.lower() for d in DAYS].index(m[1]) - now.weekday() - 1) % 7 + 1)
    elif m := re.search(r"\b(tomorrow|today|tonight|this (?:afternoon|evening))\b", s):
        on, at = now.date() + timedelta(m[1] == "tomorrow"), at or {"tonight": "18:00", "this evening": "18:00", "this afternoon": "14:00"}.get(m[1])
    elif m := re.search(r"\bin (an?|one|two|three|four|five|six|\d+) (minute|hour|day|week)s?\b", s):
        n = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}.get(m[1]) or int(m[1])
        then = now + timedelta(**{m[2] + "s": min(n, 1000)})
        on, at = then.date(), at or (f"{then:%H:%M}" if m[2] in ("minute", "hour") else None)
    elif m := re.search(r"\b(?:on )?(?:the )?(\d{4}-\d\d-\d\d)\b", s):
        try:
            on = date.fromisoformat(m[1])
        except ValueError:
            return reply("That day doesn’t exist.", "Which day do you mean?")
    elif m := re.search(r"\b(?:on )?(january|february|march|april|may|june|july|august|september|october|november|december) (\d{1,2})(?:st|nd|rd|th)?\b", s):
        month = ("january february march april may june july august september october november december".split()).index(m[1]) + 1
        try:
            on = date(now.year, month, int(m[2]))
            on = on if on >= now.date() else date(now.year + 1, month, int(m[2]))
        except ValueError:
            return reply("That day doesn’t exist.", "Which day do you mean?")
    elif t:
        m, on = t, now.date() + timedelta(at <= f"{now:%H:%M}")
    if not on:
        return reply("When shall I remind you?", "Say it with the day, such as “Remind me on Tuesday to call the bank”.")
    if EVERY.search(s):
        return reply("I remind you once, on one day.", "For something that repeats, say what you want to see, such as “Give me a briefing every Monday at 8”.")
    what = TIME.sub(" ", s.replace(m[0], " ", 1)) if t and m is not t else s.replace(m[0], " ", 1)
    what = re.sub(r"^(?:to|about|that|of) ", "", " ".join(what.split())).strip(" ,.")
    if not what:
        return reply("What shall I remind you of?", "Say it in one sentence, such as “Remind me on Tuesday to call the bank”.")
    if m := re.search(re.escape(what), whole, re.I):  # As it was written, with its names.
        what = m[0]
    what, at = re.sub(r"^my\b", "your", re.sub(r"\bmy\b", "your", what)), at or "08:00"
    if f"{on.isoformat()}T{at}" <= f"{now:%Y-%m-%dT%H:%M}":
        if t or on < now.date():
            return reply("That time is over already.", "Give me another one.")
        at = f"{min(now.hour + 1, 23):02d}:00"
    one = {"kind": "remind", "what": what, "on": on.isoformat(), "at": at, "days": []}
    return begin(desk, state, one, f"I’ll remind you {near(on.isoformat())} at {clock(at)}: {what}.", contact(desk, what, office.reader(desk)), how="I say it here at that time, or as soon as you open me after it.")


def listing(state):
    if not state["all"]:
        return reply("Nothing yet.", "Give me something, such as “Give me a briefing every morning at 8” or “Tell me when an invoice gets overdue”.")
    rows = [(names(a), rhythm(a)) for a in state["all"]]
    return reply(f"{count(len(rows), 'thing')}: " + "; ".join(f"{n[0].lower()}{n[1:]}, {r[0].lower()}{r[1:]}" for n, r in rows[:3]) + (f"; and {len(rows) - 3} more" if len(rows) > 3 else "") + ".", "Say “stop” and its name to end one.", rows)


def ended(desk, state, rest):
    """What is meant by "stop the morning briefing". None if nothing that goes on is meant, since "stop Mill 2" is about a machine."""
    rest = rest.strip()
    words = set(re.findall(r"[a-z0-9]+", rest)) - set("the my that this telling reminding sending giving showing watching checking me a an of to when if about all every on for you your it please any more and".split())
    own = {"brief": {"brief", "briefing", "morning", "news", "overview", "daily"}, "week": {"week", "weekly", "summary", "friday"}, "remind": {"reminder", "reminders"}, "ask": {"report", "reports", "look", "lookup"},
           "stock": {"stock", "materials", "inventory", "low"}, "invoice": {"invoices", "overdue"}, "paid": {"payments", "pays"}, "order": {"orders"}, "delivery": {"deliveries", "suppliers"}, "stop": {"machines"}}
    if re.search(r"\b(?:everything|all (?:of (?:it|them)|reminders|checks|briefings)|all)\b", rest) and re.search(r"\b(?:check|watch|remind|brief|all of|unasked|by yourself)", rest):
        gone = state["all"]
    else:
        score = {a["id"]: len(words & (own.get(a["kind"], set()) | set(re.findall(r"[a-z0-9]+", names(a).casefold())))) for a in state["all"]}
        best = max(score.values(), default=0)
        gone = [a for a in state["all"] if best and score[a["id"]] == best]
        if not gone and (words & {"briefing", "reminder", "reminders"} or re.match(r"(?:telling|reminding|watching|checking)\b", rest)):
            return reply("Nothing like that goes on.", "Say “What do you check on your own?” to see what does.")
        if not gone or not re.match(r"(?:the |my |that |all |telling|reminding|sending|giving|showing|watching|checking|me )", rest + " ") or best < 2 and not words & set().union(*own.values()) and not re.match(r"(?:telling|reminding|watching|checking)", rest):
            return None
        if len(gone) > 1:
            return reply("Which one?", "", asks=[f"Stop {'reminding me: ' if a['kind'] == 'remind' else 'telling me when ' if a['kind'] in KINDS else 'the look-up '}{a['what']}" for a in gone[:4]])
    if not gone:
        return reply("Nothing goes on at the moment.")
    keep(desk, {**state, "all": [a for a in state["all"] if a not in gone]})
    return reply(f"Done. I won’t {names(gone[0])[0].lower()}{names(gone[0])[1:]} any more." if len(gone) == 1 else f"Done. All {len(gone)} have ended.")


def done(desk, s, now, state):
    """What Mello did, from what was written down as it happened."""
    since = now.date() - timedelta(1 if "yesterday" in s else 6 if "week" in s or "lately" in s else 0)
    until, span = (now.date().isoformat() if "yesterday" in s else "9999"), "Yesterday" if "yesterday" in s else "In the last seven days" if since != now.date() else "Today"
    within = lambda at: since.isoformat() <= at < until  # noqa: E731
    with closing(business.connect(desk.file)) as db:
        changes = [(r["at"], r["result"]) for r in db.execute("SELECT at, result FROM changes WHERE at>=? ORDER BY id DESC", (since.isoformat(),)) if within(r["at"])]
    try:
        with closing(desk.traces.open()) as db:
            asked = [r[0] for r in db.execute("SELECT at FROM traces WHERE at>=?", (int(datetime.combine(since, datetime.min.time()).timestamp() * 1000),)) if within(datetime.fromtimestamp(r[0] / 1000).isoformat())]
    except sqlite3.Error:
        asked = []
    told = [(t["at"], t["say"]) for t in state["told"] if within(t["at"])]
    parts = [f"thought about {count(len(asked), 'question')}"] * bool(asked) + [f"wrote down {count(len(changes), 'change')} after a yes"] * bool(changes) + [f"told you {count(len(told), 'thing')} unasked"] * bool(told)
    if not parts:
        return reply(f"{span} nothing that I wrote down." if span != "Today" else "Nothing yet today that I had to write down.", "What I look up in your records leaves no trace.", asks=["What needs me now?"])
    rows = [(at[11:16] if since == now.date() else at[:10], what) for at, what in sorted(changes + told, reverse=True)[:12]]
    return reply(f"{span} I {known.listed(parts)}.", "", rows, "What I only look up in your records isn’t counted.")


def offer(desk, state):
    """What Mello could take over today, from what is waiting. The first can be had with a yes."""
    read, money = office.reader(desk), office.money(desk)
    late = [b for b in read("invoices") if b["status"] == "overdue"]
    can = [(f"write the {'reminder' if len({b['customer'] for b in late}) == 1 else 'reminders'} for {money(sum(b['total'] for b in late))} that is overdue", "Write a reminder to everyone who is late")] if late else []
    can += [("tell you each morning what needs you first", "Give me a briefing every morning at 8")] if not any(a["kind"] == "brief" for a in state["all"]) else []
    can += [("tell you when something runs low", "Tell me when something runs low")] if read("materials") and not any(a["kind"] == "stock" for a in state["all"]) else []
    can += [("put this month’s sales on one page", "Make me a report of this month's sales")] if read("invoices") else []
    if not can:
        return reply("Ask me anything about your work.", "A list of your customers, orders or invoices is enough to begin.")
    return reply(f"I can {known.listed([c for c, _ in can[:3]])}.", rows=[], next=can[0][1], label=can[0][0])
