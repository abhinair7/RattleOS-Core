"""A pasted log of sign-ins: whether somebody got in by trying, from where, and what they did afterwards. Somebody who has the right password looks like anybody
else here, and the answer says so."""

from collections import defaultdict
from datetime import timedelta
import re

from . import pasted
from .colleagues import count

COLUMNS = {"when": r"(?:sign-?in |event |log)?(?:date|time|timestamp|date ?time|creation ?time|createddatetime)(?:[ _]?utc)?", "who": r"user(?:[ _]?(?:name|id|principal ?name|email))?|account(?:[ _]?name)?|upn|email|login",
           "from": r"(?:(?:source|client|remote|src)[ _]?)?ip(?:[ _]?addr(?:ess)?)?", "what": r"event(?:[ _]?(?:type|name))?|action|operation|activity", "how": r"(?:sign-?in |login )?(?:result|status|outcome)", "place": r"country|location|region|city"}
FAILED = re.compile(r"(?i)fail|denied|invalid|incorrect|wrong|reject|block|locked|unsuccess|interrupt")
GOOD = re.compile(r"(?i)succ|\bok\b|accept|allow|granted|passed|(?:signed|logged)[ -]?(?:in|on)\b|^0$|^200$")
DOOR = re.compile(r"(?i)sign|log ?-?(?:in|on|ged)|auth|\bmfa\b|password (?:check|verif)|session")
MANY, NEAR = 5, timedelta(hours=2)


def read(text):
    """[(time, account, address, place, kind: in, out or did, what)] in the order in which it happened, or None if it isn't such a log."""
    out = []
    for r in pasted.rows(text, COLUMNS, may=("what", "how", "place"), least=5) or ():
        at, how = pasted.when(r["when"]), r["how"] or r["what"]
        if not at or not how or not r["who"]:
            continue
        door = not r["what"] or DOOR.search(r["what"])
        kind = "did" if not door else "out" if FAILED.search(how) else "in" if GOOD.search(how) else None
        if kind:
            out.append((at, r["who"].casefold(), r["from"], r["place"], kind, r["what"] or how))
    return sorted(out) if len(out) >= 5 and any(r[4] != "did" for r in out) else None


def entries(rows):
    """[(time, account, address, failures there before it, accounts tried there)] of those who came in after trying, from an address that this account never used before."""
    failed, home, found = defaultdict(list), set(), []
    for at, who, address, _, kind, _ in rows:
        if kind == "out":
            failed[address].append(who)
        elif kind == "in":
            tried = failed[address]
            if (who, address) not in home and (tried.count(who) >= MANY or len(set(tried)) >= MANY):
                found.append((at, who, address, len(tried), len(set(tried))))
            home.add((who, address))
    return found


def jumps(rows):
    """[(account, one place, the other, minutes)] of those who signed in from two places so quickly that nobody travels between them."""
    last, found = {}, {}
    for at, who, _, place, kind, _ in rows:
        if kind == "in" and place:
            if who in last and last[who][1] != place and at - last[who][0] <= NEAR:
                found.setdefault(who, (who, last[who][1], place, round((at - last[who][0]).total_seconds() / 60)))
            last[who] = (at, place)
    return list(found.values())


def answer(text):
    rows = read(text)
    if not rows:
        return None
    got, moved, lines = entries(rows), jumps(rows), []
    failed = defaultdict(set)
    for _, who, address, _, kind, _ in rows:
        if kind == "out":
            failed[address].add(who)
    sprays = sorted(((len(w), a) for a, w in failed.items() if len(w) >= MANY), reverse=True)
    for at, who, address, tries, accounts in got[:4]:
        lines.append([f"{at:%B %-d, %H:%M}", f"{who} came in from {address}, after {count(tries, 'failed try').replace('trys', 'tries')} there" + (f" on {accounts} accounts" if accounts > 1 else "")])
        lines += [[f"{t:%B %-d, %H:%M}", f"{who} from there: {what}"] for t, w, a, _, kind, what in rows if kind == "did" and w == who and a == address and t >= at][:6]
    lines += [[who, f"Came in from {one} and {minutes} minutes later from {other}. A VPN can explain that, so ask them"] for who, one, other, minutes in moved[:4]]
    lines += [[a, f"Tried {n} accounts" + ("" if any(g[2] == a for g in got) else ", and got into none")] for n, a in sprays[:4]]
    if got:
        names = list(dict.fromkeys(g[1] for g in got))
        say = f"Somebody very likely got into {names[0]}." if len(names) == 1 else f"Somebody very likely got into {len(names)} accounts, {names[0]} first."
        more = "Keep this log first. Then end all sessions of the account, change its password, and look for new mail rules, new devices and connected apps."
    elif moved:
        say, more = f"Ask {moved[0][0]} where they were.", "Two places so close together are either a VPN or two people. If they can’t explain it, end all sessions and change the password."
    else:
        say = f"{count(len(sprays), 'address').replace('addresss', 'addresses')} tried many accounts, and nobody got in." if sprays else "I see nobody who got in by trying."
        more = "Block these addresses, and see whether each of these accounts has a second factor." if sprays else "Nothing to do because of this log."
    return {"id": "signins", "drawer": None, "say": say, "more": more, "rows": lines, "asks": ["What do I do first after a break-in?"],
            "how": f"Read from {count(len(rows), 'line')}. It counts as getting in by trying if at least {MANY} tries failed at an address that the account never used before. Somebody who had the right password from the start looks like anybody else here."}
