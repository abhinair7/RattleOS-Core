"""Who used something and when, pasted: whether people really use what was built. Whoever came once was curious, so what counts is who is still there after three weeks."""

from collections import defaultdict
from datetime import timedelta
import re

from . import pasted
from .colleagues import count

COLUMNS = {"who": r"user(?:[ _]?(?:name|id|email))?|person|employee|colleague|name|email|member", "when": r"date|day|time|timestamp|(?:used|created|started)[ _](?:at|on)"}
MEANT = re.compile(r"(?i)\b(?:usage|adoption|active users?|(?:really|still|actually) (?:being )?us(?:e|es|ed|ing)|us(?:e|es|ing) (?:it|this|our (?:ai|agent|assistant|tool|app)\w*))\b")
STAYS, OLD = timedelta(days=21), timedelta(days=28)


def answer(text):
    rows = pasted.rows(text, COLUMNS, least=10) if MEANT.search(str(text)) else None
    days = defaultdict(set)
    for r in rows or ():
        if r["who"] and (at := pasted.when(r["when"])):
            days[r["who"].casefold()].add(at.date())
    if sum(map(len, days.values())) < 10:
        return None
    last = max(max(d) for d in days.values())
    old = {who: d for who, d in days.items() if last - min(d) >= OLD}
    weeks = [[f"Week to {last - timedelta(days=7 * n):%B %-d}", f"{count(sum(any(0 <= (last - x).days - 7 * n < 7 for x in d) for d in days.values()), 'person').replace('persons', 'people')}"] for n in range(6) if last - timedelta(days=7 * n) >= min(min(d) for d in days.values())]
    how = f"Counted from {count(len(rows), 'line')} up to {last:%B %-d, %Y}. Somebody stays if they came back three weeks or more after their first day. Only those who began at least four weeks before the end are counted."
    if len(old) < 5:
        return {"id": "usage", "drawer": None, "say": "It’s too early to say.", "more": f"Only {count(len(old), 'person').replace('persons', 'people')} began more than four weeks before the end of this log. Before that everybody is only curious.", "rows": weeks, "asks": [], "how": how}
    stay = [who for who, d in old.items() if max(d) - min(d) >= STAYS]
    once = [who for who, d in old.items() if len(d) == 1]
    more = f"{len(once)} came on one day only. Ask three of them what they do instead, and watch one of those who stayed." if once else "Watch one of those who stayed, and ask one who didn’t what they do instead."
    return {"id": "usage", "drawer": None, "say": f"{len(stay)} of {len(old)} people still use it after three weeks.", "more": more, "rows": weeks, "asks": ["Does anybody really use what we built?"], "how": how}
