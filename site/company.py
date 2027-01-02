"""Mello with the made-up company, for a page in a browser. It is the same code that answers in Rattle OS.

A browser has no other programs, no models and no files of its own. What the office asks a desk for stands here, and the answer is that there is none.
Nothing leaves the page: the company is made when the page opens, and it is gone when the page is closed.
"""

from contextlib import closing
import json
from pathlib import Path
import re
import secrets
import subprocess
import threading
from types import SimpleNamespace

from apps import ask, business
from apps.staff import Staff
from launcher import counsel, experts, office, ontology, talk, voice, weigh

NAME = "Example company"
ME, ROLE = "Grace Lin", "Finance director"  # Who is signed in on this page. Made up, like everybody here.
BUILDS = re.compile(r"\b(agents?|assistant|(chat)?bot|copilot|automat\w+|worker)\b", re.I)
SHOWS = {  # What a person sees of each record, to check an answer.
    "order": ("Order", "Customer", "Day", "Status", "Worth"), "customer": ("Customer", "Contact", "Orders", "Owes"), "invoice": ("Invoice", "Customer", "Due", "Status", "Worth"),
    "product": ("Product", "In stock", "Reorder at", "Price"), "material": ("Material", "In stock", "Reorder at", "On its way"), "machine": ("Machine", "Does", "Now"),
    "job": ("Work order", "Product", "Machine", "Good", "Of", "Due", "Status"), "purchase": ("Purchase order", "Supplier", "Ordered", "Status", "Worth"), "supplier": ("Supplier", "Contact", "Open orders"),
    "runs": ("Machine", "Product", "Began", "Cut off by a stop", "Good", "Scrap"), "stops": ("Machine", "Reason", "Began", "Ended"),
}


# What only a page in a browser is asked, or can't do here.
ONLY_HERE = ((r"is (?:my|our) data (?:safe|secure|private)|where (?:is|does) (?:my|our) data(?: go)?",  # On a computer this opens a screen.
              "This is made-up sample data, and what you type isn’t sent anywhere. On your own computer, your records stay on your computer unless you connect a cloud or say yes."),
             (r"is (?:this|that|it) (?:real|made up|fake|sample)(?: data)?|are these real (?:numbers|records|companies)", "No. The company, its records and its people are made up."),
             (r"how (?:do|can) (?:i|we) (?:try|use|run|test) (?:this|it|you)\b.*", "Use “Run it on your Mac” at the top. There you give me your own files or database."),
             (r"(?:does|can) (?:this|it|you) (?:work|run) (?:offline|without (?:the )?internet)", "Yes. On your own computer it works with no internet."),
             (r"can (?:i|we) trust (?:this|these|the|your) (?:numbers|figures|answers?)|are (?:these|the|your) (?:numbers|figures|answers) (?:right|correct)",
              "The figures are worked out from the records with exact math. No language model writes them. These records are made up."),
             (r"how do you work|how does (?:this|it|mello) work", "I read your question and work it out from the records with exact math. No language model writes the answer, and a change waits for your yes."),
             (r"what (?:can[’']?t|cannot|can not) you do|what don[’']?t you do", "I don’t run commands, change code or touch a cloud account, and I don’t write to your other systems. I answer from records, say what to weigh, and get things ready for your yes."),
             (r"(?:export|download) (?:this|that|it|these|them)\b.*", "Not from this page, except a report: say “make a one page report”. On your own computer, your tables can be saved as files."))
# Other words for a question that the records answer.
MEANT = ((r"do we (?:need|have) to (?:buy|order) (?:any |more )?(?:materials|anything)", "what should we order"),
         (r"what[’']?s in stock|what do we have in stock|show (?:me )?(?:the )?stock", "what is running low"),
         (r"who works (?:in|on) .+", "how many employees do we have"),
         (r"(?:are there )?any (?:problems|issues|risks)(?: i should know about)?", "what should I worry about"),
         (r"is (?:it|this|mello) free", "how much does it cost"),
         (r"(?:email|message) (.+?) about (?:the |their )?(?:money|invoices?|payments?)", r"write a reminder to \1"),
         (r"(?:give me )?(?:a |the )?(?:summary|overview)", "what should I worry about"),
         (r"why (?:are|is|did) (?:our )?(?:sales|orders|revenue) (?:up|down|go up|go down)", "compare this month with last month"))


class Desk:
    def __init__(self, home):
        self.home, self.file, self.lock = Path(home), Path(home) / "company.sqlite", threading.RLock()
        self.home.mkdir(parents=True, exist_ok=True)
        business.start(self.file, NAME, "USD", 0, True)
        (self.home / "staff").mkdir(exist_ok=True)
        self.staff = Staff(self.home / "staff" / "staff.sqlite")
        self.staff.sample()
        with self.staff.open() as db:
            db.execute("UPDATE people SET role=? WHERE name=?", (ROLE, ME))
            db.commit()
        self.me, self.waiting, self.last, self.argued = ME, {}, None, None
        self.agents = SimpleNamespace(models=lambda: [], awake=lambda models: None)
        self.bases = SimpleNamespace(view=lambda: {"bases": []})
        self.documents = SimpleNamespace(view=lambda: {"documents": []}, file=self.home / "none")
        self.industry = SimpleNamespace(held=lambda: {}, lines=lambda held: [], hear=lambda *a: [], pick=lambda *a: None, work_out=lambda *a: None)
        self.tower = SimpleNamespace(waiting=lambda reconcile=False: [])

    def halted(self):
        return False

    def allowed(self):
        return {name for name, operation in business.OPERATIONS.items() if not operation[1]}  # Looking up. No change goes through by itself.

    def choices(self):
        return []  # No model runs in a page.

    def names(self, *texts):
        """Whoever and whatever has a name here, so that a question about one of them isn't taken for a question of the trade. Asked
        about some text, it is which of the records that stay here the text names, and none are marked in the example."""
        if texts:
            return []
        read = office.reader(self)
        return [r["name"] for kind in ("machines", "customers", "suppliers", "materials", "products") for r in read(kind)]

    def goes_out(self, text):
        """The page in the browser has no fence of its own. The browser keeps it, and the page says so."""
        return None

    def ready(self):
        with business.closing(business.connect(self.file)) as db:
            return business.company(db)

    def called(self, text):
        read = office.reader(self)
        names = [[kind, r["name"]] for kind in ("machine", "customer", "supplier", "material", "product") for r in read(kind + "s")]
        done = subprocess.run([str(ask.ENGINE), "-"], input=json.dumps({"do": "called", "text": text, "names": names}), capture_output=True, text=True, timeout=20)
        return json.loads(done.stdout)["found"]

    def hold(self, changes, seconds=600, heard=None):
        """Changes that were shown, until somebody decides. The number is good for one answer."""
        self.last = secrets.token_hex(8)
        self.waiting = {self.last: changes}
        return self.last

    def decide(self, body):
        changes = self.waiting.pop(body.get("id") or self.last, None)
        if not changes:
            return {"say": "That was already decided."}
        if body.get("yes") is not True:
            return {"say": "Nothing was changed."}
        done = business.run_all(self.file, changes)
        return {"say": done[0].get("done") or "Done.", "changed": True}

    def change(self, text):
        """The card of a change, as Rattle OS shows it before anything happens."""
        read = office.reader(self)
        state = {name: read(name) for name in ("machines", "orders", "invoices", "work_orders", "purchases", "customers", "suppliers", "products", "materials")}
        try:
            meant = voice.understand(text, state, {})
            if meant["kind"] != "do":
                return None
            _, exact, shown, seal, _ = business.propose_all(self.file, [(meant["name"], meant["arguments"])])[0]
        except business.Refused as error:
            return {"say": str(error)}
        except (KeyError, ValueError):
            return None
        held = {"card": shown, "id": self.hold([(meant["name"], exact, seal)])}
        if found := counsel.against(meant["name"], {**exact, **meant["arguments"]}, read, office.money(self)):
            why, instead, self.argued, _ = found
            return {"say": "I wouldn’t yet.", "more": f"{why} {instead}", "against": True, **held}
        return {"say": "This would change. Say yes and it’s done.", **held}

    def talk(self, body):
        """The way of a question through RattleOS: small talk, the office, the records, a change to agree to, a plan, and then an open no."""
        text, room = str(body.get("text") or "").strip()[:1000], body.get("room")
        if self.waiting and re.fullmatch(r"(?i)(yes|yes,? do it|do it|ok(ay)?|(do|ship) it anyway)[.!]?", text):
            return self.decide({"yes": True})
        if self.waiting and re.fullmatch(r"(?i)(no|no,? thanks|don.t|stop|cancel)[.!]?", text):
            return self.decide({"yes": False})
        if body.get("given") is not None:
            return {"crew": office.do(self, {"do": "crew", "text": text, "given": body["given"], "rest": body.get("rest")})}
        if said := voice.chat(text):
            return {"say": "Goodbye." if "saved" in said else said}
        plain = text.casefold().strip(" .?!")
        if field := next((k for k, e in experts.fields().items() if plain in (k, e["name"].casefold())), None):
            return {"say": experts.welcome(field, False), "room": experts.GUEST + field, "enter": True, "by": self.by([experts.GUEST + field])}
        if re.search(r"(?i)\b(?:connect|hook up|plug in|link)\b.*\b(?:data ?base|postgres\w*|sqlite)\b", text):
            return {"say": "On your own computer, yes. Say “connect our database” there.", "more": "I ask for its address, keep the password in the computer’s keychain, and only read. PostgreSQL and SQLite so far."}
        if a := weigh.answer(self, text):  # A decision: what to weigh before it.
            return {**a, "more": a["more"].replace(" Say “show me” for what to check on each.", ""), "table": a["rows"], "room": None}  # The table already stands under it here.
        for asked, say in ONLY_HERE:
            if re.fullmatch(rf"(?i)(?:{asked})\W*", text):
                return {"say": say}
        for asked, meant in MEANT:
            if found := re.fullmatch(rf"(?i)(?:{asked})\W*", text):
                text = found.expand(meant)
        if back := talk.back(self, text):
            if back.get("letter"):  # Written, and never sent.
                return {"say": back["say"], "more": "Nothing was sent. Read it first.", "letter": back["letter"]}
            if back.get("talk"):  # About Mello itself.
                return {"say": back["say"]}
        said = office.do(self, {"do": "ask", "text": text, "room": room})
        if said.get("crew"):
            return {"crew": said["crew"]}
        if said.get("say"):
            return self.whole(text, {**said, "table": [[str(x) for x in r] for r in said.get("rows") or []]}, [said.get("room")])
        found = ask.everywhere(self.file, lambda text: [], text)["records"]
        if found:
            to = office.where(self, text) or {}
            first = found[0]
            say = first["text"].split(": ")[0].rstrip(".") + "." if (first.get("of") or 0) > 1 and first.get("rows") else first["text"]  # The names stand in the table.
            return self.whole(text, {"say": say, "head": first.get("columns"), "table": (first.get("rows") or [])[:8], "of": first.get("of")}, [to["room"]] if to.get("room") else to.get("also") or [])
        if found := experts.knows(text, [n for n in self.names() if n.casefold() in text.casefold()]):
            field, title, say, more = found
            return self.whole(text, {"id": "craft", "say": say, "more": more, "how": f"This is what the trade says about “{title}”. It isn’t from the records of this company."}, [field if field not in experts.fields() else experts.GUEST + field])
        if BUILDS.search(text) and (plan := office.do(self, {"do": "plan", "text": text})["plan"]) and plan.get("steps"):
            return {"plan": plan, "by": self.by(["software"])}
        if card := self.change(text):
            return card
        to = office.where(self, text, room) or {}
        if str(to.get("room") or "").startswith(experts.GUEST):
            field, by = to["room"][len(experts.GUEST):], self.by([to["room"]])
            if not (notes := [n.split(": ", 1) for n in experts.notes(field, text, 3) if ": " in n and len(set(experts.words(n)) & set(experts.words(text))) > 1]):
                return {"say": "That takes an AI model, and this page has none.", "more": "Rattle OS uses one on your own computer. Here I only say what the records, the notes or a calculation show.", "by": by, "room": to["room"]}
            first, _, rest = notes[0][1].partition(". ")
            return {"say": first.rstrip(".") + ".", "more": rest, "table": notes[1:], "how": f"This is what {by[0]['who']} goes by, word for word. An AI model on your own computer applies it to your case. {experts.fields()[field]['never']}", "by": by, "room": to["room"]}
        return {"say": None}

    def whole(self, text, said, rooms):
        rooms = [r for r in rooms if r]
        near = office.do(self, {"do": "beside", "text": text, "said": said["say"], "room": rooms[0] if len(rooms) == 1 else None})["finds"] if said.get("id") not in ("craft", "instinct") and not said.get("enter") else []
        return {**said, "by": self.by(rooms), "room": rooms[0] if len(rooms) == 1 else None, "beside": [{"say": f["say"], "so": f["so"]} for f in near]}

    def by(self, rooms):
        seen = office.view(self)
        all_ = {r["id"]: r for r in seen["rooms"] + seen["guests"]}
        return [{"who": all_[i]["who"], "for": all_[i]["name"], "guest": bool(all_[i].get("guest"))} for i in rooms if i in all_]

    def drawers(self, body=None):
        return {"drawers": [{"id": d, "name": ontology.THINGS[d].many if d in ontology.THINGS else d.capitalize(), "count": len(self.records(d))} for d in SHOWS]}

    def records(self, kind):
        if kind in office.KINDS:
            return office.reader(self)(office.KINDS[kind][0])
        rows = sorted(business.run(self.file, kind, {}), key=lambda r: r["began"], reverse=True)
        return sorted(rows, key=lambda r: r["machine"])  # One machine after the other, so that a claim about one can be counted.

    def drawer(self, body):
        kind, money = body.get("drawer"), office.money(self)
        if kind not in SHOWS:
            raise ValueError("That drawer isn’t there.")
        day = lambda d: ontology.near(d) if d else ""  # noqa: E731
        stops, clock = business.run(self.file, "stops", {}) if kind == "runs" else [], lambda t: (t or "").replace("T", " ")
        cells = {
            "runs": lambda r: (r["machine"], r["product"], clock(r["began"]), next((s["reason"] for s in stops if s["machine"] == r["machine"] and r["began"] <= s["began"] < (r["ended"] or "")), "Still running" if not r["ended"] else ""), r["good"], r["scrap"]),
            "stops": lambda r: (r["machine"], r["reason"], clock(r["began"]), clock(r["ended"]) or "Not yet"),
            "order": lambda r: (r["id"], r["customer"], day(r["day"]), r["status"], money(r["total"])), "customer": lambda r: (r["name"], r["contact"], r["orders"], money(r["owes"])),
            "invoice": lambda r: (r["id"], r["customer"], day(r["due"]), r["status"], money(r["total"])), "product": lambda r: (r["name"], r["stock"], r["reorder"], money(r["price"])),
            "material": lambda r: (r["name"], f"{r['stock']:g} {r['unit']}", f"{r['reorder']:g}", f"{r['on_order']:g}"), "machine": lambda r: (r["name"], r["kind"], r["stopped"] or r["status"]),
            "job": lambda r: (r["id"], r["product"], r["machine"], r["good"], r["quantity"], day(r["due"]), r["status"]),
            "purchase": lambda r: (r["id"], r["supplier"], day(r["day"]), "late" if r["late"] else r["status"], money(r["total"])), "supplier": lambda r: (r["name"], r["contact"], r["open_purchases"]),
        }[kind]
        return {"head": SHOWS[kind], "table": [[str(x) for x in cells(r)] for r in self.records(kind)]}


def begin(home, engine=None):
    """Make the company. What comes back takes a request as JSON and gives the answer as JSON. `engine` reads questions in a browser, where no other program can be started."""
    if engine:
        def run(command, input=None, **_):
            job = command[1] if command[1:] in (["ask"], ["access"]) else json.loads(input).get("do") if command[1:] == ["-"] else None
            if job not in ("ask", "access", "called"):
                raise OSError("A browser starts no other programs.")
            return SimpleNamespace(stdout=engine(input if job == "ask" else json.dumps({**json.loads(input), "job": job})))
        subprocess.run = run

        def read(file, question, only=None):  # Nothing can stay ready in another program there, so each question brings its records along.
            with business.closing(business.connect(file)) as db:
                return ask.read({k: v if only is None or k in only or not isinstance(v, list) else [] for k, v in ask.gather(db).items()}, question)
        ask.READY = SimpleNamespace(ask=read, close=lambda: None)
    desk = Desk(home)

    def answer(body):
        body = json.loads(body)
        try:
            said = {"talk": desk.talk, "decide": desk.decide, "drawers": desk.drawers, "drawer": desk.drawer}[body["do"]](body)
        except (ValueError, business.Refused) as error:
            return json.dumps({"wrong": str(error)})
        return json.dumps({**said, "waiting": bool(desk.waiting)})  # Whether a change still waits for a yes.
    return answer
