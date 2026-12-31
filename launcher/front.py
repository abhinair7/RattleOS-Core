"""The one field that everything can be said to. Each sentence takes the simplest way that settles it: a change, a window, an answer
from the records or the documents, then a job for an agent that may read what the job needs and nothing else, or something to build.

No model picks the way. An agent is started for one job, can't change anything, and is gone when it has answered.
"""

from datetime import datetime
import json
import re
import time

from apps import business, server
from apps.ask import QUESTION

from . import ground, memory
from .bases import ask as engine
from .earlier import before, corrected, referred, spelled, talk, things  # noqa: F401

READS = [name for name, op in business.OPERATIONS.items() if not op[1]]
ORDERS = re.compile(r"(?:please |can you |could you )?(?:(?:do not|don['’]?t|never|no|cancel|stop|wait|halt|undo|forget)\b|(?:ship|mark|new|add|set|restart|resume|record|move|turn|put|book|pay|close|open|start|switch|change|delete|remove|take|show)\b)", re.I)
# Where each kind of record is looked at, what it is called, the column that tells most about it, and what is added up.
SHOWN = {
    "machines": ("production", "Machines", "status", "minutes_lost"), "stops": ("production", "Machine stops", "reason", "minutes"), "work_orders": ("production", "Work orders", "status", "quantity"),
    "runs": ("production", "What ran", "step", "good"), "faults": ("quality", "Faults", "kind", "pieces"), "measures": ("quality", "Measurements", "name", None), "steps": ("production", "Steps", "machine", "each"),
    "orders": ("orders", "Orders", "status", "total"), "invoices": ("invoices", "Invoices", "status", "total"), "customers": ("customers", "Customers", "name", "owes"), "products": ("stock", "Products", "name", "stock"),
    "suppliers": ("supply", "Suppliers", "name", "open_purchases"), "materials": ("supply", "Materials", "name", "stock"), "purchases": ("supply", "Purchase orders", "supplier", "total"),
    "decisions": ("reports", "Decisions", "title", None), "shifts": ("planning", "Working hours", "name", None), "closed": ("planning", "Days off", "name", None),
}
UNITS = {"minutes": "min", "minutes_lost": "min lost", "each": "min each"}
BUY = re.compile(r"\b(?:buy|reorder|purchas\w*|order (?:next|now|this|soon)|run(?:ning)? out|short of)\b", re.I)
AGAIN = re.compile(r"(?i)\b(?:every (?:day|morning|evening|night|week|month|quarter|year|hour|shift|time|monday|tuesday|wednesday|thursday|friday)|each (?:day|week|month|time|morning|shift)|daily|weekly|monthly|nightly|whenever|always|constantly|regularly|keeps?|automat\w*|build|workflow|agent|(?:chat)?bot|app|program|script|dashboard|tool)\b")
ONCE = re.compile(r"(?i)(?:please |can you |could you |just |now )*(?:who|what|whats|when|where|why|how|which|is|are|was|were|do|does|did|can|could|may|should|would|will|give|tell|explain|write|draft|translate|summari[sz]e|sum|show|find|list|compare|calculate|say|help|i think|i feel)\b")  # A question, or something to do once.
LONG = 5  # Fewer words than this, and an order that wasn't understood is better repeated.
WORDS = {"ok": 0, "warn": 1, "bad": 2}


FOLLOWS = re.compile(r"\s*(?:and\b|but\b|also\b|why(?: is that| not)?\b.{0,24}$|(?:no|nope|really|wrong|that['’]?s (?:wrong|not right)|are you sure|i don['’]?t think)\b|what about\b|how about\b|which (?:one|of)\b|(?:what|who|when|how|is|are|does|do|can)\b.{0,40}\b(?:it|that|this|they|them|those|these)\b)", re.I)


def whole(text, said):
    """A sentence that goes on from the one before, with it. Any other stands alone."""
    earlier = before(said)
    return f"{earlier[0]}\n{text}" if earlier and FOLLOWS.match(text) else text


def needs(desk, text, meant, said=None):
    """What a sentence needs when the records and the documents don't settle it. What was understood already stays as it is.
    `said` is what was asked and answered just before."""
    if meant.get("say") in ("Try again.", "Could you repeat one command?") and len(text.split()) >= 4:
        meant = {"kind": "ask", "text": text}
    unclear = meant["kind"] == "stop" and meant.get("say") == "No change." or meant["kind"] == "more" and meant.get("field") == "text"
    if meant["kind"] not in ("ask", "solve") and not (unclear and len(text.split()) >= LONG and not ORDERS.match(text.strip())):
        return meant
    if desk.industry.meant(text):
        return {"kind": "industry", "say": "Working out where AI pays.", "text": text}
    full = whole(text, said)
    way = engine("front", {"text": full, "reads": [{"name": n, "about": business.OPERATIONS[n][3]} for n in READS], "named": (known := things(desk, full))[1]})
    if way["way"] == "build" and full == text:
        once = text.endswith("?") or ONCE.match(text) or known[0]
        if not once or AGAIN.search(text) and (not text.endswith("?") or re.search(r"(?i)\b(?:build|automat\w*|set up|create|make)\b", text)):  # It comes back, or they ask for something to be built. Anything else wants an answer.
            return {"kind": "solve", "say": "Opening the Builder.", "text": text}
        way = engine("front", {"text": f"check {text}", "reads": [{"name": n, "about": business.OPERATIONS[n][3]} for n in READS], "named": known[1]})
    return {"kind": "agent", "say": "This takes reading. An agent can do it.", "text": text, **plan(desk, full, way.get("reads") or [], known[0])}


def bare(text):
    return re.sub(r"[^a-z ]", "", str(text).lower()).strip()


def asks(text, meant):
    """Whether a whole question was taken for a window to open, or for an order that nobody understood."""
    return meant["kind"] in ("open", "more") and not meant.get("sure") and len(text.split()) >= 6 and text.endswith("?") and not re.search(r"(?i)\b(?:ais?|assistants?|agents?|mello|bots?|models?)\b", text)


def due(desk):
    """What to buy next, as the supply chain window works it out from use, waiting times and prices."""
    seen = desk.supply.view()
    names = {m["id"]: m["name"] for m in desk.state()["materials"]}
    makers = {s["id"]: s["name"] for s in desk.state()["suppliers"]}
    now = sorted((m for m in seen["materials"] if m["plan"] and m["plan"].get("by")), key=lambda m: m["plan"]["by"])
    rows = [{"material": names[m["id"]], "amount": m["plan"]["amount"], "order by": m["plan"]["by"], "total": round(m["plan"]["cost"]), "from": makers.get(m["plan"].get("supplier"))} for m in now if m["id"] in names]
    if not rows:
        return []
    return [{"name": "due", "label": "What to order next", "window": "supply", "of": len(rows), "since": None, "unit": "money", "most": [[f"{r['material']}, by {r['order by']}", None, r["total"]] for r in rows[:4]], "kinds": len(rows), "rows": server.readable(rows[:6])}]


def facts(desk, reads, about, veil=False):
    """What the records themselves say, before any model is asked: how much there is of it, what it is mostly, and the newest rows.
    For a model on another computer, records that stay here don't exist, in the sums either."""
    out, read = [], business.run_veiled if veil else business.run
    for name in reads:
        window, label, tells, adds = SHOWN.get(name, (None,) * 4)
        if not window:
            continue
        rows = read(desk.file, name, {})
        if about:
            near = [r for r in rows if (said := json.dumps(r, ensure_ascii=False)) and any(thing in said for thing in about)]
            if not near:
                continue
            rows = near
        if name == "stops":
            now = datetime.now()
            for r in rows:
                r["minutes"] = round(((datetime.fromisoformat(r["ended"]) if r["ended"] else now) - datetime.fromisoformat(r["began"])).total_seconds() / 60)
        if not rows:
            continue
        if tells in ("name", "title"):  # One record is one line here, so the ones that need someone come first.
            rows.sort(key=lambda r: (not r.get("low"), -(r.get(adds) or 0) if adds else 0))
            most = [(r[tells], (None, r.get(adds) if adds else None)) for r in rows]
        else:
            most = None
        sums = {}
        for r in rows:
            seen = sums.setdefault(str(r.get(tells) or "none"), [0, 0])
            seen[0] += 1
            seen[1] += (r.get(adds) or 0) if adds else 0
        most = most or sorted(sums.items(), key=lambda s: (-s[1][1], -s[1][0], s[0]))
        when = [str(r[k])[:10] for r in rows for k in ("day", "began", "due", "first") if r.get(k)][:len(rows)]
        out.append({"name": name, "label": label, "window": window, "of": len(rows), "since": min(when) if when else None, "unit": "money" if adds in server.MONEY else UNITS.get(adds, (adds or "").replace("_", " ")),
                    "most": [[what, *counted] for what, counted in most[:4]], "kinds": len(most), "rows": server.readable(rows[:4])})
    return out


def told(found, about, currency):
    """The same facts for a model, in as few words as they need."""
    lines = []
    for f in found:
        amount = lambda v: f"{v / 100:,.2f} {currency}" if f["unit"] == "money" else f"{v:g} {f['unit']}"
        lines.append(f"{f['label']}{' about ' + ' and '.join(about) if about else ''}: {f['of']}{' since ' + f['since'] if f['since'] else ''}. " + "; ".join(what + ": " + ", ".join(filter(None, [times and ("once" if times == 1 else f"{times} times"), amount(total) if f["unit"] and total else ""])) for what, times, total in f["most"]) + ".")
        lines += ["  " + ", ".join(f"{k} {json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v}" for k, v in r.items() if v not in (None, "", []) and k not in ("id", "email", "phone"))[:300] for r in f["rows"][:3]]
    return "\n".join(lines)


def plan(desk, text, reads, about=(), veil=False):
    """The agent for this one job: what it may read, how it should work, and which model does it. Nothing runs yet."""
    from . import agents

    allowed = desk.allowed()
    case = agents.suggest(text)["cases"][0]
    readable = {d["id"]: d["name"] for d in desk.documents.view()["rows"]} if desk.documents.file.exists() else {}
    readable = {i: n for i, n in readable.items() if i in desk.documents.readable(agents.APP, False)}
    here = desk.agents.awake([m for m in desk.agents.models() if not m["remote"]])
    return {
        "reads": [{"name": n, "label": SHOWN[n][1] if n in SHOWN else business.OPERATIONS[n][2]} for n in reads if n in allowed], "about": list(about), "facts": [*(due(desk) if BUY.search(text) and not about and not veil and "materials" in allowed else []), *facts(desk, [n for n in reads if n in allowed], about, veil)],
        "kept": [business.OPERATIONS[n][2] for n in reads if n not in allowed],
        "documents": [{"id": i, "name": n} for i, n in readable.items()], "case": case["name"], "models": [{"id": m["id"], "label": m["label"]} for m in here],
        "stopped": desk.halted(), "near": [] if veil else near(desk, text, about, allowed),
    }


def near(desk, text, about, may):
    """What the records say that comes closest, in whole sentences, for whoever has no model."""
    return ground.fitting(ground.lines(desk.file), text, set(may), about)[:3]


def spawn(desk, body):
    """Start the agent for a sentence. What a person took away from it stays away."""
    from . import agents, office, standing

    text = body.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError("Say what you need in at most 4,000 characters.")
    full, earlier = whole(text, body.get("before")), before(body.get("before"))
    said = engine("front", {"text": f"check {full}", "reads": [{"name": n, "about": business.OPERATIONS[n][3]} for n in READS], "named": (known := things(desk, full))[1]})
    # Which model it is comes first, since that decides what it may be told. One that nobody knows counts as one somewhere else.
    all_ = desk.agents.models()
    here = desk.agents.awake([m for m in all_ if not m["remote"]])
    picked = body.get("model") or (here[0]["id"] if here else None)
    if not picked:
        raise ValueError("No model answers on this computer. Start one, or pick one in Connections.")
    remote = next((m["remote"] for m in all_ if m["id"] == picked), True)
    veil = desk.veiled(remote)
    ready = plan(desk, full, said.get("reads") or [], known[0], veil)
    earlier = earlier and (f"Asked just before: {earlier[0]}\n" + ("" if veil else f"The answer was: {earlier[1]}\n") + f"\nNow: {text}")  # The answer may rest on records that stay here.
    without = body.get("without") or []
    away = set(without) if isinstance(without, list) else set()
    if not isinstance(without, list):
        raise ValueError("Say what it may not read as a list.")
    case = agents.suggest(text)["cases"][0]
    settings = {**{k: case[k] for k in agents.USUAL if k in case}, "context": 8192, "max_tokens": 700, "steps": 6, "seconds": 300, "size": 900, "count": 4}
    # In a department a model gets the records of its drawers and no others. The gate holds it to this list.
    reach, papers, brief, private = office.reads(desk, body["room"], full) if body.get("room") else (set(READS), True, "", "")
    if private and remote:
        raise ValueError("What HR knows about people stays on this computer. Pick a model that runs here.")
    without = [*without, *(set(READS) | {f["name"] for f in ready["facts"]}) - reach]
    found = [f for f in ready["facts"] if f["name"] not in without]
    # A model on this computer reads slowly. What the facts already hold isn't offered to it a second time.
    held = set() if remote else {f["name"] for f in found}
    records = [r["name"] for r in ready["reads"] if r["name"] not in without and r["name"] not in held]
    if not veil and not remote:  # What the company's records come to, worked out here, and its papers. The model has only to pick and to say.
        ops = (set(READS) if body.get("whole") is True and not private else reach) & desk.allowed() - away
        sheets = set(desk.documents.readable("assistant", False)) - away if papers or body.get("whole") is True else set()
        said = memory.told(desk, full, False, 6, True)[0] if "facts" not in away else ""
        rules, facts, near_, ours, writes = ground.job(desk, text, full, known[0], ops, sheets, private, said)
        if standing.held(desk)["short"]:
            rules += "\nThis person wants short answers: two short sentences at most, with what matters first."
        story = [x for x in talk(body.get("story")) if full == text or x != before(body.get("before"))]
        story = ground.recalled(story, full)
        facts = "\n\n".join(filter(None, [facts, story]))
        return desk.agents.start({**settings, "steps": 0, "max_tokens": 700, "temperature": 0, "ask": ground.clocks(text if full == text else earlier), "rules": rules, "model": picked, "facts": facts or " ", "others": [] if body.get("model") else [m["id"] for m in here[1:]],
                                  "records": [], "documents": [], "ground": {"near": near_, "ours": ours, "talk": bool(story), "writes": writes, "else": ground.general(desk, text) if ours and not known[0] and not private and not ground.HOUSE.search(text) else None}})
    return desk.agents.start({
        **settings, "ask": text if full == text else earlier, "rules": f"{brief or case['rules']}\n{works(desk, records)}", "model": picked, "veil": veil,
        "facts": "\n\n".join(filter(None, [private, told(found, ready["about"], desk.ready()["currency"]), "" if "facts" in without else memory.told(desk, full, veil or remote, 6)[0]])), "others": [] if body.get("model") else [m["id"] for m in here[1:]],
        "records": records,
        "documents": [d["id"] for d in ready["documents"] if papers and d["id"] not in without],
    })


def works(desk, more=True):
    """What an agent has to know about this company before it reads anything."""
    company, state = desk.ready(), desk.state()
    does = desk.industry.does()
    kinds = sorted({m["kind"] for m in state["machines"]})
    return " ".join(filter(None, [
        f"What the company does: {does}" if does else "",
        f"Its machines: {', '.join(kinds)[:300]}." if kinds else "",
        f"Amounts are in {company['currency']}.",
        f"What the records say about the task stands below it. {'Look something up only if it is missing there. ' if more else ''}Use only figures that stand there, and say which records they are from. If they don't say it, say so. Begin with the answer. At most 150 words, without headings.",
    ]))


# What was tested when Rattle OS started

def view(desk, health):
    """One line for each part, with what its test found just now. The worst finding of a part is the one that is told."""
    if not desk.ready():
        return {"first": None, "parts": []}
    seen = health.view()
    by = {c["name"]: c for c in seen["checks"]}

    def part(name, app, *checks, go=None):
        all_ = [by[c] for c in checks if c in by]
        worst = max(all_, key=lambda c: WORDS[c["state"]]) if all_ else {"state": "ok", "detail": ""}
        fine = worst["state"] == "ok"
        return {"name": name, "state": worst["state"], "said": worst["detail"], "app": app if fine else worst["app"] or app, "go": go if fine else worst["go"]}

    documents = desk.documents.view()["rows"] if desk.documents.file.exists() else []
    waiting = sum(f["count"] for f in seen["findings"])
    parts = [
        part("Records", "data", "Company records", "Your data"),
        part("Backups", "data", "Backups", "Copies in another place", go="backups"),
        {"name": "Documents", "state": "ok", "said": f"{len(documents)} to search" if documents else "None yet", "app": "documents", "go": None},
        part("Models", "connections", "Local models", go={"at": "here"}),
        part("Connections", "connections", "Connections"),
        part("Rules", "proof", "Kernel answers", "Proof checker"),
        {"name": "For you", "state": "warn" if waiting else "ok", "said": seen["findings"][0]["name"] + (f", and {waiting - seen['findings'][0]['count']} more" if waiting > seen["findings"][0]["count"] else "") if waiting else "Nothing waits", "app": "overview", "go": None},
    ]
    # No approval tokens, task descriptions or client data on the unattended home screen.
    pending = desk.tower.waiting(reconcile=False)
    unsure = sum(item["deed"] == "unsure" for item in pending)
    from . import office, unusual

    return {"first": unusual.first(office.reader(desk)), "parts": parts, "checked": seen["checked"],
            "attention": {"uncertain": unsure, "decisions": len(pending) - unsure, "stopped": desk.halted()}}
