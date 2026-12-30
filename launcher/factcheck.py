"""A text held against the company's own papers, sentence by sentence: where it stands, where a paper gives another number, and what no paper says.

Words and numbers are compared, without a model. That finds a wrong date or amount and a claim without a source. Whether a sentence means the same is for
whoever signs it, and each finding shows the passage so that they can see it."""

from contextlib import closing
import re

from apps import search
from .colleagues import count

WANT = re.compile(r"(?is)^\W*(?:please |can you |could you )*(?:fact[- ]?check|(?:check|verify|hold|compare)\b.{0,40}\b(?:facts?|report|text|draft|statements?|claims?|this|these|following)\b.{0,40}\b(?:against|with|in) (?:our|the|my) (?:papers|documents|files|sources|records))\b[^:\n\u2003]{0,60}(?:[:\n\u2003]|$)\s*(.*)$")
NOT = re.compile(r"(?i)\b(?:not|never|no|none|without|cannot|\w+n[’']t)\b")
MOST = 60


def sentences(text):
    return [s for s in (p.strip(" -*\t") for p in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9“\"])|[\n\u2003]+", text)) if len(list(search._terms(s))) >= 3]


def numbers(text):
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text)}


def held(db, names, said):
    """(state, paper, page, the sentence of the paper that is nearest)."""
    terms = set(search._terms(said))
    plain = {t for t in terms if not t[0].isdigit()}
    best = None
    for hit in search.search(db, said, list(names), limit=3):
        for line in sentences(hit["text"]) or [hit["text"]]:
            share = len(plain & set(search._terms(line))) / max(1, len(plain))
            if best is None or share > best[0]:
                best = (share, hit, line)
    if best is None or best[0] < .6:
        return "none", None, None, None
    _, hit, line = best
    odd = numbers(said) - numbers(line)
    state = "other" if odd else "turned" if bool(NOT.search(said)) != bool(NOT.search(line)) else "stands"
    return state, names[hit["document"]], hit["page"], line


def answer(desk, text):
    m = WANT.match(str(text))
    if not m:
        return None
    base = {"id": "factcheck", "drawer": None, "rows": [], "how": "", "asks": []}
    if not (said := sentences(m[1])):
        return {**base, "say": "Paste the text behind it.", "more": "Such as: check this against our papers: Every star tracker is tested for 48 hours before it ships."}
    if not desk.documents.file.is_file():
        return {**base, "say": "There are no papers here yet to hold it against.", "go": ["documents", "Open Documents"]}
    with closing(desk.documents.open()) as db:
        names = dict(db.execute("SELECT id, name FROM documents WHERE id NOT IN (SELECT old FROM versions)"))
        found = [(s, *held(db, names, s)) for s in said[:MOST]]
    order = {"other": 0, "turned": 1, "none": 2, "stands": 3}
    words = {"other": lambda f: f"{f[2]}, page {f[3]} says: “{f[4]}”", "turned": lambda f: f"Maybe the opposite. {f[2]}, page {f[3]} says: “{f[4]}”", "none": lambda f: "No paper says this", "stands": lambda f: f"{f[2]}, page {f[3]}"}
    n = {k: sum(f[1] == k for f in found) for k in order}
    wrong = n["other"] + n["turned"]
    parts = [f"{wrong} {'differs' if wrong == 1 else 'differ'} from a paper" if wrong else "", f"no paper says {n['none']} of them" if n["none"] else ""]
    rows = [[f[0], words[f[1]](f)] for f in sorted(found, key=lambda f: order[f[1]])]
    return {**base, "say": f"All {count(len(found), 'sentence')} {'stands' if len(found) == 1 else 'stand'} in your papers." if n["stands"] == len(found) else f"{n['stands']} of {count(len(found), 'sentence')} {'stands' if n['stands'] == 1 else 'stand'} in your papers.",
            "more": (" and ".join(filter(None, parts)) or "Each with its page").capitalize() + "." + (f" I read the first {MOST} sentences." if len(said) > MOST else ""), "rows": rows[:20],
            "how": "Words and numbers are compared. Whether a sentence means the same is for whoever signs it.", "copy": "\n".join(f"{a}\n    {b}" for a, b in rows) + "\n", "press": ["Copy the list", "Copied."]}
