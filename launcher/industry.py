"""Where AI pays in a company, and what its IT team should do first.

Industries are the official ones (NAICS 2022). How work runs in each is in the files of `trades/`, which anybody can read, correct or
add to. The engine (engine/src/reach.rs) finds the set of ideas that brings most when what they share is connected once, and fits it
into the hours the team has. No model is asked, and nothing leaves this computer. Numbers that nobody gave are ranges, and are shown
as that."""

from datetime import date, timedelta
import json
import math
from pathlib import Path
import re
import threading

from .bases import ask as engine

ROOT = Path(__file__).resolve().parent.parent / "trades"
KINDS = ("visits", "makes", "moves", "sells", "grows", "books", "cases", "projects", "network")
NAMED = re.compile(r"\b(?:agent|bot|assistant|model|app|system|workflow|tool)s? (?:that|which|to|who|for)\b|\bbuild (?:me |us )?(?:something|an?|the)\b", re.I)
HOW = re.compile(r"\b(?:where|how)\b.{0,40}\b(?:start|begin|approach|go about|first|pay)|\b(?:start|begin) with\b", re.I)
WANTS = re.compile(r"\b(?:ai|a\.i\.|artificial intelligence|agentic|agents?|automat\w*|where (?:do|should|could|can) (?:we|i) (?:start|begin)|get started|smart(?:er)?|modernis\w*|moderniz\w*|digit\w*)\b", re.I)
WE = re.compile(r"\b(?:we(?:'re|\u2019re)? |our |i (?:run|own|have|work)|my |company|business|firm)", re.I)


def read(name):
    return json.loads((ROOT / f"{name}.json").read_text())


def files():
    """Every file, checked for what the engine and the page rely on. One that somebody added counts as soon as it lies there."""
    out = {p.stem: json.loads(p.read_text()) for p in sorted(ROOT.glob("*.json"))}
    return out.pop("industries")["industries"], out.pop("bases")["bases"], out


def counted(state):
    """What the company's own records already say, so that nobody has to type it."""
    out, since = {}, (date.today() - timedelta(days=90)).isoformat()
    recent = [o for o in state.get("orders") or [] if o["day"] >= since]
    if state.get("machines"):
        out["machines"] = len(state["machines"])
        rates = [m["rate"] for m in state["machines"] if m.get("rate")]
        if rates:
            out["rate"] = sum(rates) / len(rates) / 100
    if len(recent) >= 10:
        out["orders"] = round(len(recent) / 3)
        out["order"] = round(sum(o["total"] for o in recent) / len(recent) / 100)
    good, bad = (sum(r[k] for r in state.get("work_orders") or []) for k in ("good", "scrap"))
    if good + bad >= 200:
        out["scrap"] = round(bad / (good + bad), 4)
    return out


class Industry:
    def __init__(self, desk):
        self.desk, self.file, self.lock = desk, desk.home / "industry.json", threading.Lock()

    def held(self):
        try:
            return json.loads(self.file.read_text())
        except (OSError, ValueError):
            return {}

    def keep(self, held):
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps(held, ensure_ascii=False))
        new.chmod(0o600)
        new.replace(self.file)

    def does(self):
        """What the company does, in a few words, for an agent that works for it."""
        held = self.held()
        found = next((i for i in files()[0] if i["code"] == held.get("code")), None)
        return f"{found.get('short') or found['name']}. {' '.join(files()[2][k]['line'] for k in held['kinds'])}" if found else ""

    # What applies to this company

    def gather(self, held):
        """The numbers, the ideas and the connections for one industry, put together from its kinds of work and what every office has."""
        industries, bases, kinds = files()
        found = next((i for i in industries if i["code"] == held["code"]), None)
        if not found:
            raise ValueError("That industry isn't in the list.")
        parts = [kinds["office"], *(kinds[k] for k in held["kinds"]), *([kinds[found["own"]]] if found.get("own") else [])]
        asks, ideas = {}, []
        for part in parts:
            for a in part.get("asks", []):
                # A trade's own words for a number replace the general ones. Otherwise the first kind of work says what it is.
                if a["key"] not in asks or part["id"] == found.get("own"):
                    asks[a["key"]] = a
            ideas += [{**i, "of": part["id"]} for i in part["ideas"]]
        state = self.desk.state() if self.desk.ready() else {}
        documents = self.desk.documents.view()["rows"] if self.desk.documents.file.exists() else []
        there = {b["id"] for b in bases if b.get("have") and (documents if b["have"] == "documents" else state.get(b["have"]))}
        have = {b["id"]: held.get("have", {}).get(b["id"], b["id"] in there) for b in bases}
        used = {n for i in ideas for n in i["needs"]}
        records = counted(state)
        known = {**{k: v for k, v in records.items() if k in asks}, **held.get("known", {})}
        # How large one part of a company is says how large the others are: 120 technicians aren't a company of 40 people.
        sizes = {k: a["of_staff"] for k, a in asks.items() if a.get("of_staff")}
        told = None if "staff" in known else next((k for k in sizes if k in known), None)
        if told:
            asks["staff"] = {**asks["staff"], "per": told, "low": 1 / sizes[told][1], "high": 1 / sizes[told][0]}
        for k, (low, high) in sizes.items():
            if k != told:
                asks[k] = {**asks[k], "per": "staff", "low": low, "high": high}
        # A number can only rest on one that stands before it.
        line = []
        while len(line) < len(asks):
            line += [k for k, a in asks.items() if k not in line and (not a.get("per") or a["per"] in line)]
        return found, [asks[k] for k in line], ideas, [{**b, "have": have[b["id"]]} for b in bases if b["id"] in used], known

    def work_out(self, held):
        found, asks, ideas, bases, known = self.gather(held)
        left = [i for i in ideas if i["id"] not in held.get("without", [])]
        if not left:
            raise ValueError("Everything is left out. Put one idea back.")
        given = {"asks": asks, "ideas": left, "bases": bases, "known": known, "hour": "hour"}
        said = engine("reach", {**given, "team": held["team"]} if "team" in held else {**given, "spare": ["staff", 0.3, 16, 400]})
        by = {i["id"]: i for i in said["ideas"]}
        return {
            "industry": {**{k: found.get(k) for k in ("code", "name", "short")}, **self.uses(found["code"])}, "kinds": [{"id": k, "name": self.kind(k)} for k in held["kinds"]],
            **{k: said[k] for k in ("order", "year", "low", "high", "pays", "month", "all", "time", "hours", "apart", "together", "months", "cost", "ask", "team")}, "guessed": "team" not in held,
            "ideas": [{**{("what" if k == "does" else k): v for k, v in i.items() if k not in ("loses", "ways", "upkeep", "model", "each", "by")}, **by.get(i["id"], {"does": "out"})} for i in ideas],
            "bases": [{**b, **next(x for x in said["bases"] if x["id"] == b["id"])} for b in bases],
            "numbers": [{**{k: a.get(k) for k in ("key", "ask", "unit")}, **n, "from": "you" if a["key"] in held.get("known", {}) else "records" if a["key"] in known else None} for a, n in ((a, next(n for n in said["numbers"] if n["key"] == a["key"])) for a in asks)],
        }

    @staticmethod
    def uses(code):
        """How many firms in the sector used AI, where the Census Bureau gave a number."""
        sector = lambda c: int(c[:2]) <= int(code[:2]) <= int(c[-2:])
        return next(({k: i.get(k) for k in ("uses", "fewer")} for i in files()[0] if (len(i["code"]) == 2 or "-" in i["code"]) and sector(i["code"])), {})

    def kind(self, k):
        return read(k)["name"]

    def view(self):
        industries, _, kinds = files()
        held = self.held()
        out = {"industries": [{k: i.get(k) for k in ("code", "name", "short", "kinds")} for i in industries], "all": [{"id": k, "name": kinds[k]["name"], "line": kinds[k]["line"]} for k in KINDS], "plan": None}
        if held.get("code"):
            out["plan"] = self.work_out(held)
        elif self.desk.ready() and self.desk.state().get("machines"):
            out["likely"] = "31-33"  # Its records have machines, so it makes things. A person still picks.
        return out

    def hear(self, text):
        """The industry and the numbers in a sentence. Nothing is kept."""
        industries, _, kinds = files()
        said = engine("reach", {"hear": text, "industries": industries, "asks": [{**a, "of": k} for k, part in kinds.items() for a in part.get("asks", [])]})
        return said

    def meant(self, text):
        """Whether a sentence is about how to begin with AI in a company of some kind, and which."""
        if len(text) > 4000 or not (WANTS.search(text) and WE.search(text) or re.search(r"\bwhere (?:does|would|could|can|will) ai (?:pay|help)\b", text, re.I)):
            return None
        if NAMED.search(text) and not HOW.search(text):  # It names what it wants, and that is for the Builder.
            return None
        said = self.hear(text)
        return said if said["code"] or re.search(r"\b(?:where|how) (?:do|should|could|can|would|does|will) (?:we|i|ai|a company)\b", text, re.I) else None

    def do(self, body):
        what = body.get("do")
        with self.lock:
            held = self.held()
            if what == "say":
                text = body.get("text")
                if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                    raise ValueError("Say what your company does in at most 4,000 characters.")
                said = self.hear(text)
                if said["code"] and said["code"] != held.get("code"):
                    held = self.pick(said["code"])
                elif not said["code"] and not held.get("code"):
                    return {**self.view(), "unknown": True}
                allowed = {a["key"] for a in self.gather(held)[1]}
                held["known"] = {**held.get("known", {}), **{k: v for k, v in said["numbers"].items() if k in allowed}}
                if said.get("team"):
                    held["team"] = said["team"]
            elif what == "pick":
                held = {**self.pick(body.get("code")), **{k: held[k] for k in ("team", "have") if k in held}}
            elif not held.get("code"):
                raise ValueError("Say first what your company does.")
            elif what == "kinds":
                kinds = body.get("kinds")
                if not isinstance(kinds, list) or not 1 <= len(kinds) <= 3 or len(set(map(str, kinds))) < len(kinds) or any(k not in KINDS for k in kinds):
                    raise ValueError("Pick between one and three ways of working.")
                held["kinds"] = kinds
            elif what == "number":
                key, value = body.get("key"), body.get("value")
                if key not in {a["key"] for a in self.gather(held)[1]}:
                    raise ValueError("That number isn't part of this plan.")
                if value is None:
                    held.get("known", {}).pop(key, None)
                else:
                    held.setdefault("known", {})[key] = self.number(value)
            elif what == "team":
                held["team"] = min(100_000, max(1, self.number(body.get("value"))))
            elif what == "have":
                if body.get("base") not in {b["id"] for b in files()[1]} or not isinstance(body.get("yes"), bool):
                    raise ValueError("That connection isn't in the list.")
                held.setdefault("have", {})[body["base"]] = body["yes"]
            elif what == "idea":
                if body.get("id") not in {i["id"] for i in self.gather(held)[2]} or not isinstance(body.get("in"), bool):
                    raise ValueError("That idea isn't in the list.")
                held["without"] = sorted(set(held.get("without", [])) - {body["id"]} | (set() if body["in"] else {body["id"]}))
            elif what == "forget":
                held = {}
            elif what == "trial":
                return self.trial(held, body)
            else:
                raise ValueError("Unknown action")
            if held:
                self.work_out(held)  # What can't be worked out isn't kept.
            self.keep(held)
        return self.view()

    @staticmethod
    def pick(code):
        found = next((i for i in files()[0] if i["code"] == code), None)
        if not found:
            raise ValueError("That industry isn't in the list.")
        return {"code": code, "kinds": found["kinds"]}

    @staticmethod
    def number(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1e12:
            raise ValueError("Enter a number that isn't below zero.")
        return value

    def trial(self, held, body):
        """How long one part of the company has to try an idea before the numbers can say whether it works."""
        found, asks, ideas, _, _ = self.gather(held)
        idea = next((i for i in ideas if i["id"] == body.get("id")), None)
        if not idea or not idea.get("proof"):
            raise ValueError("This idea shows in money and hours, not in a share that can be compared.")
        plan, proof = self.work_out(held), idea["proof"]
        now = {n["key"]: n["value"] for n in plan["numbers"]}
        middle = lambda v: now[v] if isinstance(v, str) else math.sqrt(v[0] * v[1])
        share, less = body.get("share"), body.get("less")
        share = self.number(share) if share is not None else middle(proof["share"])
        less = self.number(less) if less is not None else middle(proof["less"])
        # Half of the company tries it and the other half goes on as before, so each half sees half of what comes in.
        month = math.prod(middle(v) for v in proof["per"])
        return {"id": idea["id"], "what": proof["what"], "share": share, "less": less, "month": round(month), **engine("reach", {"share": share, "less": less, "week": month / 2 / (52 / 12)})}
