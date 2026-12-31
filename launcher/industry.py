"""Where AI pays in a company, and what its IT team should do first.

A company has one or more lines of work, sorted by what companies do today (`trades/fields/`). The official industries (NAICS 2022) stand
beside them, since banks, insurers and offices ask for that code. How work runs is in the files of `trades/`, which anybody can read,
correct or add to. The engine (engine/src/reach.rs) finds the set of ideas that brings most when what they share is connected once, and fits it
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
MOST, WAYS = 6, 4  # Lines of work, and kinds of work, that one company has.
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


def fields():
    """Every field with its lines of work, its ideas and its own numbers."""
    return [json.loads(p.read_text()) for p in sorted((ROOT / "fields").glob("*.json"))]


def usual(code, everywhere=None):
    """The lines of work that an industry of the official list has as a rule."""
    return [line["id"] for f in everywhere or fields() for line in f["lines"] if code in line["usual"]][:3]


def keys(idea):
    """The numbers that an idea is worked out from."""
    parts = [*idea["loses"], idea.get("by"), *(e.get("per") for e in idea.get("each", [])), *(idea.get("model") or {}).get("asked", []), *(idea.get("proof") or {}).get("per", []), (idea.get("proof") or {}).get("share")]
    return [p for p in parts if isinstance(p, str)]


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
        return " ".join(f"{line['name']}: {line['does']}" for _, line in self.lines(held)) if held.get("code") else ""

    @staticmethod
    def lines(held):
        """The chosen lines of work, each with its field. A company that was set up before there were any gets the usual ones."""
        known = {line["id"]: (f, line) for f in fields() for line in f["lines"]}
        return [known[i] for i in held.get("lines") or usual(held["code"]) if i in known]

    # What applies to this company

    def gather(self, held):
        """The numbers, the ideas and the connections for one industry, put together from its kinds of work and what every office has."""
        industries, bases, kinds = files()
        found = next((i for i in industries if i["code"] == held["code"]), None)
        if not found:
            raise ValueError("That industry isn't in the list.")
        lines, everywhere = self.lines(held), fields()
        ours = {line["id"] for _, line in lines}
        home = {i["id"]: (part, i) for part in [*kinds.values(), *everywhere] for i in part["ideas"]}
        ideas = {i["id"]: {**i, "of": k} for k in ["office", *held["kinds"]] for i in kinds[k]["ideas"]}
        for _, line in lines:
            for i in line["ideas"]:
                ideas.setdefault(i, {**home[i][1], "of": home[i][0]["id"]})
                ideas[i] = {**ideas[i], "lines": [*ideas[i].get("lines", []), line["id"]]}
        ideas = list(ideas.values())
        asks = {}
        for k in ["office", *held["kinds"]]:
            for a in kinds[k].get("asks", []):
                asks.setdefault(a["key"], a)  # The first kind of work says what a number is.
        # A field's own words for a number replace the general ones, and those of the first line that has some go before the field's.
        special = {}
        for f, line in lines:
            for a in f["asks"]:
                if line["id"] in a.get("for", []) or not a.get("for"):
                    if a["key"] not in special or a.get("for") and not special[a["key"]].get("for"):
                        special[a["key"]] = a
        asks.update({k: a for k, a in special.items() if k in asks})
        # An idea brings the numbers it needs along, from its own field first.
        general = {a["key"]: a for part in [*everywhere, *kinds.values()] for a in reversed(part.get("asks", [])) if not a.get("for")}
        used = {n for i in ideas for n in i["needs"]}
        for b in bases:
            if b["id"] in used and b.get("ask") and b["ask"]["key"] not in special:
                general[b["ask"]["key"]] = b["ask"]  # What a connection has to be told where the company's work has no such number.
        wanted, needed = [(k, home[i["id"]][0]) for i in ideas for k in keys(i)] + [(b["each"]["per"], {}) for b in bases if b["id"] in used and b.get("each")], {"staff", "hour"}
        wanted += [(k, {}) for k, a in asks.items() if a.get("of_staff")]  # How large a part is says how large the company is.
        while wanted:
            k, part = wanted.pop()
            needed.add(k)
            if k not in asks:
                asks[k] = special.get(k) or next((a for a in part.get("asks", []) if a["key"] == k and not a.get("for")), None) or general[k]
            if asks[k].get("per") and asks[k]["per"] not in needed:
                wanted.append((asks[k]["per"], part))
        asks = {k: a for k, a in asks.items() if k in needed}
        state = self.desk.state() if self.desk.ready() else {}
        documents = self.desk.documents.view()["rows"] if self.desk.documents.file.exists() else []
        there = {b["id"] for b in bases if b.get("have") and (documents if b["have"] == "documents" else state.get(b["have"]))}
        have = {b["id"]: held.get("have", {}).get(b["id"], b["id"] in there) for b in bases}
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
            more = [k for k, a in asks.items() if k not in line and (not a.get("per") or a["per"] in line)]
            if not more:
                raise ValueError(f"These numbers rest on each other: {', '.join(k for k in asks if k not in line)}.")
            line += more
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
            "industry": {**{k: found.get(k) for k in ("code", "name", "short")}, **self.uses(found["code"])}, **self.work(held), "kinds": [{"id": k, "name": self.kind(k)} for k in held["kinds"]],
            **{k: said[k] for k in ("order", "year", "low", "high", "pays", "month", "least", "most", "all", "time", "hours", "apart", "together", "months", "cost", "ask", "team")}, "guessed": "team" not in held,
            "ideas": [{**{("what" if k == "does" else k): v for k, v in i.items() if k not in ("loses", "ways", "upkeep", "model", "each", "by")}, **by.get(i["id"], {"does": "out"})} for i in ideas],
            "bases": [{**b, **next(x for x in said["bases"] if x["id"] == b["id"])} for b in bases],
            "numbers": [{**{k: a.get(k) for k in ("key", "ask", "unit")}, **n, "from": "you" if a["key"] in held.get("known", {}) else "records" if a["key"] in known else None} for a, n in ((a, next(n for n in said["numbers"] if n["key"] == a["key"])) for a in asks)],
        }

    @staticmethod
    def uses(code):
        """How many firms in the sector used AI, where the Census Bureau gave a number."""
        sector = lambda c: int(c[:2]) <= int(code[:2]) <= int(c[-2:])
        return next(({k: i.get(k) for k in ("uses", "fewer")} for i in files()[0] if (len(i["code"]) == 2 or "-" in i["code"]) and sector(i["code"])), {})

    def work(self, held):
        """The company's lines of work with what changed in them, and what else companies in the same fields do."""
        lines = self.lines(held)
        ours, near = {line["id"] for _, line in lines}, {f["id"]: f for f, _ in lines}
        return {
            "word": lines[0][1]["name"] if len(lines) == 1 else lines[0][0]["short"] if len(near) == 1 else lines[0][1]["name"], "field": lines[0][0]["id"],
            "lines": [{**{k: line.get(k) for k in ("id", "name", "does", "now", "source", "ideas", "next")}, "field": f["name"]} for f, line in lines],
            "beside": [{"name": f["name"], "lines": [{k: line[k] for k in ("id", "name", "does")} for line in f["lines"] if line["id"] not in ours]} for f in near.values()],
        }

    def kind(self, k):
        return read(k)["name"]

    def view(self):
        industries, _, kinds = files()
        held = self.held()
        out = {"industries": [{k: i.get(k) for k in ("code", "name", "short", "kinds")} for i in industries], "all": [{"id": k, "name": kinds[k]["name"], "line": kinds[k]["line"]} for k in KINDS], "plan": None,
               "fields": [{**{k: f[k] for k in ("id", "name", "line")}, "lines": [{k: line[k] for k in ("id", "name", "does")} for line in f["lines"]]} for f in sorted(fields(), key=lambda f: f["name"])]}
        if held.get("code"):
            out["plan"] = self.work_out(held)
        elif self.desk.ready() and self.desk.state().get("machines"):
            out["likely"] = "31-33"  # Its records have machines, so it makes things. A person still picks.
        return out

    def hear(self, text):
        """The industry and the numbers in a sentence. Nothing is kept."""
        industries, _, kinds = files()
        everywhere = fields()
        return engine("reach", {
            "hear": text, "industries": [{**i, "lines": usual(i["code"], everywhere)} for i in industries],
            "lines": [{**{k: line[k] for k in ("id", "words", "near", "code", "kinds")}, "field": f["id"]} for f in everywhere for line in f["lines"]],
            # What a field says about a number goes before what every kind of work says.
            "asks": [{**a, "of": part["id"]} for part in [*everywhere, *kinds.values()] for a in part.get("asks", [])],
        })

    def meant(self, text):
        """Whether a sentence is about how to begin with AI in a company of some kind, and which."""
        if len(text) > 4000 or not (WANTS.search(text) and WE.search(text) or re.search(r"\bwhere (?:does|would|could|can|will) ai (?:pay|help)\b", text, re.I)):
            return None
        if NAMED.search(text) and not HOW.search(text):  # It names what it wants, and that is for the Builder.
            return None
        said = self.hear(text)
        return said if said["code"] or re.search(r"\b(?:where|how) (?:do|should|could|can|would|does|will) (?:we|i|ai|a company)(?: \w+)? (?:start|begin|use|using|get|bring|introduce|adopt|put|apply|add|go|pay|help|fit|make|save)\b", text, re.I) else None

    def do(self, body):
        what = body.get("do")
        with self.lock:
            held = self.held()
            if what == "say":
                text = body.get("text")
                if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                    raise ValueError("Say what your company does in at most 4,000 characters.")
                said = self.hear(text)
                if said["code"] and (said["code"] != held.get("code") or said["lines"] and set(said["lines"]) - set(held.get("lines", []))):
                    held = {**self.pick(said["code"], said["lines"] or None), **{k: held[k] for k in ("team", "have", "known") if k in held}}
                elif not said["code"] and not held.get("code"):
                    return {**self.view(), "unknown": True}
                allowed = {a["key"] for a in self.gather(held)[1]}
                held["known"] = {**held.get("known", {}), **{k: v for k, v in said["numbers"].items() if k in allowed}}
                if said.get("team"):
                    held["team"] = said["team"]
            elif what == "pick":
                held = {**self.pick(body.get("code")), **{k: held[k] for k in ("team", "have") if k in held}}
            elif what == "lines":
                ids, known = body.get("lines"), {line["id"]: line for f in fields() for line in f["lines"]}
                if not isinstance(ids, list) or not 1 <= len(ids) <= MOST or len(set(map(str, ids))) < len(ids) or any(i not in known for i in ids):
                    raise ValueError(f"Pick between one and {MOST} lines of work.")
                held = {**self.pick(known[ids[0]]["code"], ids), **{k: held[k] for k in ("team", "have", "known", "without") if k in held}}
            elif not held.get("code"):
                raise ValueError("Say first what your company does.")
            elif what == "kinds":
                kinds = body.get("kinds")
                if not isinstance(kinds, list) or not 1 <= len(kinds) <= WAYS or len(set(map(str, kinds))) < len(kinds) or any(k not in KINDS for k in kinds):
                    raise ValueError("Pick between one and four ways of working.")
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
    def pick(code, lines=None):
        """A fresh start for an industry of the official list, or for lines of work that were named."""
        if not any(i["code"] == code for i in files()[0]):
            raise ValueError("That industry isn't in the list.")
        lines, known = lines or usual(code), {line["id"]: line for f in fields() for line in f["lines"]}
        return {"code": code, "lines": lines, "kinds": list(dict.fromkeys(k for i in lines for k in known[i]["kinds"]))[:WAYS]}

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
