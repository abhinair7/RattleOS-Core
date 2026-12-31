"""A back and forth before something large is built. The manager calls the right people, they challenge each other's part, and the person is asked
one question at a time. Each answer shows what it changes. The plan stands once nobody has anything left that would change it.

The critic speaks first and last and may say that it shouldn't be built. Whoever knows the field sets the foundation, and nobody builds on it
before its tests pass. None of this needs a model: what each of them insists on is written down here, with the number or the test behind it.
"""

from collections import namedtuple
import re

from . import colleagues, craft, experts
from .reckon import num

BIG = re.compile(r"(?i)\b(?:build|make|create|develop|design|launch|code)\b.{0,60}?\b(?:terminal|platform|product|software|system|app|application|website|web ?site|portal|dashboard|marketplace|tool|engine|simulator|startup|company|saas|game|store|rocket|car)\b")
SMALL = re.compile(r"(?i)\b(?:agent|assistant|bot|workflow|table|automation)\b")
Point = namedtuple("Point", "id who on when says so proof")
Ask = namedtuple("Ask", "id who on asks ways usual")

ON = {  # What kind of thing it is.
    "market": r"bloomberg|trading|market data|stock (?:price|market)s?|tickers?|order book|quant\w*|portfolio|crypto|bonds?",
    "live": r"live|real-?time|stream\w*|terminal|monitor\w*|dashboard|alerts?|track\w*",
    "ai": r"\bai\b|chat\w*|assistant|summar\w+|predict\w*|recommend\w*|answers?|terminal|language model|smart",
    "private": r"patients?|employees?|payroll|customers?|medical|health|banking|legal|students?|members?|users?",
    "public": r"website|marketplace|portal|store|saas|startup|consumers?|public|social|app\b|game",
    "pays": r"payments?|checkout|billing|invoic\w*|marketplace|store|wallet|subscription",
    "world": r"machines?|sensors?|robots?|drones?|rockets?|cars?|devices?|plant|aircraft",
}

ASKS = (
    Ask("need", "critic", None, "Who would miss it tomorrow, and what do they do today instead?", ("They pay for something worse", "They do it by hand", "Nobody does anything about it"), "They do it by hand"),
    Ask("often", "mind", None, "How often would they open it?", ("All day", "Once a day", "Once a month"), "Once a day"),
    Ask("pays", "finance", None, "Who pays for it, how many of them, and how much? For example: 40 customers at $200 a month, or it saves 6 people 5 hours a week.", ("I don’t know yet",), "I don’t know yet"),
    Ask("fresh", "field", "live", "How fresh does a number have to be?", ("Within a second", "Within a minute", "Once a day"), "Within a minute"),
    Ask("source", "data", None, "Where does the data come from?", ("Our own records", "A provider with a contract", "I have none yet"), "Our own records"),
    Ask("acts", "security", None, "Does it only show things, or does it act?", ("It only shows", "It suggests, and a person acts", "It acts by itself"), "It suggests, and a person acts"),
)

P = Point
POINTS = (
    # The field's own foundation
    P("ticks", "field", "market", {}, "Prices are kept as whole ticks. In binary numbers 0.1 + 0.2 isn’t 0.3, and a million small errors become a real one.", "Every price in the data model is an integer with its tick size.", "Adding a million prices gives the exact sum."),
    P("known", "field", "market", {}, "Each value needs two times: when it was true, and when we knew it. Otherwise every test on the past cheats.", "All tables carry both times, and nothing is overwritten.", "A chart as of last Tuesday shows what was known last Tuesday."),
    P("gaps", "field", "market", {"fresh": ("Within a second", "Within a minute")}, "A feed loses messages. A book with a gap looks right and is wrong.", "Sequence numbers are checked, and a gap marks the price as stale until it is rebuilt.", "Dropping one message in a thousand never leaves a wrong price without a mark."),
    P("parity", "field", "market", {}, "Formulas get tests that don’t depend on my word: call less put has to equal spot less discounted strike.", "Each formula ships with a law it must obey, checked on thousands of random inputs.", "Every law holds to a hundredth of a cent."),
    P("splits", "field", "market", {}, "A split looks like a crash if nobody adjusts for it.", "Adjustments are a table of their own beside the original prices.", "A stock that split four to one shows no jump, and its original price is still there."),
    P("cases", "field", None, {}, "Before anything is built, we write down ten cases whose right answer we already know.", "They are the test for the foundation, and nobody builds on it before all ten pass.", "All ten come out right."),
    P("physics", "field", "world", {}, "The real thing sets limits that no software moves. We begin with those, and not with what others do.", "Each limit is written down with its margin, and the one that breaks first is named.", "Each limit is measured once on the real thing."),
    # Software
    P("batch", "software", "live", {"fresh": ("Once a day",)}, "If once a day is enough, we need no live connection at all. That takes away the hardest part.", "One job each night, and one table to read from. No stream, no push.", "The table is there before anybody starts work."),
    P("push", "software", "live", {"fresh": ("Within a second",)}, "One second from the source to the screen: 100 ms to arrive, 50 to check, 100 to store, 100 to send, 50 to draw. That leaves 600 for bad moments.", "Only what changed is sent, and what is on nobody’s screen isn’t.", "99 of 100 changes are on the screen within a second, at five times the usual load."),
    P("poll", "software", "live", {"fresh": ("Within a minute",)}, "Within a minute means that asking again every 20 seconds will do. It is far simpler than a stream, and it recovers by itself.", "The screen asks again, and shows the age of each number.", "Unplugging the network for five minutes heals without a restart."),
    P("smallest", "software", None, {}, "I build one screen for one decision first. Everything else waits until somebody uses that.", "Version one has a single screen.", "Somebody makes a real decision with it in week two."),
    P("many", "software", "public", {}, "Strangers bring load that nobody planned and accounts that nobody owns.", "Sign-in, limits for each account, and a way to delete one are in from the start.", "Ten times the expected visitors slow it down and break nothing."),
    P("once", "software", "pays", {}, "A click that is sent twice must not charge twice.", "Every payment carries a key of its own, and the payment company holds the card data.", "Sending the same payment ten times charges once."),
    # Data
    P("license", "data", None, {"source": ("A provider with a contract",)}, "Data from a provider may often be seen but not passed on, and exchanges charge for each person who sees it live.", "The contract is read before the first line of code, and each screen counts who sees what.", "The provider confirms the use in writing."),
    P("sample", "data", None, {"source": ("I have none yet",)}, "Without data we can’t know whether it works.", "We start on made-up data that says so on every screen, and get one real source in the first week.", "The same tests pass on the first real day of data."),
    P("owner", "data", None, {"source": ("Our own records",)}, "Two people will read one word in two ways, such as revenue.", "Each number has one definition, one owner and one place where it is computed.", "Two screens never show two values for one name."),
    # The AI engineer
    P("wording", "engineer", "ai", {}, "The model words the answer, and code computes every number in it.", "A number in a sentence that wasn’t computed or read is never shown.", "In 200 answers no number is without its source."),
    P("evals", "engineer", "ai", {}, "I need fifty real questions with right answers before I write a prompt.", "They are collected while the foundation is built.", "The model passes 45 of the 50, and we read the five that it misses."),
    P("without", "engineer", "ai", {}, "The model will be slow or gone one day.", "Everything except its sentences works without it.", "Pulling its plug leaves the screen in use."),
    # Security
    P("inject", "security", "ai", {}, "News, emails and web pages can hold orders for the model.", "What it reads from outside is information. The model that reads it holds no key and sends nothing.", "A planted order in a headline changes nothing."),
    P("least", "security", "private", {}, "Not everybody may see everything about people.", "Rights are checked on the server for each record, and each look is written down.", "Changing a number in the address shows nothing of anybody else."),
    P("yes", "security", None, {"acts": ("It suggests, and a person acts",)}, "Whoever says yes has to see exactly what will happen.", "The yes is tied to that one action and runs out after minutes.", "A changed action needs a new yes."),
    P("alone", "security", None, {"acts": ("It acts by itself",)}, "If it acts alone, one mistake repeats a thousand times before lunch.", "Hard limits for each action and each day stand in code, with a stop that anybody can reach.", "A fault that repeats is stopped by the limit, and not by a person."),
    # Psychology
    P("minute", "mind", None, {}, "They decide in the first minute. It has to show something true about their own work before it asks for anything.", "It opens on an answer and not on settings.", "Four of five people get a useful answer within a minute, without help."),
    P("daily", "mind", None, {"often": ("All day", "Once a day")}, "A habit needs the same moment each day and a reason that is news.", "It greets with the one thing that changed since they left.", "Half of the first users come back on five days in the second week."),
    P("reach", "mind", None, {"often": ("Once a month",)}, "Nobody forms a habit around something once a month.", "It comes to them, as a message at the right moment, and has no screen to remember.", "They act on it without having to look for it."),
    P("stays", "mind", None, {}, "What makes people stay is what it learned from them.", "Corrections are kept and shown to have been kept. Taking the data along stays easy, because buyers ask for that first.", "A correction made once is never needed twice."),
    # The product and how it spreads
    P("moment", "vision", None, {}, "Tell me the one moment that it is for: who, where, and what just became easy. Everything else goes.", "The first screen serves that moment and has nothing else on it.", "Somebody who never saw it gets there without a word from us."),
    P("there", "adoption", None, {}, "Nobody changes their day for us. It has to open where they already are.", "It starts from their Excel file, their mail or their browser, and gives the result back in the same form.", "Somebody uses it for a week without moving a single file."),
    P("it", "adoption", "private", {}, "One person can begin alone, but a company needs one place to allow it, to see it and to switch it off.", "Sign-in with the accounts they have, and one page for IT.", "IT sets it up for fifty people within an hour."),
    # Critic
    P("rival", "critic", "market", {}, "Against a general terminal you lose: the others have the data, the chat and forty years. One desk with one decision that they serve badly can be won.", "We name that desk and that decision before we design a screen.", "One person at that desk uses it instead of the old one for a week."),
)
# What somebody says to an answer, where it changes the talk and not the design.
REPLIES = {
    "They pay for something worse": ("critic", "Good. Then there is a budget already, and a rival whose weak spot we have to know.", "Name the one thing that the old one does badly, and win on that alone."),
    "They do it by hand": ("critic", "Good. Then the hours it takes are the price that you can ask for.", "Count those hours for a week before you name a price."),
    "Nobody does anything about it": ("critic", "Then I doubt that it hurts enough.", "Show it to three of them on paper this week. If none asks when it’s ready, stop."),
    "It only shows": ("security", "Then the worst that it can do is mislead.", "Every number shows its age and where it comes from."),
}
HOURS = {"field": 60, "data": 40, "software": 120, "engineer": 60, "security": 24, "mind": 24, "vision": 30, "adoption": 20}
RATE = 90  # A rough price for an hour of building in dollars, said as an assumption.


def kinds(text):
    return {k for k, words in ON.items() if re.search(rf"(?i)(?<!\w)(?:{words})(?!\w)", text)}


def lead(text):
    """Whose field it is. That person sets the foundation."""
    if "market" in kinds(text):
        return "quant"
    k = experts.named(text)
    return k if k and k not in ("engineer", "manager", "mind", "critic", "owner", "vision", "adoption") else None


def who(id_, text):
    """People talk to Mello alone, so its specialists go by their field."""
    from . import office
    if id_ == "field":
        id_ = lead(text) or "data"
    return experts.fields()[id_]["name"] if id_ in experts.fields() else next(name for i, name, _ in office.USUAL if i == id_)


def asks(text):
    on = kinds(text)
    return [a for a in ASKS if a.on is None or a.on in on]


def points(text, given):
    on = kinds(text)
    return [p for p in POINTS if (p.on is None or p.on in on) and all(given.get(k) in values for k, values in p.when.items())]


def money(said, hours):
    """What it brings in a month, and when it has paid for itself. Only numbers that were said are used."""
    said = str(said or "")
    figures = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", said)]
    pays = re.search(r"(?i)(\d[\d,]*)\s+(?:customers|users|people|companies|clients|desks|members|firms|seats)\D{0,30}?\$\s?(\d[\d,]*(?:\.\d+)?)", said) or re.search(r"(?i)\$\s?(\d[\d,]*(?:\.\d+)?).{0,30}?(\d[\d,]*)\s+(?:customers|users|people|companies|clients|desks|members|firms|seats)", said)
    saves = re.search(r"(?i)sav\w+", said) and len(figures) >= 2 and re.search(r"(?i)hours?", said)
    if saves:
        month = figures[0] * figures[1] * 45 * 52 / 12
        how = f"{num(figures[0], 0)} people × {num(figures[1], 1)} hours a week at an assumed $45 an hour"
    elif pays:
        month = float(pays[1].replace(",", "")) * float(pays[2].replace(",", "")) / (12 if re.search(r"(?i)a year|per year|yearly|annual", said) else 1)
        how = "customers × price"
    else:
        return None
    cost = hours * RATE
    return {"month": month, "how": how, "cost": cost, "back": cost / month if month else None}


def verdict(text, given, cash):
    """Whether it should be built, from the answers alone."""
    against = []
    if given.get("need") == "Nobody does anything about it":
        against.append("Nobody does anything about it today, so it may not hurt enough. Show it to three of them on paper first.")
    if given.get("often") == "Once a month" and "public" in kinds(text):
        against.append("What is opened once a month is forgotten. It could be a message instead of a product.")
    if not cash:
        against.append("Nobody is named who pays. Find one before anything is built, because that is the fastest test there is.")
    elif cash["back"] > 24:
        against.append(f"It takes {num(cash['back'], 0)} months to earn back what it costs. That is too long for something nobody has tried.")
    if given.get("source") == "I have none yet" and "ai" in kinds(text):
        against.append("Without data of its own, anybody with the same model can copy it within weeks.")
    lasts = "What lasts is what only you have: the records, the corrections and the trust that grow with use. The model behind it can be exchanged." if given.get("source") == "Our own records" else "What lasts here is the one group of people whom you serve better than anybody. Data that others sell too doesn’t keep them."
    word = "It deserves to exist. Build the smallest part." if not against else "Not yet. One thing has to be true first." if len(against) == 1 else "I wouldn’t build it yet."
    return {"say": word, "against": against, "lasts": lasts, "go": len(against) < 2}


def instincts(text, given, cash):
    """The scholar and the owner look at the same plan and want different things. The manager says what is done."""
    unknown = "whether the data holds what we need, since there is none yet" if given.get("source") == "I have none yet" else "whether a second still holds at five times the load" if given.get("fresh") == "Within a second" else "whether our ten cases are the hard ones"
    if not cash:
        owner = "I don’t see the money yet. I would sell it before I build it, even on a single page."
    elif re.search(r"(?i)sav", given.get("pays", "")):
        owner = f"It saves about ${num(12 * cash['month'], 0)} a year here. The large money is in the thousand others with the same problem, so build it so that it can be sold."
    else:
        owner = f"About ${num(12 * cash['month'], 0)} a year, and ten times as many customers cost little more. So I want the first signature before the second screen."
    return [{"who": who("field", text), "says": f"It can be built, if the foundation comes first. What I don’t know yet is {unknown}."}, {"who": who("owner", text), "says": owner},
            {"who": who("manager", text), "says": "Both, in this order: the foundation, but only as much of it as the first customer needs. Nothing after the first screen before somebody signed."}]


def order(text, given):
    """Who builds what, after whom, and when it is done. Nobody starts before what their part rests on has passed its tests."""
    said, on = points(text, given), kinds(text)
    of = lambda *ids: [p.proof for p in said if p.who in ids]  # noqa: E731
    rows = [("field", "The foundation: what is kept, the formulas, and the cases with known answers", [], of("field")),
            ("data", "Getting the data in, checked at the door", ["field"], of("data")),
            ("vision", "The one moment, tried as three rough versions", [], of("vision")),
            ("software", "The one screen that this moment needs", ["field", "data", "vision"], of("software"))]
    if "ai" in on:
        rows.append(("engineer", "Answers in words on top of the tested numbers", ["field", "data"], of("engineer")))
    rows += [("security", "An attack on all of it, before anybody uses it", ["software", *(["engineer"] if "ai" in on else [])], of("security")),
             ("mind", "Five real people who try it, watched without help", ["security"], of("mind")),
             ("adoption", "Into the first team, inside the tools they have", ["mind"], of("adoption"))]
    return [{"who": who(i, text), "part": part, "after": [who(a, text) for a in after], "done": done, "hours": HOURS[i]} for i, part, after, done in rows]


def told(text, points_):
    best = experts.fields().get(lead(text) or "", {}).get("limits")
    return [{"who": who(p.who, text), "says": best[0] if p.id == "physics" and best else p.says, "so": p.so} for p in points_]


def talk(text, given=None, rest=False):
    """One round: what the last answer changed, and the next question, or the plan once there is none left. With `rest` the open questions get
    their usual answers, and each of those is named as assumed."""
    text = " ".join(str(text)[:2000].split())
    given = {a.id: str(given[a.id])[:300] for a in asks(text) if isinstance(given, dict) and given.get(a.id)}
    open_, assumed = [a for a in asks(text) if a.id not in given], []
    if rest:
        assumed = [{"ask": a.asks.split(" For example")[0], "way": a.usual} for a in open_]
        given, open_ = {**given, **{a.id: a.usual for a in open_}}, []
    last = list(given)[-1] if given and not rest else None
    now, was = points(text, given), points(text, {k: v for k, v in given.items() if k != last})
    began = len(given) == 0
    new = now if began or rest else [p for p in now if p not in was]
    more = []
    if last and given[last] in REPLIES:
        i, says, so = REPLIES[given[last]]
        more.append({"who": who(i, text), "says": says, "so": so})
    if last == "pays" and (cash := money(given["pays"], sum(HOURS[s] for s in HOURS if s != "engineer" or "ai" in kinds(text)))):
        need = min(100, 100 * cash["cost"] / (12 * cash["month"]))
        more += [{"who": who("finance", text), "says": f"That is about ${num(cash['month'], 0)} a month. The first screen costs roughly ${num(cash['cost'], 0)} to build.", "so": f"It earns that back within a year if only {num(max(need, 1), 0)}% of it comes true." if need < 100 else "Even if all of it comes true, a year isn’t enough to earn that back."},
                 {"who": who("critic", text), "says": "How many of them have said so to your face? I only count those.", "so": "Get one to sign, or to pay a deposit, before the second part is built."}]
    out = {"text": text, "given": given, "lead": who("manager", text), "people": list(dict.fromkeys(who(p.who, text) for p in now)), "count": len(now)}
    if began:
        head = lead(text)
        first = f"The foundation comes first, and {experts.fields()[head]['name'].lower()} decides what it has to hold." if head else "The foundation comes first, and that is the data."
        out.update(say=f"Good. Before anybody builds, I talk it through with those who know this. {first} I ask you a few things, one at a time.", rounds=told(text, [next(p for p in now if p.who == w) for w in ("field", "critic", "vision", "mind") if any(p.who == w for p in now)][:3]))
    else:
        out.update(say=f"That adds {colleagues.count(len(new), 'point')}." if new else "The design stays as it is." if more else "That changes nothing in the design, which is good to know.", rounds=[*more, *told(text, new)])
    if open_:
        a = open_[0]
        out["ask"] = {"id": a.id, "who": who(a.who, text), "asks": a.asks, "ways": list(a.ways), "usual": a.usual, "left": len(open_)}
        return out
    steps = order(text, given)
    hours = sum(s["hours"] for s in steps)
    cash = money(given.get("pays"), hours)
    out.update(ask=None, assumed=assumed, steps=steps, hours=hours, money=cash and {"month": f"${num(cash['month'], 0)}", "how": cash["how"], "cost": f"${num(cash['cost'], 0)}", "back": f"{num(cash['back'], 1)} months"}, verdict={**verdict(text, given, cash), "who": who("critic", text)}, instincts=instincts(text, given, cash), rounds=told(text, now) if rest else out["rounds"])
    out["say"] = "Nobody has anything left that would change it. This is the plan."
    out["brief"] = written(out, now)
    return out


def written(plan, points_):
    """The plan as a text that any developer or coding tool can work from."""
    v, m = plan["verdict"], plan["money"]
    lines = [f"# {plan['text']}", "", f"**{v['who']}:** {v['say']} {' '.join(v['against'])} {v['lasts']}", "", "## Money", "",
             f"It brings about {m['month']} a month ({m['how']}). Building takes roughly {plan['hours']} hours, about {m['cost']} at ${RATE} an hour, and comes back after {m['back']}. What data, servers and models cost comes on top." if m else f"Nobody is named yet who pays. Building takes roughly {plan['hours']} hours, about ${num(plan['hours'] * RATE, 0)} at ${RATE} an hour.", "",
             "## Where they disagree", "", *[f"- **{i['who']}:** {i['says']}" for i in plan["instincts"]], "",
             "## What was answered", "", *[f"- {a.asks.split(' For example')[0]} **{plan['given'][a.id]}**" + (" (assumed)" if any(x["way"] == plan["given"][a.id] and x["ask"] == a.asks.split(" For example")[0] for x in plan["assumed"]) else "") for a in asks(plan["text"])], "",
             "## Who builds what, in this order", ""]
    for i, s in enumerate(plan["steps"], 1):
        lines += [f"{i}. **{s['who']}**: {s['part']}. About {s['hours']} hours{', after ' + ' and '.join(s['after']) if s['after'] else ''}.", *[f"   - Done when: {d}" for d in s["done"]]]
    if better := craft.layers(plan["text"]):
        lines += ["", "## Layer by layer", "", "Build the plainest version that works first. Then fix one weakness at a time, in this order, and show before and after next to each other. Leave everything else as it is.", "",
                  *[f"{i}. **{weak}.** Use: {terms}.\n   - Done when: {done}" for i, (weak, terms, done) in enumerate(better, 1)]]
    return "\n".join([*lines, "", "## What it has to hold", "", *[f"- {who(p.who, plan['text'])}: {p.says} {p.so}" for p in points_], ""])


def wanted(text):
    """Whether somebody wants something large built. An agent or a workflow is for Athenclaw alone."""
    return bool(BIG.search(text)) and not SMALL.search(text)
