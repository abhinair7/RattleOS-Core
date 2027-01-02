"""Access, asked for in plain words: "give Tom Becker the CRM", "Dev is leaving", "who can get into payroll?"."""

from datetime import datetime, timedelta
import re

from apps.access import SYSTEMS, Access
from . import office

GIVE = r"give|grant|add|needs?|wants?|gets?|should (?:have|get|be)|let (?:\S+ ){1,2}(?:into|in|use|have|access)|added|register\w*|allow|enable|provision|configure|sign|access|into|set"
TAKE = r"remove|revoke|lose|loses|take|takes|taking|taken|out of|cut|disable|withdraw|delete|strip|block|shut off|no longer|shouldn't|should not|stop|clean up"
GONE = (r"(?:leaves|leaving|has left|have left|is gone|quits?|quitting|departing|departs?)(?! (?:early|at|for|in|by|soon|before|after|around)\b)|"  # Not for lunch or for the day.
        r"resign\w*|offboard\w*|(?:his|her|their|'s) last day|let go")
NEW = (r"set (?:\S+ ){0,3}up|onboard\w*|new (?:starter|colleague|hire|employee|team member)|start(?:s|ing) (?:on )?(?:monday|tuesday|wednesday|thursday|friday|today|tomorrow|next week)|first day|"
       r"(?:needs?|required) for (?:their|his|her|the) (?:job|work|role)|accounts (?:for|that)|joining|joins|just started|(?:create|make|prepare|ready) (?:\S+ ){0,3}accounts?|account setup|(?:job|work) accounts|accounts ready")


# A word for the system that is part of something else: "the purchasing order", "the accounting meeting".
NOT_IT = r"(?!\w|\s+(?:order|meeting|demo|close|call|report|invoice|question|note|team|department|manager|lead|day|run)s?\b)"
ELSEWHERE = r"meeting|meet|call|demo|lunch|calendar|appointment|dentist|interview|e-?mail(?! account| access)"
PLAIN = r"give|grant|access|accounts?|log ?ins?|permissions?|rights|provision|revoke"  # Said outright, whatever else is in the sentence.
HELLO = r"^(?:(?:hey|hi|hello)(?: there| it)?|quick question|just wondering|just curious)[,:]? +"
ASKS = r"(?!is there (?:a|any) way|is it possible)(?:does|do|is|are|was|has|have|did|will|when|why|how)\b|can (?!you\b|we\b|i\b)"


def has(words, text):
    return re.search(rf"(?<!\w)(?:{words})(?!\w)", text)


def other(said, first):
    """Whether another surname follows the first name, so that it is somebody else."""
    m = re.search(rf"(?i:(?<!\w){re.escape(first)}) +([A-Z][a-z]+)", said)
    word = m[1].casefold() if m else ""
    return bool(word) and not word.endswith("day") and not any(has(v[3], word) for v in SYSTEMS.values())


def read(text, names):
    """(what is asked, whom, which system, the reason), or None if it isn't about access."""
    said = " ".join(str(text).split()).strip(" .!?")
    low = said.casefold().replace("’", "'")
    if len(low) > 300:
        return None
    if m := re.fullmatch(r"(?:yes,? )?(approve|decline|reject|deny)(?: (?:access )?request)? #?(\d{1,6})", low):
        return "approve" if m[1] == "approve" else "decline", None, None, m[2]
    firsts = {}
    for n in names:
        firsts.setdefault(n.split()[0].casefold(), []).append(n)
    person = next((n for n in names if has(re.escape(n.casefold()), low)), None) or next((v[0] for k, v in firsts.items() if len(v) == 1 and has(re.escape(k), low) and not other(said, k)), None)
    found = next(((s, m) for s, v in SYSTEMS.items() if (m := re.search(rf"(?<!\w)(?:{v[3]}){NOT_IT}", low))), None)
    system = found[0] if found else None
    if has("requests?|approvals?|asks|tickets", low) and has(r"waiting|pending|outstanding|open|unapproved|approval|status|review\w*|queue|sitting", low) and not person and not system and has("access|approvals?", low):
        return "waiting", None, None, ""
    if not has(PLAIN, low) and has(ELSEWHERE, low) or has("sees?|seeing(?! into)", low) and not has("see into|access|log ?in|console", low) or re.search(r"\blet\b.* in as\b", low):
        return None  # "What can Ana see?" and "let Tom in as buyer" are about Mello itself.
    asks = re.match(ASKS, re.sub(HELLO, "", low)) or person and has(rf"(?:if|whether) {re.escape(person.split()[0].casefold())}", low)
    said_so = person and has("has|already has", low) and not has("give|grant|needs?|should|wants?", low)  # "Noor has access to accounting" asks for nothing.
    if person and (asks or said_so and has("access", low)):  # A question about them changes nothing.
        return ("what", person, None, "") if has("access|have|has|use|get into|see into", low) and (system or has("access|systems?|tools", low)) else None
    if person and not system and (has(GONE, low) and not re.match(r"(?:show|tell|list|what)\b", low) or has(TAKE, low) and has("all|everything|any|access|accounts?", low)):  # With no system named, it is all of it.
        return "take", person, None, ""
    if system and not person and has("who|which (?:people|users|staff|employees)|list (?:everyone|all|the people)", low):
        return "who", None, system, ""
    if person and system and has(TAKE, low):
        return "take", person, system, ""
    if person and not system and has("what|which|list|show|tell", low) and has("access|systems?|accounts?|use|get into|see into|tools|permissions?|rights|log ?ins?|portals?", low):
        return "what", person, None, ""
    if person and not system and has(NEW, low):
        return "join", person, None, ""
    if person and system and has(GIVE, low):
        why = re.search(r"\b(?:because|so that|so|for|to)\b (.+)$", low[found[1].end():])
        return "give", person, system, why[0] if why else ""
    return None


def answer(desk, text):
    """What Mello says to it, or None if it is something else."""
    staff = office.staff(desk)
    with staff.open() as db:
        people = [dict(r) for r in db.execute("SELECT name, role, started, ended FROM people ORDER BY name")]
    if not people:
        return None
    access = Access(staff.file.with_name("access.sqlite"), people, staff.today, getattr(desk, "me", None))
    low = " ".join(str(text).split()).casefold()
    asked = read(text, list(access.people))
    if not asked and not (access.file.exists() and re.match(r"(?:it'?s |it is )?(?:for|because|so (?:that|he|she|they)|to)\b", low)):
        return None
    with access.open() as db:
        if asked and asked[0] in ("approve", "decline") and "request" not in low and not db.execute("SELECT 1 FROM requests WHERE state='waiting' AND id=?", (asked[3],)).fetchone():
            return None  # A number that is about something else.
        if not asked:  # The reason that was just asked for, if it comes within a few minutes.
            since = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
            r = db.execute("SELECT * FROM requests WHERE state='reason' AND asked>=? ORDER BY id DESC", (since,)).fetchone()
            if not r or len(low) > 150 or str(text).rstrip().endswith("?"):
                return None
            asked = ("give", r["person"], next(s for s in SYSTEMS if s in r["systems"]), " ".join(str(text).split()))
        what, person, system, why = asked
        if what in ("approve", "decline"):
            said, more = access.decide(db, int(why), what == "approve")
        elif what == "give":
            said, more = access.give(db, person, system, why)
        elif what == "take":
            said, more = access.take(db, person, system)
        elif what == "join":
            said, more = access.join(db, person, access.people[person]["role"])
        else:
            said, more = access.who(db, system) if what == "who" else access.what(db, person) if what == "what" else access.waiting(db)
        db.commit()
    return {"id": "access", "say": said, "more": more, "rows": [], "how": "", "room": None, "drawer": None}
