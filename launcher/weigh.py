"""What somebody who has done the job for years weighs before answering. One decision for each department, written down in
weigh.json, so that it comes up without being asked for and without a model. Each line is still to be checked: nothing of the
company's records is in it.
"""

from contextlib import closing
from functools import lru_cache
import json
from pathlib import Path
import re

from apps import business

from . import talk


# Asks for a record or for something to be done. That is not a decision, whatever words it has in it.
LOOKUP = re.compile(r"^(?:please |mello,? )?(?:how (?:many|much)|which\b|who(?:se)?\b|when (?:did|was|is|will|does|are)|where (?:is|are|did)|did\b|has\b|was\b|were\b|show\b|list\b|"
                    r"count\b|find\b|open\b|write\b|draft\b|send\b|email\b|add\b|record\b|create\b|remind\b|what (?:did|was|were)|what(?:['’]s| is| are) (?:our|my|the latest))", re.I)


@lru_cache(1)
def decisions():
    """(department, what all has to stand in a question, what rules it out, what to do first, what to weigh, what else to offer)."""
    found = json.loads(Path(__file__).with_suffix(".json").read_text())
    return [(d["department"], [re.compile(rf"\b(?:{w})", re.I) for w in d["when"]], re.compile(rf"\b(?:{d['not']})", re.I) if d.get("not") else None, d["first"], d["weigh"], d.get("then", "")) for d in found]


def answer(desk, text, names=True):
    """The answer to a decision that is written down, or None. A question that names a customer is left to the records. For somebody
    who may not see the customers, `names` is False: a different answer would tell them who is one."""
    text = " ".join(str(text or "").split())
    if not 12 < len(text) < 600 or "\t" in text or LOOKUP.search(text):
        return None
    found = next((d for d in decisions() if all(w.search(text) for w in d[1]) and not (d[2] and d[2].search(text))), None)
    if not found:
        return None
    if names and desk.ready():
        with closing(business.connect(desk.file)) as db:
            if talk.meant(text, [c["name"] for c in business.customers(db)]):
                return None
    department, _, _, first, weigh, then = found
    names = [n if any(c.isupper() for c in n.split()[0][1:]) else n[0].lower() + n[1:] for n, _ in weigh]  # "RoHS" keeps its capital.
    more = f"I would weigh {len(weigh)} things: {', '.join(names[:-1])} and {names[-1]}. Say “show me” for what to check on each. {then}".strip()  # All named at once. The table is one word away.
    return {"id": "weigh", "kind": "known", "drawer": None, "asks": [], "say": first, "more": more, "rows": weigh,
            "how": f"From my notes for {department}. I haven’t looked any of it up in your records, so each line is still to be checked."}
