"""What the people know: the subjects of the top certifications of each trade, written down in our own words in experts/, one file for each.

A question brings the few notes along that fit it, so a small model on this computer can work with them too. The person of a field that isn't
a department comes as a guest: they know their trade and work things out, and read none of the company's records unless it is its own trade.
Nobody here has taken an exam, and no maker of one is connected with RattleOS. How well they do is measured by tests/exam.py.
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
    notes = [(n, set(words(n)), set(words(n.split(":")[0]))) for n in all_()[id_]["notes"]]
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
    return {"id": GUEST + k, "name": e["name"], "who": e["who"], "good": e["good"], "never": e["never"], "covers": e["covers"], "hello": e["first"], "limits": e.get("limits", []), "ours": ours, "drawers": [], "guest": True}


def welcome(k, new):
    e = fields()[k]
    return f"{'Welcome to the trade. ' if new else 'Good. '}{e['who']}, who knows {e['name'].lower()} better than anybody here, is with us now. {e['first']}" + (" Take your time, and ask anything. The basics are where the good ones are made." if new else "")


def brief(k, text, ours):
    from .colleagues import BEARING, ONE
    e = fields()[k]
    best = " What nothing gets around: " + " ".join(e["limits"]) if "limits" in e else ""
    return f"{ONE} You have just asked {e['who']}, whose field is {e['name'].lower()}, and you say what they know. {BEARING}{best}\n{told(k, text)}\n{e['never']} " + ("" if ours else "They see none of this company\u2019s records, so ask for the facts that are missing. ") + "Rules and prices change: say what has to be checked before anybody relies on it."
