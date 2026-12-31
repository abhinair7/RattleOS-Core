"""Who sees what, decided in a sentence by the owner or by whoever looks after IT.

All data here is one context, and a person's Mellobell uses exactly the part of it that is open to them. Whoever looks after IT opens and closes these
parts for others. They see nothing more by that, they can't change their own access, and pay, people's files and the whole drawer of documents stay
with the owner. The Rattle kernel is asked at every change, each one waits for a yes, and all of them are written down with who said it.
"""

import json
import re
import secrets
import threading
import time

from . import known, people, work
from .ontology import THINGS

OWNERS = ("person", "leave", "payroll", "documents")  # Contracts lie among the documents, and they say what somebody earns.
GIVES = tuple(k for k in THINGS if k not in OWNERS)
SEE = r"(?:see|read|look at|look into|access|get|use)"
WHO = r"(?P<who>[^\W\d_][\w'’. -]{0,60}?)"
WHAT = r"(?P<what>[\w'’ ,-]{2,80}?)"
END = r"(?: any ?more| again| too| as well| now| please)?[.!]*$"
ALL = r"(?:who (?:sees|gets to see|may see|can see|is allowed to see) what|(?:the |everybody.s |everyone.s |people.s )?(?:access|rights|permissions))"
CLOSE = [rf"(?:do not|don.t|no longer|stop) (?:let|letting|allow|allowing) {WHO} (?:to )?(?:{SEE}|seeing|reading) {WHAT}", rf"{WHO} (?:(?:may|can|should|must|is) ?(?:not|n.t|no longer)|can.t|isn.t|shouldn.t|mustn.t)(?: be)?(?: allowed to)?(?: to)? {SEE} {WHAT}",
         rf"(?:close|hide|lock) {WHAT} (?:for|from|to) {WHO}", rf"take {WHAT} away from {WHO}", rf"take away {WHAT} from {WHO}"]
OPEN = [rf"(?:let|allow) {WHO} (?:to )?{SEE} {WHAT}", rf"give {WHO} (?:access to|the) {WHAT}", rf"{WHO} (?:may|can|should|is allowed to)(?: also| now)? {SEE} {WHAT}", rf"open (?:up )?{WHAT} (?:for|to) {WHO}"]
OUT = [rf"(?:take(?: away)?|remove|revoke|end|cancel) {WHO}['’]s access(?: away)?", rf"(?:lock|shut) {WHO} out"]
MAKE = [rf"(?:let|allow) {WHO} (?:to )?(?:decide|set|manage|look after) {ALL}", rf"{WHO} (?:decides|manages|looks after|may decide|can decide|should decide) {ALL}"]
UNMAKE = [rf"(?:do not|don.t|no longer) let {WHO} (?:decide|set|manage|look after) {ALL}", rf"{WHO} (?:no longer|doesn.t|may not|should not|shouldn.t) (?:decides?|manages?|looks? after) {ALL}"]
READS = {"all": rf"(?:show (?:me )?)?who (?:sees|gets to see|may see|can see|is allowed to see) what|who (?:has|have) access(?: here)?|show (?:me )?{ALL}", "who": rf"who (?:can|may|gets? to|is allowed to|sees|reads)(?: {SEE})? {WHAT}", "what": rf"what (?:can|may|does|is) {WHO} (?:allowed to )?{SEE}", "log": r"(?:who|what) changed (?:about |in |the )?(?:who sees what|access|rights|permissions)"}
RULES = [(kind, re.compile(rf"(?i)^(?:please )?(?:{one}){END}")) for kind, some in (("unmake", UNMAKE), ("make", MAKE), ("close", CLOSE), ("open", OPEN), ("out", OUT)) for one in some]
READS = {k: re.compile(rf"(?i)^(?:{v})\??$") for k, v in READS.items()}
PAY = re.compile(r"(?i)^(?:the |everybody.s |everyone.s |people.s )?pay$|\bsalar|\bwages?\b|\bpayroll\b")


def drawers(text):
    """The drawers that somebody means with these words."""
    text = text.strip()
    if re.fullmatch(r"(?i)(?:everything|all(?: of it)?|all (?:the )?data)", text):
        return set(THINGS)
    return {"payroll"} if PAY.search(text) else {k for k, t in THINGS.items() if t.many.casefold() == re.sub(r"(?i)^(?:the|our|all|all the) ", "", text).casefold()} or people.about(text)


def names(kinds):
    return known.listed([THINGS[k].many.lower() for k in THINGS if k in kinds] or ["nothing"])


def said(say, more="", **rest):
    return {**people.BASE, "say": say, "more": more, **rest}


class Rights:
    def __init__(self, held):
        self.people, self.file, self.lock = held, held.desk.home / "rights.jsonl", threading.Lock()  # The company’s own lock is taken by what it calls.

    def hear(self, text, by=None):
        """What a sentence would change, or who sees what. `by` is the colleague who looks after IT, and None is the owner. None if it is about something else."""
        text = " ".join(str(text).split())
        if len(text) > 200:
            return None
        for kind, rule in READS.items():
            if m := rule.match(text):
                return self.tell(kind, m.groupdict())
        for kind, rule in RULES:
            if (m := rule.match(text)) and (found := self.named(m["who"])):
                if len(found) > 1:
                    return said(f"There are {len(found)} people called {m['who']}. Which one?", asks=[re.sub(re.escape(m["who"]), p["name"], text, count=1) for p in found])
                kinds = drawers(m["what"]) if "what" in m.groupdict() else set()
                if kind in ("open", "close") and not kinds:
                    return said(f"What of the company should {found[0]['name'].split()[0]} {'see' if kind == 'open' else 'not see'}?", f"I know {names(THINGS)}.")
                return self.offer({"kind": kind, "id": found[0]["id"], "kinds": sorted(kinds)}, by)
        return None

    def named(self, name):
        all_, name = self.people.load(), name.casefold()
        return [p for p in all_ if p["name"].casefold() == name] or [p for p in all_ if p["name"].split()[0].casefold() == name]

    def tell(self, kind, m):
        all_ = self.people.load()
        if kind == "log":
            return self.log()
        if kind == "all":
            return said(f"{len(all_)} {'person has' if len(all_) == 1 else 'people have'} their own Mellobell here." if all_ else "Nobody but the owner sees anything.", "The owner sees everything.",
                        columns=["Who", "Sees"], rows=[[p["name"] + (", decides who sees what" if p.get("lets") else ""), names(self.people.may(p))] for p in all_])
        if kind == "what":
            if len(found := self.named(m["who"])) != 1:
                return None
            may = self.people.may(found[0])
            return said(f"{found[0]['name']} sees {names(may)}.", f"After their yes they can {known.listed([work.HANDS[k] for k in found[0].get('does', []) if k in may])}." if set(found[0].get("does", [])) & may else "")
        if not (kinds := drawers(m["what"])):
            return None
        who = [p["name"] for p in all_ if kinds <= self.people.may(p)]
        return said(f"{known.listed(who)} {'sees' if len(who) == 1 else 'see'} {names(kinds)}, and so does the owner." if who else f"Only the owner sees {names(kinds)}.")

    def why_not(self, change, by):
        """Why this can't be, in words, or None. It is asked when the sentence is heard, and again at the yes."""
        one, kinds = self.people.one(change["id"]), change["kinds"]
        if not one:
            return "They don’t have access any more."
        if by is None:
            return None
        me = self.people.one(by)
        if not me or not me.get("lets"):
            return people.NOT_YOU
        if by == change["id"]:
            return "Nobody changes their own access. The owner can do it, or somebody else who looks after it."
        if change["kind"] in ("make", "unmake") or change["kind"] == "out" and one.get("lets"):
            return "Only the owner says who decides about access."
        if change["kind"] == "open":
            verdicts = self.people.desk.policy.decide({"it": kinds}, {"it": list(GIVES)})["it"]
            if shut := [k for k in kinds if verdicts.get(k) != 1]:
                return f"Only the owner can open {names(shut)}."
        return None

    def offer(self, change, by):
        """The change in words, and the yes that it waits for."""
        if why := self.why_not(change, by):
            return said(why)
        one, kinds = self.people.one(change["id"]), change["kinds"]
        first, may = one["name"].split()[0], set(one["may"])
        if change["kind"] == "open" and set(kinds) <= may:
            return said(f"{one['name']} sees {names(kinds)} already.")
        if change["kind"] == "close" and set(kinds) <= set(people.SHARED):
            return said(f"Everybody here knows the {names(kinds)}.")
        if change["kind"] == "close" and not set(kinds) & may:
            return said(f"{one['name']} doesn’t see {names(kinds)} anyway.")
        say = {"open": f"{one['name']} would also see {names(set(kinds) - may)}.", "close": f"{one['name']} would no longer see {names(set(kinds) & may)}.", "out": f"{one['name']} would lose their access.",
               "make": f"{one['name']} would decide who sees what.", "unmake": f"{one['name']} would no longer decide who sees what."}[change["kind"]]
        more = {"make": f"They see nothing more by that. They can’t change their own access, and only you open {names(OWNERS)}.", "open": "They only see it, and change nothing in it."}.get(change["kind"], "It counts from the next question.")
        label = {"open": f"Open it for {first}", "close": f"Close it for {first}", "out": "Take it away"}.get(change["kind"], "Yes, do it")
        if by is None:
            return said(say, more, act={"label": label, "path": "/api/desk/people", "body": {"do": "rights", **change}})
        held = {"id": secrets.token_hex(8), "until": time.monotonic() + work.OPEN, "run": lambda: self.change(change, by)}
        self.people.talk(by).held = held
        return said(say, more, act={"id": held["id"], "label": label})

    def change(self, change, by=None):
        """After the yes. Whether it may be is asked once more, since a right may be gone by then."""
        kinds = change.get("kinds")
        if change.get("kind") not in ("open", "close", "out", "make", "unmake") or not isinstance(kinds, list) or not set(kinds) <= set(THINGS):
            raise ValueError("I don’t know how to do that.")
        with self.lock:
            if why := self.why_not(change, by):
                return said(why)
            one, kind = self.people.one(change["id"]), change["kind"]
            if kind == "out":
                self.people.take(one["id"])
            elif kind in ("make", "unmake"):
                self.people.mark(one["id"], lets=kind == "make")
            else:
                may = set(one["may"]) | set(kinds) if kind == "open" else set(one["may"]) - set(kinds)
                self.people.mark(one["id"], may=sorted(may), does=[k for k in one.get("does", ()) if k in may])
            did = {"open": f"{one['name']} sees {names(kinds)} now.", "close": f"{one['name']} doesn’t see {names(kinds)} any more.", "out": f"{one['name']} has no access any more.",
                   "make": f"{one['name']} decides who sees what now.", "unmake": f"{one['name']} doesn’t decide who sees what any more."}[kind]
            with self.file.open("a", encoding="utf-8") as log:
                log.write(json.dumps({"at": int(time.time()), "by": by and self.people.one(by)["name"], "said": did}, ensure_ascii=False) + "\n")
            self.file.chmod(0o600)
        return said(did, done=True)

    def log(self):
        try:
            lines = [json.loads(x) for x in self.file.read_text(encoding="utf-8").splitlines()[-200:]]
        except (OSError, ValueError):
            lines = []
        rows = [[time.strftime("%B %d, %H:%M", time.localtime(x["at"])).replace(" 0", " "), x["by"] or "The owner", x["said"]] for x in reversed(lines)]
        return said(f"Access was changed {'once' if len(rows) == 1 else f'{len(rows)} times'}." if rows else "Nobody has changed anybody’s access.", columns=["When", "Who", "What"], rows=rows)
