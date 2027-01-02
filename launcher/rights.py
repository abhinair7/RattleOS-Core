"""Who sees what, decided in a sentence by the owner or by whoever looks after IT.

All data here is one context, and a person's Mello uses exactly the part of it that is open to them. Whoever looks after IT opens and closes these
parts for others, chooses their tiles and sets new people up. They see nothing more by that, they can't change their own access, and pay, people's
files and the whole drawer of documents stay with the owner. Only the owner lets a new person in. The Rattle kernel is asked at every change, each
one waits for a yes, and all of them are written down with who said it.
"""

import json
import re
import secrets
import threading
import time

from . import handed, known, people, work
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
TILE = r"(?:tile|button|icon|app)"
CALLED = r"(?P<name>[\w'’ &-]{1,24}?)"
GIVE = [rf"(?:give|add) {WHO} (?:a|an|the) {TILE} (?:called|named) {CALLED} (?:that|which) (?:asks|does):? (?P<asks>.{{3,300}}?)",
        rf"(?:give|add) {WHO} (?:a|an|the) {CALLED} {TILE}", rf"(?:add|put) (?:a|an|the) {CALLED} {TILE} (?:for|on|to) {WHO}(?:['’]s (?:screen|mello))?"]
TAKE = [rf"(?:take|remove) (?:the )?{CALLED} {TILE} (?:away )?from {WHO}", rf"(?:remove|take away) {WHO}['’]s {CALLED} {TILE}"]
HAS = [rf"(?:what|which) {TILE}s (?:does|do) {WHO} (?:have|see|get)", rf"show (?:me )?{WHO}['’]s {TILE}s"]
TILES = [(kind, re.compile(rf"(?i)^(?:please )?(?:{one})[.!?]*$")) for kind, some in (("untile", TAKE), ("has", HAS), ("tile", GIVE)) for one in some]
NEW = re.compile(r"(?i)^(?:please )?(?:set up|add|create|let) (?:a )?(?:new user )?(?:called )?(?P<name>[^\W\d_][\w'’. -]{0,60}?)(?: in)? as (?:our |an? |the )?(?P<role>[\w ,&/-]{2,60}?)[.!]*$")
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
        if len(text) <= 400 and (a := self.tiles(text, by) or by and self.new(text, by)):
            return a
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

    def tiles(self, text, by):
        """Which tiles somebody has on their screen."""
        for kind, rule in TILES:
            if not (m := rule.match(text)) or not (found := self.named(m["who"])):
                continue
            if by and not (self.people.one(by) or {}).get("lets"):
                return None
            if len(found) > 1:
                return said(f"There are {len(found)} people called {m['who']}. Which one?", asks=[re.sub(re.escape(m["who"]), p["name"], text, count=1) for p in found])
            one = found[0]
            has = handed.of(one, self.people.may(one))
            if kind == "has":
                return said(f"{one['name']} has {len(has)} {'tile' if len(has) == 1 else 'tiles'}.", columns=["Tile", "Asks"], rows=[[t["name"], " Then: ".join(t["asks"]) or ", ".join(r["name"] for r in handed.rows(t["name"], one, self.people.may(one)))] for t in has])
            name = " ".join(m["name"].split())
            if kind == "untile":
                if not (gone := next((t for t in has if t["name"].casefold() == name.casefold()), None)):
                    return said(f"{one['name']} has no tile called {name}.")
                return self.offer({"kind": kind, "id": one["id"], "kinds": [], "name": gone["name"], "asks": []}, by)
            app = handed.app(name)
            steps = [s.strip(" .") for s in re.split(r"(?i)\s*(?:;|,? (?:and )?then )\s*", m.groupdict().get("asks") or "") if s.strip(" .")]
            if not steps and not app:
                return said(f"What should the {name} tile ask?", f"There are apps for {known.listed([a[0] for a in handed.APPS])}. For one of your own, say “Give {one['name'].split()[0]} a tile called {name} that asks …”, with “then” between the steps.")
            steps = [s[0].upper() + s[1:] for s in steps]
            return self.offer({"kind": kind, "id": one["id"], "kinds": [], "name": app[0] if app and not steps else name[0].upper() + name[1:], "asks": steps}, by)
        return None

    def new(self, text, by):
        """Somebody who looks after IT sets up a colleague. The owner does it in their own words elsewhere."""
        if not (m := NEW.match(text)) or not (self.people.one(by) or {}).get("lets"):
            return None
        return self.offer({"kind": "new", "id": "", "kinds": [], "name": " ".join(m["name"].split()), "role": " ".join(m["role"].split())}, by)

    def may_have(self, role):
        """What IT can open for somebody new: the usual of their work, without what only the owner opens."""
        wanted = [k for k in people.usual(role) if k in GIVES]
        verdicts = self.people.desk.policy.decide({"it": wanted}, {"it": list(GIVES)})["it"] if wanted else {}
        return [k for k in wanted if verdicts.get(k) == 1]

    def named(self, name):
        all_, name = self.people.load(), name.casefold()
        return [p for p in all_ if p["name"].casefold() == name] or [p for p in all_ if p["name"].split()[0].casefold() == name]

    def tell(self, kind, m):
        all_ = self.people.load()
        if kind == "log":
            return self.log()
        if kind == "all":
            return said(f"{len(all_)} {'person has' if len(all_) == 1 else 'people have'} their own Mello here." if all_ else "Nobody but the owner sees anything.", "The owner sees everything.",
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
        if change["kind"] == "new":
            if not (self.people.one(by) or {}).get("lets"):
                return people.NOT_YOU
            if any(p["name"].casefold() == change["name"].casefold() for p in self.people.load()):
                return f"{change['name']} has their own Mello already."
            if people.decides(change["role"]):
                return "Only the owner says who decides about access."
            return None if self.may_have(change["role"]) else f"I don’t know what a {change['role']} needs. Ask the owner to let them in."
        if not one:
            return "They don’t have access any more."
        if by is None:
            return None
        me = self.people.one(by)
        if not me or not me.get("lets"):
            return people.NOT_YOU
        if by == change["id"] and change["kind"] not in ("tile", "untile"):  # A tile opens nothing.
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
        if change["kind"] == "new":
            may = self.may_have(change["role"])
            return self.held(change, by, f"{change['name']} would get their own Mello as {change['role'].lower()}.", f"It would answer about {names(may)}. Pay and people’s files are opened by the owner alone.", f"Set up {change['name'].split()[0]}")
        one, kinds = self.people.one(change["id"]), change["kinds"]
        first, may = one["name"].split()[0], set(one["may"])
        if change["kind"] in ("tile", "untile"):
            name, asks, sees = change["name"], change["asks"], self.people.may(one)
            what = "app" if handed.app(name) and not asks else "tile"
            if change["kind"] == "untile":
                return self.held(change, by, f"{one['name']} would no longer have the {name} {what}.", "What they may see stays as it is.", "Take it off")
            has = handed.of(one, sees)
            if len(has) >= handed.MOST and name not in [t["name"] for t in has]:
                return said(f"{first} has {handed.MOST} tiles, and more than that nobody finds their way around. Take one off first.")
            if len(asks) > handed.STEPS:
                return said(f"Keep a tile to {handed.STEPS} steps. Split it in two.")
            lacks = handed.lacks(change, one, sees, people.about) - set(people.SHARED)
            if asks:
                more = "It asks, in this order: " + " Then: ".join(asks) + " " if len(asks) > 1 else f"It asks: {asks[0]} "
                more += "It shows only what they may see, and whatever changes something waits for their yes."
                more += f" {first} can’t see {names(lacks)} yet, so that part would be refused. Open it first, or leave it out." if lacks else ""
                return self.held(change, by, f"{one['name']} would get a tile called {name}.", more, f"Give it to {first}")
            here = [r["name"] for r in handed.rows(name, one, sees)]
            more = f"Today it holds: {known.listed(here)}." if here else f"{first} can’t see anything in it yet, so it stays hidden."
            more += f" Open {names(lacks)} and it holds the rest." if lacks else ""
            return self.held(change, by, f"{one['name']} would get the {name} app.", more, f"Give it to {first}")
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
        return self.held(change, by, say, more, label)

    def held(self, change, by, say, more, label):
        """It waits for a yes: a button on the owner's page, a word in a colleague's Mello."""
        if by is None:
            return said(say, more, act={"label": label, "path": "/api/desk/people", "body": {"do": "rights", **change}})
        held = {"id": secrets.token_hex(8), "until": time.monotonic() + work.OPEN, "run": lambda: self.change(change, by)}
        self.people.talk(by).held = held
        return said(say, more, act={"id": held["id"], "label": label})

    def change(self, change, by=None):
        """After the yes. Whether it may be is asked once more, since a right may be gone by then."""
        kinds = change.get("kinds")
        if change.get("kind") not in ("open", "close", "out", "make", "unmake", "tile", "untile", "new") or not isinstance(kinds, list) or not set(kinds) <= set(THINGS):
            raise ValueError("I don’t know how to do that.")
        with self.lock:
            if why := self.why_not(change, by):
                return said(why)
            one, kind = self.people.one(change["id"]), change["kind"]
            if kind in ("tile", "untile"):
                name, asks = str(change.get("name") or "")[:24], change.get("asks")
                if not name or not isinstance(asks, list) or len(asks) > handed.STEPS or not all(isinstance(s, str) and len(s) <= 300 for s in asks) or kind == "tile" and not asks and not handed.app(name):
                    raise ValueError("I don’t know how to do that.")
                has = [t for t in handed.of(one, self.people.may(one)) if t["name"].casefold() != name.casefold()]
                self.people.mark(one["id"], tiles=(has + [{"name": name, "asks": asks}] if kind == "tile" else has)[:handed.MOST])
            elif kind == "new":
                may = self.may_have(change["role"])
                one = self.people.give({"name": change["name"], "role": change["role"], "may": may, "does": [k for k in people.hands(change["role"]) if k in may], "lets": False})
            elif kind == "out":
                self.people.take(one["id"])
            elif kind in ("make", "unmake"):
                self.people.mark(one["id"], lets=kind == "make")
            else:
                may = set(one["may"]) | set(kinds) if kind == "open" else set(one["may"]) - set(kinds)
                self.people.mark(one["id"], may=sorted(may), does=[k for k in one.get("does", ()) if k in may])
            did = {"open": f"{one['name']} sees {names(kinds)} now.", "close": f"{one['name']} doesn’t see {names(kinds)} any more.", "out": f"{one['name']} has no access any more.",
                   "make": f"{one['name']} decides who sees what now.", "unmake": f"{one['name']} doesn’t decide who sees what any more.",
                   "tile": f"{one['name']} has the {change.get('name')} {'app' if handed.app(change.get('name') or '') and not change.get('asks') else 'tile'} now.", "untile": f"{one['name']} doesn’t have the {change.get('name')} {'app' if handed.app(change.get('name') or '') else 'tile'} any more.", "new": f"{one['name']} is set up."}[kind]
            with self.file.open("a", encoding="utf-8") as log:
                log.write(json.dumps({"at": int(time.time()), "by": by and self.people.one(by)["name"], "said": did}, ensure_ascii=False) + "\n")
            self.file.chmod(0o600)
        if change["kind"] == "new":  # Whoever set them up gets no way in. Otherwise a made-up person would be a way to see what IT may not.
            return said(did, "The first time, they open Mello on this computer and say their name. The owner checks the number on their screen and lets them in.", done=True)
        return said(did, done=True)

    def log(self):
        try:
            lines = [json.loads(x) for x in self.file.read_text(encoding="utf-8").splitlines()[-200:]]
        except (OSError, ValueError):
            lines = []
        rows = [[time.strftime("%B %d, %H:%M", time.localtime(x["at"])).replace(" 0", " "), x["by"] or "The owner", x["said"]] for x in reversed(lines)]
        return said(f"Access was changed {'once' if len(rows) == 1 else f'{len(rows)} times'}." if rows else "Nobody has changed anybody’s access.", columns=["When", "Who", "What"], rows=rows)
