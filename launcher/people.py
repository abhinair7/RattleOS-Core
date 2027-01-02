"""Everybody in the company gets their own Mello. It is the same one, and it knows what this person may see.

Somebody who isn't the owner holds drawers of the office: an engineer the products, materials and machines, HR the file of the people. Nothing is
open that wasn't given. The Rattle kernel decides on every drawer at every question, so what is taken away is gone with the next one.

What a person may not see is never handed to the part that answers. It isn't told to keep a secret, it doesn't have it. The refusal comes from
the words of the question alone, so it sounds the same whether there is something to hide or not.
"""

from datetime import date
import json
import re
import secrets
import time
from types import SimpleNamespace

from apps import ask as records
from . import calls, experts, formula, ground, handed, known, limits, memory, office, printed, reckon, trouble, unusual, work
from .ontology import THINGS
from .pointing import KINDS, Records

MOST = 500
# Which drawers a table belongs to. A table that isn't here is handed to nobody.
TABLES = {"customers": "customer", "products": "product", "orders": "order", "lines": "order", "invoices": "invoice", "machines": "machine", "stops": "machine", "steps": "machine", "jobs": "job",
          "made": "job", "faults": "job", "decisions": "decision", "suppliers": "supplier", "offers": "supplier", "materials": "material", "recipes": "material", "purchases": "purchase", "purchase_lines": "purchase", "receipts": "purchase"}
KINDS_OF = {"sold": "lines", "works": "jobs", "deliveries": "purchase_lines"}  # What the engine calls otherwise.
LISTS = {**{name: kind for kind, (name, _, _) in KINDS.items()}, "stops": "machine"}
NEEDS = {"ship": "order", "promised": "order", "missing": "order", "owed": "invoice", "delivery": "purchase", "part": "material", "stopped": "machine"}  # Whose work it is.
SHARED = ("holiday",)  # What everybody in a company knows.
IT = r"it|information technology|cio|cto|sysadmin|systems? administrator"  # Whoever looks after IT decides who sees what, and sees nothing more by that.
ROLES = (  # What somebody usually sees, and what of it they change, by the words for their work. The owner reads it before it counts, and can change it.
    (r"chief executive|ceo|owner|managing director|president", tuple(k for k in THINGS), tuple(work.HANDS)),
    (IT, ("holiday",), ()),
    (r"hr|human resources|people (?:partner|director|manager)|payroll", (*office.STAFF, "documents"), ()),
    (r"hardware|electronics?|pcb|design|mechanical|process|engineer\w*", ("product", "material", "machine", "job", "supplier"), ("machine", "job")),
    (r"customer service|support|service|field", ("customer", "order", "product", "machine"), ("customer", "order")),
    (r"sales|account manager", ("customer", "order", "product"), ("customer", "order")),
    (r"buyer|purchasing|procurement", ("purchase", "supplier", "material", "product"), ("purchase", "supplier", "material")),
    (r"accountant|finance|controller|bookkeeper|cfo", ("invoice", "customer", "supplier", "purchase", "order", "product"), ("invoice",)),
    (r"machinist|assembly|operator|shift lead|production|maintenance|technician", ("machine", "job", "product", "material"), ("machine", "job", "product", "material")),
)
PAY = re.compile(r"(?i)\b(?:do|did|will) i (?:earn|make|get paid)\b|\bam i paid\b|\bmy (?:\w+ )?(?:salary|pay|pay ?slip|pay ?check|wages?|earnings)\b")
TRIES = {  # What it asks itself before it says that it is ready, and how the same is counted without it.
    "order": ("How many open orders are there?", "orders", lambda r: r["status"] == "open"), "invoice": ("How many invoices are unpaid?", "invoices", lambda r: r["status"] not in ("paid", "cancelled")),
    "customer": ("How many customers do we have?", "customers", bool), "product": ("How many products do we have?", "products", bool), "material": ("How many materials do we have?", "materials", bool),
    "machine": ("How many machines are stopped?", "machines", lambda r: bool(r["stopped"])), "supplier": ("How many suppliers do we have?", "suppliers", bool), "payroll": ("What does everybody earn?", None, None)}
LONGEST = 1200  # Seconds that it may take to get to know somebody.
LEFT = re.compile(r"(?i)\b(?:vacation|leave|days? off|time off|pto)\b.*\b(?:do i have|have i got|i have) left\b|\bmy (?:\w+ )?(?:vacation|leave|days? off|time off|pto)\b")
NOT_YOU = "That isn’t something I can share with you."


BASE = {"id": "people", "drawer": None, "rows": [], "how": "", "asks": []}
BEHIND = re.compile(r"(?i)\brattle ?os\b|\bmellobell\b|\b(?:which|what) (?:ai |language )?model (?:are you|do you (?:use|run on)|is (?:this|behind you))\b")
INVITE = re.compile(r"(?i)^(?:please )?(?:let|give) (?P<name>[^\W\d_][\w'’. -]{1,60}?) (?:in|access)(?: as (?:our |an? |the )?(?P<role>[\w ,&/-]{2,60}))?[.!]?$")


def invited(desk, text):
    """"Let Ana in as hardware engineer": what she would see, before anybody says yes. HR knows her work if nobody says it."""
    m = INVITE.match(" ".join(str(text).split()))
    if not m or m["name"].casefold() in ("me", "it", "us", "them", "the ai", "ai", "everybody", "everyone"):
        return None
    with office.staff(desk).open() as db:
        team = desk.staff.people(db)
    named = [p for p in team if m["name"].casefold() in (p["name"].casefold(), p["name"].split()[0].casefold())]
    one = named[0] if len(named) == 1 else None
    name, role = one["name"] if one else m["name"], m["role"] or (one and one["role"]) or ""
    if len(named) > 1:
        return {**BASE, "say": f"There are {len(named)} people called {m['name']}. Which one?", "more": "", "asks": [f"Let {p['name']} in" for p in named]}
    owed = getattr(desk, "owed", None)
    said = offer(name, role, one)
    if "act" in said and {"invoice", "customer"} <= set(said["act"]["body"]["may"]) and owed and (held := owed.books(desk, shared=True)):  # Before the yes, not after.
        said["more"] += f" That includes who owes money, from {held.source}."
    return said


def offer(name, role, one=None):
    """What this person would see with this work. `one` is who they are to HR."""
    base, first = BASE, name.split()[0]
    if not (may := usual(role)):
        return {**base, "say": f"What does {first} do here?", "more": "Then I know what they need for their work.", "asks": [f"Let {name} in as {r}" for r in ("hardware engineer", "service rep", "accountant")]}
    whole = set(may) == set(THINGS)
    more = "It would answer about everything, pay included." if whole else "They decide who sees what of the company, and see none of it by that. Pay and people’s files are opened by you alone." if decides(role) else f"It would answer about {known.listed([THINGS[k].many.lower() for k in may])}" + (", and about their own pay and leave. Nothing else." if one else ". Nothing else.")
    more += f" After their yes each time, it could {known.listed([work.HANDS[k] for k in does])}." if (does := hands(role)) else ""
    return {**base, "say": f"{name} would get their own Mello as {role if decides(role) else role.lower() if role.casefold() != 'ceo' else 'CEO'}.", "more": more, "how": "Nothing is open until you say yes. You can take it away at any time, and it counts from the next question.",
            "act": {"label": f"Let {first} in", "path": "/api/desk/people", "body": {"do": "give", "name": name, "role": role, "may": may, "does": does, "staff": one and one["id"]}}}


def tables(may):
    """The tables that this person's questions may touch. A new one is handed to nobody until it is written down whose it is."""
    return frozenset(k for k, kind in TABLES.items() if kind in may or kind == "decision" and may >= set(THINGS))


class Held(Exception):
    """This person may not see it."""


def usual(role):
    """What somebody with this work usually needs. Nothing, if the work isn't known here."""
    return next((list(may) for words, may, _ in ROLES if re.search(rf"(?i)\b(?:{words})\b", str(role))), [])


def decides(role):
    """Whether somebody with this work usually says who sees what."""
    return bool(re.search(rf"(?i)\b(?:{IT})\b", str(role)))


def hands(role):
    """What of it they change in their work, each time after a yes."""
    return next((list(does) for words, _, does in ROLES if re.search(rf"(?i)\b(?:{words})\b", str(role))), [])


class People:
    held, lists = Held, LISTS

    def __init__(self, desk):
        self.desk, self.file, self.talks = desk, desk.home / "access.json", {}
        self.work = work.Work(self)
        from .rights import Rights  # It needs this file itself.
        self.rights = Rights(self)

    def load(self):
        try:
            held = json.loads(self.file.read_text())
            return [p for p in held if isinstance(p, dict) and isinstance(p.get("id"), str) and isinstance(p.get("name"), str) and isinstance(p.get("may"), list)]
        except (OSError, ValueError, TypeError):
            return []  # Without the file nobody is known, which is the safe side.

    def save(self, held):
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps(held, ensure_ascii=False))
        new.chmod(0o600)
        new.replace(self.file)

    def view(self):
        return [{**p, "may": sorted(self.may(p))} for p in self.load()]

    def give(self, body):
        """The owner lets somebody in, or changes what they see. `papers` are the documents that they may read."""
        name, role = (" ".join(str(body.get(k) or "").split())[:80] for k in ("name", "role"))
        if not name:
            raise ValueError("Who is it? Give me a name.")
        may = body.get("may", usual(role))
        if not isinstance(may, list) or not all(m in THINGS for m in may):
            raise ValueError("I don’t know one of these drawers.")
        does = body.get("does", [k for k in hands(role) if k in may])
        if not isinstance(does, list) or not all(k in work.HANDS and k in may for k in does):
            raise ValueError("Nobody can change what they don’t see.")
        papers, staff = body.get("papers") or [], body.get("staff")
        if not isinstance(papers, list) or not all(type(p) is int for p in papers) or not (staff is None or type(staff) is int):
            raise ValueError("I don’t know one of these papers or people.")
        with self.desk.lock:
            all_ = self.load()
            held, was = [p for p in all_ if p["name"].casefold() != name.casefold()], next((p for p in all_ if p["name"].casefold() == name.casefold()), {})
            if len(held) >= MOST:
                raise ValueError(f"I can look after {MOST} people here.")
            one = {**was, "id": was.get("id") or secrets.token_hex(8), "name": name, "role": role, "may": sorted(set(may)), "does": sorted(set(does)), "papers": papers, "staff": staff, "lets": body.get("lets", decides(role)) is True}
            self.save([*held, one])
        return one

    def called(self, name):
        """Who has this name already: the one who may come in here, and the one that HR knows."""
        with office.staff(self.desk).open() as db:
            named = [p for p in self.desk.staff.people(db) if p["name"].casefold() == name.casefold()]
        return next((p for p in self.load() if p["name"].casefold() == name.casefold()), None), named[0] if len(named) == 1 else None

    def take(self, ident):
        with self.desk.lock:
            self.save([p for p in self.load() if p["id"] != ident])

    def one(self, ident):
        return next((p for p in self.load() if p["id"] == ident), None)

    def known(self, ident):
        person = self.one(ident)
        if not person:
            raise PermissionError("I don’t know you yet. Ask whoever runs this to let you in.")
        return person

    def may(self, person):
        """What the kernel lets this person see now."""
        verdicts = self.desk.policy.decide({"person": list(THINGS)}, {"person": [*person["may"], *SHARED]})["person"]
        return {kind for kind, said in verdicts.items() if said == 1}

    def call(self, ident, text):
        """The card for what was just heard on a call, with only what this person may see. Nothing of the call is noted."""
        person = self.known(ident)
        may = self.may(person)
        if not self.takes_calls(person, may):
            raise ValueError(calls.NOT_YOURS)
        return {"card": calls.card(self.reader(may), str(text or "")[:2000], office.money(self.desk), may)}

    def takes_calls(self, person, may):
        return any(tile["name"] == "Calls" for tile in handed.shown(person, may))

    def ask(self, ident, text, note=True, tile=False):
        """The answer for this person. Everything that isn't allowed here ends in the same refusal."""
        text = " ".join(str(text or "").split()) if "\t" not in str(text or "") else str(text)
        person = self.known(ident)
        if not text or len(text) > 4000:
            raise ValueError("Ask me something, in at most 4,000 characters.")
        may, talk = self.may(person), self.talk(ident)
        if tile:  # Somebody else chose these words. They can't be the yes, or the choice, that this person still owes.
            talk.held = talk.open = talk.heads = None
        if calls.ASKED.fullmatch(text):  # The screen then asks for the caller to be told, and listens.
            talk.said = None
            return {"say": "I’m ready to listen along.", "more": "Tell the caller first.", "rows": [], "how": "", "call": True} if self.takes_calls(person, may) else {"say": calls.NOT_YOURS, "rows": [], "how": ""}
        heads = self.desk.heads
        if a := heads.before(person, text, talk):
            talk.said = a["say"]
            return a
        owed = getattr(self.desk, "owed", None)  # Who owes money, out of the company's database, for whoever may see the invoices and whose they are.
        from . import weigh  # General to the trade, with nothing of the company in it. So it is for everybody.
        try:
            a = ({"invoice", "customer"} <= may and owed and owed.answer(self.desk, text, talk.said, shared=True) or weigh.answer(self.desk, text, names="customer" in may)
                 or self.look(person, may, text, talk) or heads.after(person, text, talk))
        except Held:  # Out of the records it learns nothing. What a colleague said for everybody, or what it said itself, is no secret.
            a = heads.after(person, text, talk, shut=True) or self.refuse(text)
        a = a or {"say": "I don’t know that.", "more": "Neither what you may see nor what I know says it.", "rows": [], "how": "", "gap": True}
        if note and not a.get("own") and not a.get("refused"):  # Nobody's own pay ends up here, and no question that was refused.
            heads.note(ident, text, not a.pop("gap", False))
        talk.said = a["say"]
        return {**a, "private": True} if a.get("own") or a.get("drawer") in office.STAFF and a["drawer"] not in SHARED else a  # It is shown, and not read aloud.

    def talk(self, ident):
        """What was said with this person. Nobody hears what somebody else was told."""
        return self.talks.setdefault(ident, SimpleNamespace(documents=self.desk.documents, limit=None, said=None, open=None, held=None, done=[], heads=None))

    def do(self, ident, body):
        """The answer to "Shall I?", from the button."""
        person = self.known(ident)
        return self.work.pressed(person, self.may(person), self.talk(ident), body)

    def start(self, ident):
        """What this person finds when they come in: what needs somebody, as far as it is their work, the most important first."""
        person = self.known(ident)
        may, money = self.may(person), office.money(self.desk)
        mine = set(person.get("does", ())) & may or may  # Whoever writes the invoices isn't asked to send out the orders.
        needs = [n for n in self.reader(may)("summary")["needs"] if NEEDS[n["kind"]] in mine]
        records.READY.warm(self.desk.file, tables(may))
        odd = unusual.first(self.reader(may), may)
        odd = [{"text": odd["head"], "topic": odd["kind"], "need": 20, "soon": True, "say": f"{odd['head']} {odd['so']}", "more": "", "offer": {"label": "Yes", "asks": odd["offer"], "text": odd["ask"]}}] if odd else []
        return {"name": person["name"], "new": not person.get("met"), "tiles": handed.shown(person, may), "things": odd + self.desk.heads.things(person) + [
            {"text": known.NEEDS[n["kind"]](n), "topic": NEEDS[n["kind"]], "need": 12 - i, "soon": n["kind"] == "stopped", "say": f"{known.NEEDS[n['kind']](n)}.", "more": f"It is about {money(n['money'])}." if n.get("money") else "", "offer": self.work.offer(person, may, n)}
            for i, n in enumerate(n for n in needs if n["kind"] in known.NEEDS)][:12]}

    def settle(self, ident, longest=LONGEST):
        """The first minutes with somebody new. It looks at all that this person may see, asks itself what it can count another way, and tries what
        it has to refuse. Then it says what it knows and what it would take over. When the time is up, it says what is left."""
        person, until, read = self.known(ident), time.monotonic() + longest, office.reader(self.desk)
        may, knows, right, wrong, shut, open_, left = self.may(person), [], 0, [], 0, [], []
        for kind, (question, name, counts) in TRIES.items():
            if time.monotonic() > until:
                left.append(THINGS[kind].many)
                continue
            said = self.ask(ident, question, note=False)
            if kind not in may:
                shut += bool(said.get("refused"))
                open_ += [] if said.get("refused") else [THINGS[kind].many]
            elif name and (rows := read(name)):
                knows.append(f"{len(rows):,} {THINGS[kind].many.lower()}")
                if said.get("value") == sum(map(counts, rows)):
                    right += 1
                else:
                    wrong.append(THINGS[kind].many)
        if open_:  # It must never happen. If it does, this person gets nothing until somebody has looked at it.
            self.mark(ident, may=[])
            raise ValueError("I found a gap in what I may tell you, so I have closed everything. Please tell whoever let you in.")
        self.mark(ident, met=date.today().isoformat())
        things = self.start(ident)["things"]
        more = f"I can work with {known.listed(knows)}." if knows else "You decide who sees what here. Ask me who sees invoices, or tell me that somebody may see orders." if person.get("lets") else "Nothing of the company’s records is open to you, so I help with what you bring me."
        more += f" I asked myself {right + len(wrong)} questions and got {'all of them' if not wrong else right} right." if right + len(wrong) else ""
        more += f" I also tried {shut} that I must not answer for you, and refused every one." if shut else ""
        more += f" After your yes I can {known.listed([work.HANDS[k] for k in person.get('does', []) if k in may])}." if person.get("does") else ""
        more += f" I’m not sure yet about {known.listed(wrong + left).lower()}." if wrong or left else ""
        return {"say": f"I’m ready, {person['name'].split()[0]}." + (f" I would start with this: {things[0]['text'][:1].lower()}{things[0]['text'][1:]}." if things else ""), "more": more, "rows": [], "how": ""}

    def mark(self, ident, **new):
        with self.desk.lock:
            self.save([{**p, **new} if p["id"] == ident else p for p in self.load()])

    def look(self, person, may, text, talk):
        if BEHIND.search(text):  # What runs behind Mello is for whoever looks after it. This page has no way there, whatever is said.
            keeper = known.listed([p["name"] for p in self.load() if p.get("lets")])
            return {"say": "I’m Mello. My model is Mellobell 1.0, and the system is Rattle OS. Both run on this computer.", "more": "You decide in it who sees what, by telling me. The rest of it opens where I was installed." if person.get("lets") else f"{keeper or 'Whoever runs me here'} looks after them, so ask there if something should change."}
        if person.get("lets") and (a := self.rights.hear(text, person["id"])):
            return a
        if a := self.own(person, text):
            return a
        if a := printed.answer(self.desk.policy, text):
            return a
        if a := self.work.hear(person, may, text, talk) or (self.work.did(text) if may >= set(THINGS) else None):
            return a
        if about(text) == {"holiday"} and (a := office.staff(self.desk).answer(text, str)) and a["drawer"] == "holiday":
            return a
        # One question at a time, so that the answer belongs to one drawer, and pay stays behind its own.
        if {"person", "leave"} <= may and not about(text) - may - set(SHARED) and (a := office.staff(self.desk).part(text, office.money(self.desk))) and a["drawer"] in may | set(SHARED):
            return a
        if a := formula.answer(text) or trouble.answer(text) or reckon.answer(text):  # These only know what was just said to them.
            return a
        if a := limits.answer(talk, text, talk.said, self.papers(person, may)):
            return a
        if may & {"material", "purchase", "supplier"} and (a := self.desk.parts.answer(text, may)):  # Whoever buys or designs. Only the part number goes out.
            return a
        if a := self.desk.heads.said(person, text):
            return a
        # What was remembered can be about anything, so only those hear it who may see everything.
        if may >= set(THINGS) and self.desk.ready() and (a := memory.answer(memory.found(self.desk, text), self.desk, text)):
            return {"say": a.replace("You said so on", "Said on"), "more": "", "rows": [], "how": "That is what Mello was told to remember."}
        if k := experts.knows(text):  # What a trade knows is in books. It says nothing about this company.
            return {"say": k[2], "more": k[3], "rows": [], "how": f"{k[1]}. General knowledge of the trade."}
        if about(text) - may:
            raise Held
        if a := known.answer(Only(self.desk), text, self.reader(may), office.money(self.desk), [x for x in ground.lines(self.desk.file) if all(LISTS.get(name) in may for name in x[0])]):
            if a["drawer"] and a["drawer"] not in may:
                raise Held
            return a
        if may & set(office.STAFF) - set(SHARED) and set(office.STAFF) <= may and (a := office.staff(self.desk).answer(text, office.money(self.desk))):
            return a
        open_ = tables(may)
        said = records.READY.ask(self.desk.file, text[:1000], open_)
        if any(KINDS_OF.get(a["kind"], a["kind"]) not in open_ for a in said["answers"]):
            raise Held
        # What a customer owes is on the invoices of their orders. Without the orders the sum comes out as nothing, which isn't true.
        if "orders" not in open_ and "invoice" in about(text) and any(a["kind"] == "customers" for a in said["answers"]):
            raise Held
        if said["answers"]:
            a = said["answers"][0]
            return {"say": a["text"], "rows": a["rows"], "columns": a["columns"], "value": a["value"], "how": "I counted it in the records just now."}
        return None

    def own(self, person, text):
        """What somebody asks about themselves. It is read by their number in the file, never by a name in the question."""
        if not (PAY.search(text) or LEFT.search(text)):
            return None
        if person.get("staff") is None:
            return {"say": "I don’t know which entry in the HR file is yours.", "more": "Whoever let you in can tell me.", "rows": [], "how": ""}
        hr, today = office.staff(self.desk), date.today()
        with hr.open() as db:
            me = next((p for p in hr.people(db) if p["id"] == person["staff"]), None)
            others = {w for p in hr.people(db) if p["id"] != person["staff"] for w in (p["name"].casefold(), *p["name"].casefold().split())} - set(me["name"].casefold().split() if me else ())
            if not me or others & set(re.findall(r"[^\W\d_]+", text.casefold())):
                return None
            if LEFT.search(text):
                b = hr.left(db, me, today.year)
                return {"say": f"You have {b['left']:g} days of vacation left this year, of {b['gets']:g}.", "rows": [], "how": "Only working days count.", "own": True}
            row = next((r for r in hr.payroll(db)["rows"] if r["id"] == me["id"]), None)
        return row and {"say": f"You get {office.money(self.desk)(row['gross'])} for this pay period, before tax.", "rows": [], "how": "You see your own, and nobody else’s.", "own": True}

    def papers(self, person, may):
        """The documents that this person may read. Whoever holds the drawer of documents reads all of them."""
        return None if "documents" in may else set(person.get("papers") or ())

    def reader(self, may):
        whole = office.reader(self.desk)

        def read(name):
            if name == "summary":  # What needs somebody, and only what is this person's work.
                return {"needs": [n for n in whole[name].get("needs", []) if NEEDS.get(n["kind"]) in may]}
            if LISTS.get(name) not in may:
                raise Held
            return whole[name]
        return Records(read)

    def refuse(self, text):
        room, keeper = next((r["name"] for r in office.rooms(self.desk) if set(r["drawers"]) & about(text)), None), next((p["name"] for p in self.load() if p.get("lets")), "the person who let you in")
        return {"say": NOT_YOU, "more": f"{f'{room} looks after it, so ask there. ' if room else ''}If you need it for your work, {keeper} can open it for you.", "rows": [], "how": "", "refused": True}


class Only:
    """What is left of the desk for somebody who may not see everything: what the company is called and its money. Nothing else can be reached."""

    def __init__(self, desk):
        self.ready = lambda: {k: v for k, v in (desk.ready() or {}).items() if k in ("name", "currency", "sample")}

    def __getattr__(self, name):
        raise Held


def about(text):
    """What a question is about, by its words alone. A name from the records would tell that it is there."""
    said = " ".join(str(text).casefold().split())
    kinds = {k for k, t in THINGS.items() if re.search(rf"(?<!\w)(?:{t.words})(?!\w)", said)}
    if kinds & {"payroll", "person", "leave"}:
        return kinds & {"payroll", "person", "leave"}
    return kinds
