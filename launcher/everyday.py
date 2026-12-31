"""The sums that people of every trade do on the back of an envelope, done right: what waiting to pay costs, what a price cut has to bring in,
what a test without failures shows, what an hour of overtime comes to. Each says what it takes for granted, since that is what changes it."""

from datetime import date
from math import ceil, log, pi
import re

N = r"(\d[\d,]*(?:\.\d+)?)"
SMALL = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "six": 6}
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MONEY = rf"[$€£]?{N}(?: ?(?:dollars|euros|pounds|usd|eur|gbp))?"


def f(x):
    return float(x.replace(",", ""))


def m(x):
    return f"{x:,.2f}".removesuffix(".00")


def pc(x):
    return (f"{100 * x:.2f}" if .9995 <= x < 1 else f"{100 * x:.1f}".removesuffix(".0")) + "%"


def terms(s):
    """2/10 net 30."""
    t = re.search(r"(\d+(?:\.\d+)?) ?(?:/|% (?:in|within)) ?(\d+)(?: days)?,? ?(?:net|n/|or net) ?/?(\d+)", s)
    if not t or not f(t[1]) < 50 or int(t[2]) >= int(t[3]):
        return None
    off, gap = f(t[1]) / 100, int(t[3]) - int(t[2])
    year, other = off / (1 - off) * 365 / gap, re.search(r"(\d+(?:\.\d+)?) ?(?:%|percent)(?! (?:in|within))", s[t.end():]) or re.search(r"(\d+(?:\.\d+)?) ?(?:%|percent)(?! (?:in|within))", s[:t.start()])
    say = f"Yes, pay early. Waiting costs {pc(year)} a year, and your money costs {f(other[1]):g}%." if other and year > f(other[1]) / 100 else f"No, wait. Waiting costs only {pc(year)} a year, less than the {f(other[1]):g}% that your money costs." if other else f"Waiting to pay costs {pc(year)} a year."
    return "finance", say, [("What you give up", f"{t[1]}% for {gap} more days"), ("Compounded", pc((1 + off / (1 - off)) ** (365 / gap) - 1) + " a year")], "It holds as long as the cash or the credit line is really there on day " + t[2] + "."


def price(s):
    """How much more has to be sold after a price cut, or how much may be lost after a rise."""
    margin, change = re.search(rf"{N} ?(?:%|percent) (?:gross |profit |contribution )?margin|margin (?:is|of|at) {N} ?(?:%|percent)", s), re.search(rf"\b(cut|lower|drop|reduc\w*|discount|rais\w*|increas\w*|put up)\b[^.?]*?{N} ?(?:%|percent)(?! (?:gross |profit |contribution )?margin)|()\b{N} ?(?:%|percent) (?:discount|off|price cut|cheaper)\b", s)
    if not margin or not change or not re.search(r"\bprices?\b|\bdiscount\b", s):
        return None
    have, by, up = f(margin[1] or margin[2]) / 100, f(change[2] or change[4]) / 100, (change[1] or "")[:4] in ("rais", "incr", "put ")
    if up:
        return "sales", f"You can lose {pc(by / (have + by))} of the pieces and still earn the same.", [("Margin before", pc(have)), ("Earned on each 100 of the old price", f"{100 * have:g}, then {100 * (have + by):g}")], "The cost of one piece stays as it is."
    if by >= have:
        return "sales", f"No volume makes up for it. A cut of {pc(by)} takes the whole margin of {pc(have)}.", [], "The cost of one piece stays as it is."
    return "sales", f"{pc(have / (have - by) - 1)} more pieces, only to earn the same.", [("Earned on each 100 of the old price", f"{100 * have:g}, then {100 * (have - by):g}")], "The cost of one piece stays as it is, and you can make that many more."


def clean(s):
    """What a test without one failure shows."""
    t = re.search(rf"\b(?:test\w*|check\w*|measur\w*|inspect\w*|tried|sampl\w*)\b[^.?]*?\b{N}\b", s)
    if not t or not re.search(r"\b(?:none|no|zero|0|not one|without (?:a|any))\b[^.?]{0,30}\b(?:fail\w*|defect\w*|errors?|broke\w*|bad|faults?|faulty)\b", s) or f(t[1]) < 2:
        return None
    n, wish = f(t[1]), re.search(r"(?:less than|below|under|at most|only) (\d+(?:\.\d+)?) ?(?:%|percent)", s)
    most = 1 - .05 ** (1 / n)
    if wish and 0 < f(wish[1]) < 100:
        p = f(wish[1]) / 100
        need = ceil(log(.05) / log(1 - p) - 1e-9)
        return "production", (f"Yes, with 95% confidence. {n:,g} without a failure show less than {pc(most)}." if most <= p else f"No. {n:,g} without a failure only show that it is less than {pc(most)}."), [(f"To promise less than {pc(p)}", f"{need:,} in a row without a failure")], "With 95% confidence, if the tested ones are like all the others."
    return "production", f"That it is less than {pc(most)}, with 95% confidence. It doesn’t show zero.", [("To show less than 1%", "299 in a row without a failure")], "If the tested ones are like all the others."


def chain(s):
    """How often everything works when each step may fail."""
    one, many = re.search(rf"\b(?:one|1|once)(?: time| call| request)? (?:in|out of) (?:every |a )?{N}|{N} ?(?:%|percent)(?: of the time| chance)?", s), re.search(rf"\b{N} (?:\w+ )?(?:calls?|steps?|requests?|stages?|parts?|tasks?|tools?|servers?|components?|machines?)\b", s)
    if not one or not many or not re.search(r"\b(?:whole|all of|entire|everything|end to end|in a row|altogether|overall)\b", s) or not re.search(r"\b(?:fail\w*|work\w*|succe\w*|right|reliab\w*|uptime|available)\b", s):
        return None
    share, n = 1 / f(one[1]) if one[1] else f(one[2]) / 100, f(many[1])
    bad = share if one[1] and re.search(r"\bfail|\bwrong|\berror", s) or not one[1] and re.search(rf"\bfail\w*[^.?]{{0,20}}{re.escape(one[0])}|{re.escape(one[0])}[^.?]{{0,20}}(?:fail|error|wrong)", s) else 1 - share
    if not 0 < bad < 1 or n < 2:
        return None
    good = (1 - bad) ** n
    return "data", f"{pc(good)} of the time.", [("Each one works", pc(1 - bad)), ("With one retry each", pc((1 - bad ** 2) ** n)), ("With two", pc((1 - bad ** 3) ** n))], "The failures have to be independent. If one outage takes them all down, retries help far less. Retry only what may safely run twice."


def hours(s):
    """What an hourly worker in the US is owed."""
    rate, worked = re.search(rf"{MONEY} (?:an|per|a) hour|\b(?:earns?|makes?|paid|gets?|rate (?:of|is)) {MONEY}", s), re.search(rf"\b{N} hours\b", s)
    if not rate or not worked or not re.search(r"\b(?:us|u\.s\.?|usa|united states|american?|overtime|california)\b", s) or not re.search(r"\b(?:owe|pay|comes? to|earn|get|due|overtime)\b", s):
        return None
    r, h = f(rate[1] or rate[2]), f(worked[1])
    over = max(0, h - 40)
    return "hr", f"{m(r * (h - over) + 1.5 * r * over)} before tax.", [(f"{h - over:g} hours at {m(r)}", m(r * (h - over)))] + ([(f"{over:g} hours at {m(1.5 * r)}", m(1.5 * r * over))] if over else []), "Federal law: one and a half times the rate above 40 hours a week. California and a few other states also count each day, and salaried exempt staff get none."


def defects(s):
    """Which of two is cheaper once the bad pieces are counted."""
    both, each = re.findall(rf"\b(?!defects?\b|bad\b|it\b)(\w+) (?:costs?|charges?|asks?|is|at|for) {MONEY}(?: each| a piece| per piece)? (?:with|and|has|at)(?: about)? {N} ?(?:%|percent)", s), re.search(rf"\b(?:defect|bad (?:part|piece|one)|failure|reject)(?: \w+)? costs?(?: us)? {MONEY}", s)
    if len(both) != 2 or not each:
        return None
    c = f(each[1])
    true = sorted((f(p) + f(d) / 100 * c, name.upper() if len(name) == 1 else name.capitalize(), f(p), f(d)) for name, p, d in both)
    return "purchasing", f"{true[0][1]}, by {m(true[1][0] - true[0][0])} a piece.", [(name, f"{m(p)} + {d:g}% of {m(c)} = {m(t)}") for t, name, p, d in true], "It counts a bad piece at what you say it costs. Late deliveries and the work of changing aren’t in it."


def leads(s):
    """How many good leads a target takes."""
    goal, deal, win = re.search(rf"\b(?:need|want|target|goal|reach|quota)\b[^.?]*?{MONEY}( ?(?:million|m|k|thousand))?\b", s), re.search(rf"\b(?:average |typical |mean )?(?:deal|order|contract|sale)(?: size| value)?(?: is| of| comes? to| at)? (?:about |around )?{MONEY}(k)?\b", s), re.search(rf"\b(?:win|close|convert)\w*(?: rate)?(?: is| of| about)? {N} ?(?:%|percent)|{N} ?(?:%|percent) (?:win|close|of (?:them|leads|deals))", s)
    if not goal or not deal or not win or not re.search(r"\b(?:leads?|opportunit\w+|prospects?|pipeline)\b", s):
        return None
    unit = {"million": 1e6, "m": 1e6, "k": 1e3, "thousand": 1e3}.get((goal[2] or "").strip(), 1)
    g, d, w = f(goal[1]) * unit, f(deal[1]) * (1e3 if deal[2] else 1), f(win[1] or win[2]) / 100
    if not 0 < w <= 1 or d <= 0:
        return None
    n = ceil(g / d - 1e-9)
    return "sales", f"{ceil(n / w - 1e-9):,} good leads.", [("Deals", f"{m(g)} / {m(d)} = {n:,}"), ("Leads", f"{n:,} / {w:.0%} = {ceil(n / w - 1e-9):,}"), ("Value of the pipeline", m(g / w))], "On average. Whatever can’t close before the end of the period doesn’t count, so start one sales cycle earlier."


def spindle(s):
    """How fast a tool turns."""
    tool, speed = re.search(rf"\b{N} ?(mm|inch|in)\b", s), re.search(rf"\b{N} ?(m/min|meters? (?:per|a) minute|metres? (?:per|a) minute|sfm|ft/min|feet (?:per|a) minute)", s)
    if not tool or not speed or not re.search(r"\b(?:mill|drill|cutter|tool|lathe|turn|spindle|rpm|bore|reamer)\b", s):
        return None
    d, v = f(tool[1]) * (1 if tool[2] == "mm" else 25.4), f(speed[1]) * (1 if speed[2][0] == "m" else .3048)
    n = 1000 * v / (pi * d)
    rows, bite = [("Speed at the edge", f"{v:g} m/min"), ("Diameter", f"{d:g} mm")], re.search(rf"\b{N} (?:teeth|flutes?|edges)\b.*?{N} ?mm (?:per|a|each) tooth|{N} ?mm (?:per|a|each) tooth.*?\b{N} (?:teeth|flutes?|edges)\b", s)
    if bite:
        a, b = [f(x) for x in bite.groups() if x]
        rows.append(("Feed", f"{n * a * b:,.0f} mm/min"))
    return "production", f"About {n:,.0f} turns a minute.", rows, "1,000 x cutting speed / (pi x diameter). If the spindle can’t turn that fast, run it at its limit and lower the feed by the same share."


def worn(s):
    """What a machine costs this year, straight line."""
    cost, life = re.search(rf"\b(?:bought|purchased|paid|costs?|machine|price)\b[^.?]*?{MONEY}", s), re.search(r"\b(\d+) years?\b", s)
    day = re.search(rf"\b(?:on|in|since) ({'|'.join(MONTHS)})[a-z]*(?: (\d{{1,2}}))?\b", s)
    if not cost or not life or not day or not re.search(r"\b(?:use|depreciat\w*|write\w* off|lasts?|cost this year|life)\b", s) or not 0 < int(life[1]) <= 60:
        return None
    x, y, left = f(cost[1]), int(life[1]), 13 - MONTHS[day[1]] - (day[2] is not None and int(day[2]) > 15)
    return "finance", f"{m(x / y * left / 12)} this year.", [("A full year", f"{m(x)} / {y} = {m(x / y)}"), ("This year", f"{left} of 12 months")], "Straight line, no value left at the end, and a business year that ends in December. Tax may allow another way, often faster."


def memory(s):
    """What a language model takes up."""
    size, bits = re.search(r"\b(\d+(?:\.\d+)?) ?b(?:illion)?\b(?: parameters?)?", s), re.search(r"\b(\d+)[ -]?bits?\b|\b(?:int|fp|q)(\d+)\b", s)
    if not size or not re.search(r"\bmodel\b|\bllm\b|\bparameters\b", s) or not re.search(r"\b(?:memory|ram|vram|gb|fit|gpu|big|room|run)\b", s):
        return None
    b, x = int(next(g for g in bits.groups() if g)) if bits else 16, f(size[1])
    if b not in (1, 2, 3, 4, 5, 6, 8, 16, 32):
        return None
    w = x * b / 8
    return "ai", f"About {w:,.3g} GB for the weights, and {1.2 * w:,.0f} GB or more in use.", [(f"{k}-bit", f"{x * k / 8:,.3g} GB") for k in (4, 8, 16) if k != b], "Billions of parameters x bits / 8. The context and the runtime come on top, about a fifth at a few thousand tokens and far more with long texts or many people at once."


def runway(s):
    """How long the money lasts."""
    cash, burn = re.search(rf"\b(?:have|cash|bank|left|raised|with)\b[^.?]*?{MONEY}( ?(?:million|m|k|thousand))?\b", s), re.search(rf"\b(?:burn\w*|spend\w*|lose|losing|costs?)\b[^.?]*?{MONEY}( ?(?:million|m|k|thousand))?(?: \w+)? (?:a|per|each|every) month", s)
    if not cash or not burn or not re.search(r"\b(?:how long|runway|last|run out|months)\b", s) or cash[1] == burn[1]:
        return None
    unit = lambda u: {"million": 1e6, "m": 1e6, "k": 1e3, "thousand": 1e3}.get((u or "").strip(), 1)  # noqa: E731
    left = f(cash[1]) * unit(cash[2]) / (f(burn[1]) * unit(burn[2]))
    at = date.today().year * 12 + date.today().month - 1 + int(left)
    return "finance", f"{left:.1f} months, until about {date(at // 12, at % 12 + 1, 1):%B %Y}.", [], "If what goes out and comes in stays as it is. Raising money or cutting costs takes about six months to show, so act while there is that much left."


def busy(s):
    """Why nobody should fill a machine, or a team, to the brim."""
    load = re.search(rf"\bbusy\b[^.?]{{0,20}}?{N} ?(?:%|percent)|{N} ?(?:%|percent)[^.?]{{0,20}}\b(?:busy|utili[sz]\w*|loaded|load|capacity)\b|\b(?:utili[sz]ation|load)\b[^.?]{{0,16}}{N} ?(?:%|percent)", s)
    if not load or not re.search(r"\b(?:more|100|full\w*|fill|take on|raise|increase|should|too)\b", s):
        return None
    now = f(next(g for g in load.groups() if g)) / 100
    if not .3 <= now < 1:
        return None
    wait = lambda x: x / (1 - x)  # noqa: E731
    rows = [(f"Busy {x:.0%} of the time", f"a job waits about {wait(x):.1f} times as long as it takes") for x in dict.fromkeys((now, .9, .95, .99)) if x >= now]
    return "production", ("No. " if now >= .75 else "A little more is fine, but never all of it. ") + "Close to 100% the queue grows without end.", rows, "One machine, with jobs that come and last at random. The steadier the work, the shorter the wait. Take more only where the work is steady, or where nobody minds waiting."


def churn(s):
    """A share that leaves each month, over a year. Three percent a month is not 36 a year."""
    m = re.search(r"(\d+(?:\.\d+)?) ?(?:%|percent)[^.?]{0,30}?(?:a|per|each|every) month|monthly[^.?\d]{0,30}(\d+(?:\.\d+)?) ?(?:%|percent)", s)
    if not m or not re.search(r"\bchurn\w*|\b(?:leav\w*|los[et]\w*|cancel\w*|quit\w*)\b", s) or not re.search(r"\b(?:years?|yearly|annual\w*)\b", s):
        return None
    rate = f(m[1] or m[2]) / 100
    if not 0 < rate < 1:
        return None
    return "finance", f"{pc(1 - (1 - rate) ** 12)} a year.", [("Still there after 12 months", pc((1 - rate) ** 12)), ("A customer stays for", f"about {1 / rate:.0f} months on average")], "Each month takes its share of those who are left, so twelve months aren’t twelve times one."


def storage(s):
    """How large a battery has to be for so much power over so many hours."""
    p, h, v = re.search(r"(\d+(?:\.\d+)?) ?(k?)w(?:atts?)?\b(?!h)", s), re.search(r"(\d+(?:\.\d+)?) ?(?:hours?|hrs?|h)\b", s), re.search(r"(\d+(?:\.\d+)?) ?v(?:olts?)?\b", s)
    if not p or not h or not re.search(r"\bbatter", s) or re.search(r"\d ?m?ah\b", s):
        return None
    need = f(p[1]) * (1000 if p[2] else 1) * f(h[1])
    rows = [("Energy that is used", f"{need:,.0f} Wh"), ("With 20% left in it", f"{need / .8:,.0f} Wh")]
    return "production", f"At least {need / .8:,.0f} Wh" + (f", which is {need / .8 / f(v[1]):,.1f} Ah at {f(v[1]):g} V." if v else "."), rows, "A battery that is emptied to the end ages fast, so a fifth stays in it. Cold and an inverter cost more on top."


ALL = (churn, storage, busy, terms, price, clean, chain, hours, defects, leads, spindle, worn, memory, runway)


def answer(text):
    s = " ".join(str(text).lower().replace("’", "'").split())
    if len(s) > 600 or not re.search(r"\d", s):
        return None
    for one in ALL:
        try:
            if done := one(s):
                return {"id": one.__name__, "room": done[0], "say": done[1], "rows": done[2], "how": done[3]}
        except (ValueError, OverflowError, ZeroDivisionError, KeyError):
            continue
    return None
