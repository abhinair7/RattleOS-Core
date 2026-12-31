"""What the company's own papers say about a plan, before anybody acts on it.

Somebody asks "Should we buy the press for $8,400?". This reads the papers at that moment, finds the sentences that bind such a deed, compares the
amounts, and says yes, no or not yet, with the sentence and what it assumed. Whoever disagrees can argue: it looks for an exception in the same paper
and changes its mind if one fits. No model is needed, and a paper is only quoted and never obeyed.
"""

from contextlib import closing
import re
import time

from apps import search
from .factcheck import sentences

ASKS = re.compile(r"(?i)\b(?:should|shall|can|may|could) (?:i|we)\b|\blet(?:['’]s| us)\b|\b(?:i|we)(?:['’](?:m|re|ll|d)| am| are| will| want| would| plan)\b.{0,20}\b(?:to|like|going|about|buy|order|hire|send|give)\b|\bis it (?:ok|okay|fine|allowed|legal)\b|\bam i allowed\b|\bdo you (?:agree|think (?:i|we) should)\b")
DEEDS = {  # What somebody does, and the words that papers use for it.
    "buy": (r"buy\w*|bought|order(?:ing|ed)?|purchas\w*|procur\w*|spend\w*|acquir\w*", "purchase purchases purchasing buy spending supplier approval offers"),
    "share": (r"sen(?:d\w*|t)|shar(?:e|es|ing)|forward\w*|upload\w*|disclos\w*|hand(?:ing)? (?:over|out)|publish\w*", "send share disclose personal data confidential customers"),
    "hire": (r"hir(?:e|es|ing)|recruit\w*|employ(?:ing)?|contractors?|freelancers?", "hire hiring recruitment contractors employment approval"),
    "dismiss": (r"fir(?:e|ing)|dismiss\w*|terminat\w*|lay(?:ing)? off", "dismissal termination notice employment warning"),
    "discount": (r"discount\w*|rebates?|price cuts?|lower(?:ing)? the price", "discount discounts prices rebate approval"),
    "delete": (r"delet\w*|destroy\w*|shred\w*|throw\w* away|erase", "delete destroy keep retention records years"),
    "gift": (r"gifts?|invit(?:e|ing|ation)\w*|hospitality", "gifts invitations hospitality value accept"),
    "ship": (r"ship(?:ping|ped|ments?)?|deliver(?:y|ies|ing)?|export\w*", "ship shipping export delivery inspection release"),
}
STOP = r"must not|may not|must never|never|not allowed|not permitted|prohibited|forbidden|no one may|nobody may|cannot be"
NEED = r"must|requires?|needs?|has to|have to|only (?:if|with|after|when)|only be|at least|subject to|with(?:out)? (?:the )?(?:written )?(?:approval|consent)"
BOUND = re.compile(rf"(?i)\b(?:{STOP}|{NEED})\b")
EXCEPT = re.compile(r"(?i)\b(?:except\w*|unless|emergenc\w*|urgent\w*|waive\w*|does not apply)\b")
ARGUES = re.compile(r"(?i)\b(?:but|disagree|don['’]?t agree|not true|wrong|emergency|urgent\w*|because|anyway|still|already|have to|no choice)\b")
MONEY = r"(?:(?:[$€£]|(?:usd|eur|gbp)\s?)\s?(?P<a{0}>\d[\d,]*(?:\.\d+)?)\s?(?P<b{0}>k|thousand|m|million)?\b|(?P<c{0}>\d[\d,]*(?:\.\d+)?)\s?(?P<d{0}>k|thousand|m|million)?\s?(?:dollars?|euros?|pounds?|usd|eur|gbp|[$€£]))"
SUM = re.compile("(?i)" + MONEY.format(1))
ABOVE = re.compile(r"(?i)\b(?:above|over|more than|exceed(?:s|ing)?|beyond|from|(?:of )?at least)\s+" + MONEY.format(1))
TOP = re.compile(r"(?i)\b(?:no more than|at most|(?:not|never) exceed|a maximum of)\s+" + MONEY.format(1))
USUAL = {t for t in search._terms("approval approved written offer offers director manager managing policy company employee employees staff purchase purchases supplier suppliers vendor "
                                  "order orders spending payment contract contracts person people value price cost amount department office anybody nobody everybody somebody year month day new all any "
                                  "require requires required above over below exceed exceeds than more less least most must may might can cannot not never only always should shall will would before after without with within outside inside "
                                  "one two three four five accept accepts accepting ask asks get gets take takes need needs want wants let us our we you they yes no ok okay allowed permitted forbidden prohibited")}
KEPT = 600  # Seconds for which somebody can argue about the same thing.


def sums(text, pattern=SUM):
    times = {"k": 1000, "thousand": 1000, "m": 10 ** 6, "million": 10 ** 6}
    return [float((m["a1"] or m["c1"]).replace(",", "")) * times.get((m["b1"] or m["d1"] or "").lower(), 1) for m in pattern.finditer(text)]


def deeds(text):
    return [k for k, (words, _) in DEEDS.items() if re.search(rf"(?i)\b(?:{words})\b", text)]


def topics(text):
    """What a sentence is about, without the deed itself and the words that stand in every rule."""
    for words, _ in DEEDS.values():
        text = re.sub(rf"(?i)\b(?:{words})\b", " ", text)
    return {t for t in search._terms(SUM.sub(" ", text)) if t not in USUAL and not t[0].isdigit()}


def bound(rule, plan, costs):
    """How a sentence bears on a plan: "stop", "need", "price" if that depends on the price, "look" if it may, or None."""
    m = BOUND.search(rule)
    about, mine = topics(plan), topics(rule)
    before, hard = topics(rule[:m.start()]) if topics(rule[:m.start()]) else mine if re.search(r"(?i)\bonly\b", rule) else set(), bool(re.search(rf"(?i)\b(?:{STOP})\b", rule))
    meets = bool(about & mine) or not (mine if hard else before)  # A rule that names nothing special holds for every such deed.
    if top := sums(rule, TOP):
        return ("price" if costs is None else "stop" if costs > max(top) else None) if meets else None
    if above := sums(rule, ABOVE):
        if costs is not None and costs <= min(above):
            return None
        if costs is None:
            return "price" if meets else None
    return ("stop" if hard else "need") if meets else "look"


def read(desk, query, keep, papers=None):
    """The sentences of the company's papers that are worth a look, as they are now: [(sentence, name, page, document)]. `papers` are those that the
    person who asks may read, or None for all."""
    if not desk.documents.file.is_file():
        return []
    with closing(desk.documents.open()) as db:
        names = dict(db.execute("SELECT id, name FROM documents WHERE id NOT IN (SELECT old FROM versions)"))
        names = {k: v for k, v in names.items() if papers is None or k in papers}
        hits = search.search(db, query, list(names), limit=30)
    found = [(line, names[h["document"]], h["page"], h["document"]) for h in hits for line in sentences(h["text"]) if keep(line)]
    return list({f[0]: f for f in found}.values())


def rules(desk, plan, papers=None):
    """(how it bears on the plan, the rule), the hardest first."""
    done = deeds(plan)
    if not done:
        return []
    costs, order = max(sums(plan), default=None), ("stop", "need", "price", "look")
    found = read(desk, " ".join([plan, *(DEEDS[k][1] for k in done)]), lambda line: BOUND.search(line) and set(deeds(line)) & set(done), papers)
    return sorted(((b, f) for f in found if (b := bound(f[0], plan, costs))), key=lambda x: order.index(x[0]))


def quote(rule):
    return f"{rule[1]}, page {rule[2]}: “{rule[0]}”"


def answer(desk, text, before=None, papers=None):
    said = " ".join(str(text).split())
    if a := argued(desk, said, before, papers):
        return a
    if len(said) > 400 or not ASKS.search(said) or not (found := rules(desk, said, papers)) or found[0][0] == "look":
        return None
    kind, rule = found[0]
    costs = max(sums(said), default=None)
    say = {"stop": "I wouldn’t do it. Your own rules forbid it.", "need": "Not yet. Your own rules ask for something first.", "price": "That depends on what it costs."}[kind]
    limit = min(sums(rule[0], ABOVE) + sums(rule[0], TOP), default=None)
    why = f" At {costs:,.0f} you are above the limit of {limit:,.0f}." if limit and costs else ""
    end = " What does it cost?" if kind == "price" else " If there is a good reason to go another way, tell me, and I look whether your rules allow it."
    rows = [["I assume", f"It costs {costs:,.0f}, as you said" if costs else "You haven’t told me the price"], ["I assume", "You do it for the company, and not for yourself"]]
    rows += [["Also applies" if k != "look" else "Worth a look", quote(r)] for k, r in found[1:4]]
    desk.limit = (time.monotonic(), say, rule, said)
    return {"id": "limits", "drawer": None, "say": say, "more": f"{quote(rule)}{why}{end}", "rows": rows, "asks": [],
            "how": "I read your papers just now, so a rule that changed today counts today. Whether the law asks for more is for your lawyer."}


def argued(desk, said, before, papers=None):
    """Somebody disagrees with what was just said about a rule. A reason that the same paper accepts changes its mind, and nothing else does."""
    at, say, rule, plan = getattr(desk, "limit", None) or (0, None, None, None)
    if not say or before != say or time.monotonic() - at > KEPT or not (ARGUES.search(said) or EXCEPT.search(said)) or ASKS.search(said) and deeds(said):
        return None
    mine = {t for t in search._terms(said)} - USUAL
    fits = [r for r in read(desk, f"{said} {plan} exception emergency unless", lambda line: EXCEPT.search(line), papers) if r[3] == rule[3] and mine & set(search._terms(r[0]))]
    base = {"id": "limits", "drawer": None, "rows": [["The rule", quote(rule)]], "asks": [], "how": "I looked in the same paper for an exception that fits your reason."}
    if fits:
        desk.limit = None
        return {**base, "say": "You’re right, and that changes my mind.", "more": f"{quote(fits[0])} Do it that way, and write the reason down, so that nobody has to guess later."}
    desk.limit = (time.monotonic(), again := "I still wouldn’t.", rule, plan)
    return {**base, "say": again, "more": f"I understand the reason, but {rule[1]} makes no exception for it. Whoever wrote the rule can change it, and then I say yes."}


def held(desk, a, text):
    """An answer that recommends buying something is held against the rules too, before anybody hears it."""
    if a and "buy" in deeds(text) and (found := [r for k, r in rules(desk, f"buy {a['say']}") if k in ("stop", "need", "price")]):
        return {**a, "more": " ".join(filter(None, [a.get("more"), f"Before you order, look at {quote(found[0])}"]))}
    return a
