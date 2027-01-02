"""What the people know: the subjects of the top certifications of each trade, written down in our own words in experts/, one file for each.

A question brings the few notes along that fit it, so a small model on this computer can work with them too. The person of a field that isn't
a department comes as a guest: they know their trade and work things out, and read none of the company's records unless it is its own trade.
Nobody here has taken an exam, and no maker of one is connected with Rattle OS. How well they do is measured by tests/exam.py.
"""

from functools import lru_cache
import json
from math import log
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent / "experts"
GUEST = "expert:"
ENTER = re.compile(r"(?i)^(?:please )?(?:take me to|bring me to|walk me to|enter|switch to|i (?:want|would like|need|'d like) to (?:talk|speak|see|meet|enter)(?: to| with)?|(?:let me|can i|could i) (?:talk|speak) (?:to|with)|who (?:knows|can help me with)|i(?:'m| am) an? (?:(new|young|junior|first-year) )?|we(?:'re| are) an? (?:(new) )?|i (?:work|just started|started|am) (?:in|at|with) an? (?:(new) )?)(.+)$")
SMALL = set("a an and are as at be by can do does for from has have how i if in is it its my of on or our should that the their them they this to us was we what when where which who why will with would you your there hello hi not no but than then so such very just now need want please tell more most say one two".split())


@lru_cache(1)
def all_():
    return {p.stem: json.loads(p.read_text()) for p in sorted(ROOT.glob("*.json"))}


def fields():
    return {k: e for k, e in all_().items() if "trade" in e}


def words(text):
    out = []
    for w in re.findall(r"[a-z0-9][a-z0-9&-]*", text.casefold().replace("\u2019", "")):
        if w not in SMALL:
            for ends in (("ments", "ment", "ings", "ing", "ies", "ed", "es", "s"), ("e", "y")):
                w = next((w[:-len(end)] for end in ends if w.endswith(end) and len(w) - len(end) >= 4), w)
            out.append(w)
    return out


@lru_cache(None)
def index(id_):
    more = all_()[id_].get("asked", {})  # The words that people ask with, where the note has others.
    notes = [(n, set(words(f"{n} {more.get(t, '')}")), set(words(f"{t} {more.get(t, '')}"))) for n in all_()[id_]["notes"] for t in [n.split(":")[0]]]
    often = {}
    for _, all_words, _ in notes:
        for w in all_words:
            often[w] = often.get(w, 0) + 1
    return notes, {w: log(1 + len(notes) / n) for w, n in often.items()}


def notes(id_, text, most=4):
    """The notes that fit a question best, with the strongest first."""
    if id_ not in all_():
        return []
    rows, weight = index(id_)
    asked = set(words(text))
    score = [(sum(weight[w] * (2 if w in title else 1) for w in asked & has), -i) for i, (_, has, title) in enumerate(rows)]
    return [rows[-i][0] for s, i in sorted(score, reverse=True)[:most] if s > 0]


KNOWHOW = re.compile(r"(?i)^\W*(?:(?:and|so|ok|okay|hi|hello|please|tell me|explain(?: to me)?|i wonder|remind me)\W+)*(?:how\b|what(?:['\u2019]s| is| are| does| do| if| should| makes| counts| goes| \w+ (?:for|do|does|should))\b|when (?:is|are|do|does|should|to|would)\b|why\b|which\b|should\b|is\b|are\b|do (?:we|i|you)\b|does\b|can\b|explain\b|\S+(?: \S+){0,3} or (?:\S+ ?){1,4}\?|\S+(?: \S+){0,2} (?:vs\.?|versus)\b)")
OURS = re.compile(r"(?i)^\W*(?:why (?:is|are|did|has|have|was|were)|how (?:is|are|was|were)|what(?:['’]s| is| are)) our\b|\b(?:outstanding|overdue|owe[sd]?|on the shelf|today|yesterday|this (?:week|month|year|morning|quarter)|last (?:week|month|year|night|quarter)|right now|currently|so far)\b|\bhow many (?:\S+ ){1,3}(?:do|did|have|are) (?:we|i|there)\b|\b(?:we|us|our|it)\b.*\b(?:say|promise)s?\b|^which (?:\w+ ){1,2}(?:is|are|has|have|was|were|did)\b|\b(?:order|invoice|purchase|mill|lathe|machine|job) #?\d|^what(?:'s| is| does| do| are) in (?:the|our|my)\b|^what if\b|^(?:is|are) (?:my|our|we|this|it|that|you)\b|^how (?:are|is) (?:we|it|this|safe|secure)\b|^how much money\b|^(?:can|may) i\b|^(?:can|could) you (?!explain|tell)|\bcode for\b")

QUIET = set(words("big large long good best better need needed make making use used using get take put thing things way work many much between happen mean means tell belong go goes give small short right new"))


# The makers of clouds gave everyday words to their things: a vault, a pilot light, a lead time of replication. So those notes only speak where a cloud is meant.
CLOUDS = re.compile(r"(?i)\b(?:clouds?|aws|amazon|azure|gcp|bigquery|cloud sql|s3|ec2|ecs|eks|ebs|efs|rds|dynamodb|redshift|aurora|lambda|fargate|karpenter|bedrock|agentcore|cloud(?:formation|front|watch|trail)|code(?:deploy|pipeline|build)|guardduty|"
                    r"sqs|sns|eventbridge|vpcs?|iam|scps?|transit gateway|direct connect|privatelink|expressroute|entra|blob storage|cosmos ?db|route 53|site-to-site|bgp|nat gateway|api gateway|auto scaling|datasync|snowball|landing zone|"
                    r"rto|rpo|multi-region|second region|another region|pilot light|warm standby|blue.green|canary (?:release|deploy\w*)|microservices|monolith)\b")


@lru_cache(2)
def every(cloud=True):
    """All notes of all trades, and what a word in them is worth: the rarer, the more. Without those of the clouds if none is meant."""
    rows = []
    for k, e in all_().items():
        for n in e["notes"] if k != "judgment" else ():
            title = n.split(":")[0]  # "asked" holds the words that people ask with, where the note has others.
            if not cloud and title in e.get("cloud", ()):
                continue
            head = set(words(f"{title} {e.get('asked', {}).get(title, '')}"))
            rows.append((k, n, set(words(n)) | head, head))
    often = {}
    for _, _, has, _ in rows:
        for w in has:
            often[w] = often.get(w, 0) + 1
    return rows, {w: log(1 + len(rows) / n) for w, n in often.items()}


def near(text, most):
    """The notes nearest to a question, from all trades: [(how much of its rarer words the note shares, field, note)]. A note counts only if the question hits its
    title and one more word. Otherwise somebody who wants to leave the company brings up a note about trading."""
    rows, weight = every(bool(CLOUDS.search(text)))
    asked = set(words(text)) - QUIET
    whole = sum(weight.get(w, 0) for w in asked)
    best = sorted(((sum(weight[w] * (1.5 if w in head else 1) for w in asked & has), -i) for i, (_, _, has, head) in enumerate(rows) if asked & head and len(asked & has) > 1), reverse=True)[:most]
    return [(s / whole, *rows[-i][:2]) for s, i in best if s > 0]


def about(text, most=6):
    """The notes for a long case, looked up the other way round: those whose own names stand in it. A case of 200 words shares half of its words with no note.
    Only the trade that is named most speaks, since every long text holds a few words of every trade."""
    rows, weight = every(bool(CLOUDS.search(text)))
    asked, by = set(words(text)) - QUIET, {}
    for i, (k, _, has, head) in enumerate(rows):
        named_ = asked & head
        if len(named_) > 1 and sum(weight[w] for w in named_) > 2 * log(1 + len(rows) / 12):  # Two names that stand in a dozen notes at most, or more of them.
            by.setdefault(k, []).append((sum(weight[w] for w in named_) + .3 * sum(weight[w] for w in (asked & has) - named_), -i))
    if not by:
        return []
    top = max(by.values(), key=lambda found: sum(s for s, _ in sorted(found, reverse=True)[:4]))
    return [rows[-i][1] for _, i in sorted(top, reverse=True)[:most]]


def knows(text, names=(), lean=(), strict=False):
    """What somebody of the trade says to a question about how a thing is done: (field, title, first sentence, the rest), or None. It takes a question
    whose words mostly stand in one note, and one of them in its title. `names` are the records that it calls by name: those aren't for a book. `lean` are the fields
    that the talk is about, which go first where two know it equally well. `strict` asks for a note with the whole question in it, for when a model is there to answer the rest."""
    said = " ".join(str(text).split())
    if names or len(said) > 300 or not KNOWHOW.match(said) or OURS.search(said):
        return None
    rows, weight = every(bool(CLOUDS.search(said)))
    asked, most = set(words(said)) - QUIET, log(1 + len(rows))
    if not asked:
        return None
    whole = sum(weight.get(w, most) for w in asked)
    best = max(rows, key=lambda r: sum(weight.get(w, 0) * (1.5 if w in r[3] else 1) for w in asked & r[2]) * (1.3 if r[0] in lean else 1))
    held = asked & best[2]
    worth = sum(weight[w] * (1.5 if w in best[3] else 1) for w in held)
    rare = any(weight[w] > log(1 + len(rows) / 5) for w in held)  # Stands in four notes at most.
    # One word alone can mean anything, unless it's a rare one and nearly the whole question.
    if worth < .5 * whole or len(held & best[3]) < (1 if len(held) > 1 else 2) and not (rare and held & best[3] and len(asked) == 1):
        return None
    if strict and sum(weight.get(w, most) for w in asked - best[2]) > .25 * whole or re.search(r"(?i)\b(?:are|do|did|can|could|will) you\b", said):
        return None
    title, note = best[1].split(": ", 1)
    first, *rest = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", note)
    return best[0], title, first, " ".join(rest)


def told(id_, text):
    """How to judge, which is the same for everybody and comes first, and then what fits the question."""
    fits = notes(id_, text)
    return "How you judge:\n" + "\n".join(all_()["judgment"]["notes"]) + ("\nFrom your trade:\n" + "\n".join(fits) if fits else "")


def named(text):
    """The field whose own words stand in a text. The one that is named most wins, and none if two are named alike."""
    found = sorted(((len(re.findall(rf"(?<!\w)(?:{e['words']})(?!\w)", text, re.I)), k) for k, e in fields().items()), reverse=True)
    return found[0][1] if found[0][0] > found[1][0] else None


def of_lines(lines):
    """Who knows these lines of work: [(field, line)]. A specialist for the line goes before the one for the whole field."""
    return [k for k in dict.fromkeys(next((k for want in (line, field) for k, e in fields().items() if want in e["trade"]), None) for field, line in lines) if k]


def entered(text):
    """Whom somebody wants to see, and whether they are new to the trade: "I'm a new lawyer", "Take me to space"."""
    m = ENTER.match(" ".join(text.split()).strip(" .!?"))
    if not m or len(m[4].split()) > 8:
        return None
    said = re.sub(r"^(?:the|your) | (?:field|person|expert|department)$", "", m[4].strip().casefold())
    k = next((k for k, e in fields().items() if said in (k, e["name"].casefold(), e["who"].casefold(), *e["trade"])), None) or named(m[4])
    return (k, bool(m[1] or m[2] or m[3])) if k else None


def guest(k, ours=False):
    e = fields()[k]
    return {"id": GUEST + k, "name": e["name"], "who": e["name"], "thing": e.get("thing", ""), "good": e["good"], "never": e["never"], "covers": e["covers"], "hello": e["first"], "limits": e.get("limits", []), "ours": ours, "drawers": [], "guest": True}


def welcome(k, new):
    e = fields()[k]
    return f"{'Welcome to the trade. ' if new else 'Good. '}I look after {e['name'].lower()} from now on. {e['habit']} {e['first']}" + (" Take your time, and ask anything. The basics are where the good ones are made." if new else "")


def brief(k, text, ours):
    from .colleagues import BEARING, ONE
    e = fields()[k]
    best = " What nothing gets around: " + " ".join(e["limits"]) if "limits" in e else ""
    return f"{ONE} You have just asked your specialist for {e['name'].lower()}, and you say what they know. {BEARING}{best}\n{told(k, text)}\nTheir habit, which shows in every answer: {e['habit']} {e['never']} " + ("" if ours else "They see none of this company\u2019s records, so ask for the facts that are missing. ") + "Rules and prices change: say what has to be checked before anybody relies on it."
