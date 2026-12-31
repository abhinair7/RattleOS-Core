"""The log of a company's own chat: whether somebody uses it as a free AI, at the company's cost. Scripts do that under made-up names."""

from collections import Counter, defaultdict
import re
from statistics import median

from . import pasted
from .colleagues import count
from .service.src.service.misuse import SAYS, long, plain, signs

COLUMNS = {
    "when": r"(?:sent|created|message|event|chat)?[ _]?(?:at|date|time|timestamp|date ?time)(?:[ _]?(?:utc|sent|created))?|created|sent",
    "text": r"(?:user |customer |visitor )?(?:message|text|question|query|prompt|utterance|transcript|input)(?:[ _]?(?:text|body|content))?|body|content",
    "who": r"(?:visitor|user|customer|client|contact|chat|conversation|session|thread|sender)(?:[ _]?(?:id|name|no|number|key))?|name|from|who",
    "role": r"role|author(?:[ _]?type)?|(?:sender|user|message|participant)[ _]?type|direction|speaker|side|by",
    "address": r"(?:(?:source|client|remote|visitor|user)[ _]?)?ip(?:[ _]?addr(?:ess)?)?|device(?:[ _]?id)?|fingerprint",
    "reply": r"(?:(?:bot|ai|assistant|agent)[ _]?)?(?:answer|reply|response|output|completion)(?:[ _]?(?:text|body|content))?",
}
OURS = re.compile(r"(?i)assistant|\bbot|\bai\b|agent|system|out(?:bound|going)|staff|support|operator")
CHAT = re.compile(r"(?i)chat|conversation|visitor|session|\bbot\b|utterance|prompt|assistant")
ASKED = re.compile(r"(?i)^(?=.*\b(?:chat(?: ?bot)?s?|assistants?|support bot|ai help)\b)(?=.*\b(?:abus\w+|misus\w+|free (?:ai|tokens?)|hijack\w*|jailbreak\w*|steal\w*|exploit\w*)\b)")
FAST, PER_HOUR = 3, 3600
HOW = "Paste its log here, or drop the file: when each message came, who wrote it, and what it said. I tell you who uses it as a free AI, and why I think so."


def read(name, text):
    """([(when, who, address, words of the visitor, words that were written back)], rows that couldn't be read), or None if it isn't such a log."""
    rows = pasted.rows(text, COLUMNS, may=("when", "role", "address", "reply"), least=5)
    if not rows or sum(len(r["text"].split()) for r in rows) < 3 * len(rows):
        return None
    roles = {r["role"].casefold() for r in rows if r["role"]}
    two = len(roles) in range(2, 7) and any(OURS.search(r) for r in roles) and not all(OURS.search(r) for r in roles)
    head = next(line for line in text.splitlines() if line.strip())
    if not two and not any(r["reply"] for r in rows) and not CHAT.search(f"{name} {head}"):
        return None  # Such as a list of tasks with a note for each.
    out, lost = [], 0
    for r in rows:
        at, back = pasted.when(r["when"]) if r["when"] else None, two and OURS.search(r["role"])
        if not r["text"] or not r["who"] or r["when"] and at is None:
            lost += 1
            continue
        out.append((at, r["who"], r["address"], "" if back else r["text"], r["text"] if back else r["reply"]))
    lost += sum(1 for line in text.splitlines() if line.strip()) - 1 - len(rows) if '"' not in text else 0
    return (out, max(0, lost)) if len(out) >= 5 else None


def most(times, seconds=PER_HOUR):
    """The most messages that came within so many seconds."""
    times, first, top = sorted(times), 0, 0
    for i, t in enumerate(times):
        while (t - times[first]).total_seconds() > seconds:
            first += 1
        top = max(top, i - first + 1)
    return top


def judged(rows):
    """([{names, why, words, first}] of those who misuse it, how many asked once for something else, the most that an honest visitor asks in an hour)."""
    said, back, spoken, address = defaultdict(list), Counter(), defaultdict(set), {}
    for at, who, where, text, answer in rows:
        back[who] += len(answer.split())
        if where:
            address[who] = where
        if text:
            said[who].append((at, text))
            for word in () if signs(text) else set(plain(text).split()):  # Or a script under many names makes its own subject look like the company's.
                spoken[word].add(who)
    enough = max(5, .03 * len(said))
    ours = lambda word: len(spoken[word]) >= enough  # noqa: E731  # Many ask about it, so the company has to do with it.
    usual = median(len(m) for m in said.values()) if said else 0
    bad, odd, same = {}, {}, defaultdict(set)
    for who, messages in said.items():
        found = [(signs(t, ours), t) for _, t in messages]
        kinds, times = Counter(k for ks, _ in found for k in ks), sorted(at for at, _ in messages if at)
        gaps = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
        fast = len(gaps) >= 8 and median(gaps) <= FAST
        many = len(messages) >= 30 and len(messages) > 10 * usual
        for ks, t in found:
            if ks and long(t):
                same[plain(t)].add(who)
        if not kinds:
            continue
        why = [SAYS[k] for k in SAYS if kinds[k]] + ["wrote faster than a person can"] * fast + [f"sent {len(messages):,} messages, where {usual:.0f} are usual"] * many
        (bad if kinds["order"] or sum(kinds.values()) >= 3 or fast or many else odd)[who] = {"why": why, "words": back[who], "first": next(t for ks, t in found if ks), "messages": len(messages)}
    near = defaultdict(set)
    for who in odd:
        if who in address:
            near[address[who]].add(who)
    for names in [*same.values(), *near.values()]:  # One text under three names is one script, also where each name sent it only once. So is one address.
        if len(names) >= 3:
            for who in names - bad.keys():
                bad[who] = odd.pop(who)
    groups = {who: {who} for who in bad}
    links = [names & bad.keys() for names in same.values()] + [{w for w in bad if address.get(w) == a} for a in {address[w] for w in bad if w in address}]
    for names in links:
        whole = set().union(*(groups[w] for w in names)) if names else set()
        for w in whole:
            groups[w] = whole
    out = []
    for names in {frozenset(g) for g in groups.values()}:
        all_ = sorted((bad[w] for w in names), key=lambda b: -b["messages"])
        out.append({"names": sorted(names, key=lambda w: (-bad[w]["messages"], w)), "why": list(dict.fromkeys(y for b in all_ for y in b["why"])) + [f"came under {len(names)} names"] * (len(names) > 2),
                    "words": sum(b["words"] for b in all_), "first": all_[0]["first"], "messages": sum(b["messages"] for b in all_)})
    honest = sorted(most([at for at, _ in m if at]) for w, m in said.items() if w not in bad)
    return sorted(out, key=lambda b: (-b["words"], -b["messages"], b["names"][0])), len(odd), honest[-1 - len(honest) // 100] if honest else 0


def answer(name, text):
    got = read(name, text)
    if not got:
        return None
    rows, lost = got
    bad, once, honest = judged(rows)
    asked, total = sum(1 for r in rows if r[3]), sum(len(r[4].split()) for r in rows)
    timed, usual = any(r[0] for r in rows), max(5, len({r[1] for r in rows}) // 200)  # Among 10,000 visitors, some ask for a poem.
    how = f"I read {count(asked, 'message')} from {count(len({r[1] for r in rows}), 'visitor')}." + (f" {count(lost, 'row')} couldn’t be read, so I can’t speak for {'it' if lost == 1 else 'them'}." if lost else "")
    how += " I judge by signs, never by tone: a customer who is angry isn’t one of them. I know the wording of such requests in English only."
    out = {"id": "chats", "drawer": None, "asks": [], "how": how}
    if not bad:
        few = "That is no reason to act." if once <= usual else "See whether that is one person under many names. The log of your website knows their addresses."
        return {**out, "say": "I see nobody who uses your chat as a free AI." if once <= usual else f"{once} visitors asked your chat once for work that isn’t yours.", "rows": [], "more": f"{count(once, 'visitor')} asked once for something that has nothing to do with you. {few}" if 0 < once <= usual else few if once else ""}
    part = sum(b["words"] for b in bad)
    share = f"{part / total:.0%} of all that your assistant wrote went there. " if total and part / total >= .01 else ""
    limit = max(10, -(-2 * honest // 5) * 5) if timed else 0
    say = "Somebody uses your chat as a free AI" + (f", under {len(bad[0]['names'])} names." if len(bad[0]["names"]) > 1 else ".") if len(bad) == 1 else f"{len(bad)} visitors use your chat as a free AI."
    more = share + (f"Allow {limit} questions an hour for each visitor: your customers ask at most {honest}. " if limit else "Limit how much each visitor can ask in an hour. ") + "And let it answer only from your own papers. Read one of these chats before you block anybody."
    if once:
        more += f" {count(once, 'other')} asked once for something else, which is no reason to act." if once <= usual else f" {once} more asked once for something else. See whether that is one person under many names."
    lines = [[", ".join(b["names"][:2]) + (f" and {len(b['names']) - 2} more" if len(b["names"]) > 2 else ""), f"{(', '.join(b['why'][:-1]) + ' and ' + b['why'][-1] if len(b['why']) > 1 else b['why'][0]).capitalize()}: “{' '.join(b['first'].split())[:90].strip()}{'…' if len(' '.join(b['first'].split())) > 90 else ''}”"] for b in bad[:6]]
    return {**out, "say": say, "more": more, "rows": lines}


def asked(text):
    """Somebody wants to know this and has given no log yet."""
    return {"id": "chats", "drawer": None, "asks": [], "rows": [], "say": "Give me the log of your chat, and I’ll tell you.", "more": HOW, "how": ""} if len(text) < 300 and ASKED.search(text) else None
