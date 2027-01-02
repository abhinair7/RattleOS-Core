"""The office: which department looks after what, who works there, and what that colleague may read.

A department is a cabinet, and a drawer holds one kind of thing of the ontology, a table that people made, documents, or pages. It starts
with a layout that fits the company. A person can rename, add and empty departments. In a department a model gets the records of its drawers
and no others, and the gate holds it to that. Where a table that was made later belongs is proposed here, and a person says yes.
"""

from datetime import date
import json
import re
import secrets
import time

from apps import business
from . import access, ads, aiwork, architect, atonce, colleagues, complaint, contacts, craft, crew, design, earlier, experts, factcheck, finds, formula, ground, handout, instinct, jobs, known, lab, limits, ontology, paper, reckon, release, sales, signins, stack, standing, steps, talk, trouble, usage
from .ontology import THINGS, called
from .pointing import KINDS, Records, can

# What isn't a record but a page, in the drawer where somebody would look for it.
PAGES = {
    "making": ("Plans and checks", (("production", "What runs now, and what comes next"), ("planning", "Who and what is free, and when it is done"), ("quality", "What drifts before it goes wrong"),
                                    ("maintenance", "What stops, how often and why"), ("machine", "G-code, checked before it cuts"), ("pcb", "A circuit board from what it has to do"), ("boards", "Programs for small computers"))),
    "supply": ("Supply chain", (("supply", "Who delivers late, and what that stops"),)),
    "company": ("The whole company", (("overview", "What needs somebody today"),)),
    "figures": ("Figures and tables", (("reports", "Figures by the week, and what was decided"), ("bases", "Your own tables and apps"), ("bring", "Take in a file from another program"))),
    "rules": ("Rules for AI", (("work", "What AI is doing now, and what waits for your yes"), ("permissions", "What an AI may do, and what it never may"), ("shield", "What was tried, and what stopped it"), ("proof", "The Rattle kernel that decides"), ("stick", "Your records on a stick that you take home"))),
    "agents": ("Agents and workflows", (("builder", "Say what takes too long, and it is built"), ("agents", "An agent for one job, with only what it needs"), ("flows", "Steps that run by themselves"),
                                        ("industry", "Where AI is worth it in your trade"), ("tools", "Programs of others that you use"))),
    "models": ("AI models", (("connections", "Which model runs where, and add your own"), ("setup", "Which one fits this computer"), ("prompts", "Two instructions, compared on your cases"), ("tune", "The setup that answers best from your documents"),
                             ("traces", "What each answer cost, and how long it took"), ("compute", "Graphics cards and servers"), ("scale", "How many people it can serve"))),
    "records": ("Records and backups", (("data", "Every change, and copies that were tested"), ("health", "What was tested, and what it found"), ("memory", "What you asked it to remember"), ("accounts", "Claude, email and others"))),
}
STAFF = ("person", "leave", "payroll", "holiday")  # What lies in the file of HR, and is never given to another department.
USUAL = (
    ("sales", "Sales", ("order", "customer")),
    ("stock", "Stock", ("product", "material")),
    ("production", "Production", ("machine", "job", "pages:making")),
    ("purchasing", "Purchasing", ("purchase", "supplier", "pages:supply")),
    ("finance", "Finance", ("invoice", "pages:company")),
    ("people", "HR", STAFF),
    ("data", "Data", ("pages:figures",)),
    ("software", "Software", ("pages:agents", "pages:models")),
    ("security", "Security", ("pages:rules", "documents", "pages:records")),
)
GOODS = {"makes", "moves", "sells", "grows"}  # The kinds of work that have things on shelves.
WAITS = {  # What of a kind needs somebody, and how that is said on its drawer.
    "invoice": (lambda r: r["status"] in ("late", "overdue"), "{} overdue"), "machine": (lambda r: bool(r["stopped"]), "{} stopped"), "material": (lambda r: r["low"], "{} running low"),
    "product": (lambda r: r["low"], "{} running low"), "job": (lambda r: r["status"] == "late", "{} late"), "purchase": (lambda r: r["late"], "{} late"),
}


def reader(desk):
    return Records(lambda name: {k: [r["id"] for r in rows] for k, rows in business.kept(desk.file).items()} if name == "kept" else business.run(desk.file, name, {"open_only": True} if name == "purchases" else {}))


def tables(desk):
    """The tables that people made themselves, as drawers."""
    return {f"table:{b['id']}:{t['name']}": {"name": t["name"], "rows": t.get("rows"), "base": b["id"]} for b in desk.bases.view()["bases"] for t in b.get("tables", [])}


def usual(desk, read):
    kinds = set(desk.industry.held().get("kinds") or ())
    has = lambda *lists: any(read(KINDS[k][0]) for k in lists)  # noqa: E731
    keep = {"production": "makes" in kinds or has("machine", "job"), "stock": bool(kinds & GOODS) or not kinds or has("product", "material"), "purchasing": bool(kinds & GOODS) or has("purchase", "supplier")}
    return [{"id": i, "name": name, "drawers": list(drawers)} for i, name, drawers in USUAL if keep.get(i, True)]


def rooms(desk, read=None):
    try:
        held = json.loads((desk.home / "office.json").read_text())["rooms"]
    except (OSError, ValueError, KeyError, TypeError):
        return usual(desk, read or reader(desk))
    there = {*THINGS, *(f"pages:{p}" for p in PAGES)}
    return [{**r, "drawers": [d for d in r["drawers"] if d in there or d.startswith("table:")]} for r in held]


def keep(desk, all_):
    new = desk.home / "office.new"
    new.write_text(json.dumps({"rooms": all_}, ensure_ascii=False))
    new.chmod(0o600)
    new.replace(desk.home / "office.json")


def money(desk):
    currency = desk.ready()["currency"]

    def said(cents):
        words = f"{cents / 100:,.2f}".replace(".00", "")
        return f"${words}" if currency == "USD" else f"{words} {currency}"
    return said


def staff(desk):
    """The file of HR. The made-up company comes with made-up people."""
    if not desk.staff.file.exists():
        desk.staff.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if desk.ready()["sample"]:
            desk.staff.sample()
    return desk.staff


def reads(desk, room, text=""):
    """The only records that a model may read in a department, whether documents are among them, and what it is told about its job. Only the
    colleague with the drawers of HR is told anything about people."""
    if room.startswith("team:"):  # What concerns several of them. Rattle asks each, and HR's file isn't passed on to the others.
        parts = [reads(desk, r, text) for r in dict.fromkeys(room[5:].split(",")[:4]) if not {*STAFF} & {*next((x["drawers"] for x in rooms(desk) if x["id"] == r), ())}]
        if not parts:
            raise ValueError("That department isn't there any more.")
        return set().union(*(p[0] for p in parts)), any(p[1] for p in parts), "\n".join([parts[0][2], *(p[2].split("\nFrom your trade:\n")[-1] for p in parts[1:])])[:7000], ""
    if room.startswith(experts.GUEST) and (who := room[len(experts.GUEST):]) in experts.fields():
        ours = who in trade(desk)  # A guest reads nothing. The one of the company's own trade reads what the work runs on.
        return {op for d in KINDS if ours for op in THINGS[d].reads}, ours, experts.brief(who, text, ours), ""
    found = next((r for r in rooms(desk) if r["id"] == room), None)
    if not found:
        raise ValueError("That department isn't there any more.")
    private = staff(desk).told(text, money(desk)) if set(STAFF) & set(found["drawers"]) else ""
    drawers = {*found["drawers"], *(KINDS if "pages:figures" in found["drawers"] else ())}  # Whoever does the figures reads all records of the business, and none about people.
    return {op for d in drawers if d in THINGS for op in THINGS[d].reads}, "documents" in found["drawers"], colleagues.brief(found, text), private


def trade(desk):
    """The specialists of the company's own lines of work."""
    held = desk.industry.held()
    return experts.of_lines([(f["id"], line["id"]) for f, line in desk.industry.lines(held)]) if held.get("code") else []


def where(desk, text, at=None, read=None):
    """Which department a question is for, and in which drawer the answer lies. It stays where it is if that fits as well. What concerns more
    than one department belongs to none of them."""
    read = read or reader(desk)
    all_, score = rooms(desk, read), ontology.about(text, read)
    with staff(desk).open() as db:
        names = {w for p in desk.staff.people(db) for w in (p["name"].casefold(), p["name"].split()[0].casefold())}
    if any(n in str(text).casefold() and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", str(text).casefold()) for n in names):
        score["person"] = score.get("person", 0) + 3
        if score.pop("invoice", 0):  # What a colleague is paid isn't an invoice.
            score["payroll"] = score.get("payroll", 0) + 3
    if score.get("payroll") and re.search(r"(?i)\b(?:salar\w+|wages?|pay ?roll)\b", str(text)):
        score.pop("invoice", 0)  # Nor is what everybody is paid.
    for name, t in tables(desk).items():
        if t["name"].casefold() in str(text).casefold() and re.search(rf"(?<!\w){re.escape(t['name'].casefold())}(?!\w)", str(text).casefold()):
            score[name] = 6
    sums = {r["id"]: sum(score.get(d, 0) for d in r["drawers"]) for r in all_}
    best = max(sums, key=lambda i: (sums[i], i == at), default=None)
    if not best or sums[best] < 3:  # No record is named clearly. A field's own words then say whom it is for.
        if who := experts.named(str(text)) or (at or "").startswith(experts.GUEST) and at[len(experts.GUEST):]:
            return {"room": experts.GUEST + who, "drawer": None}
    if not best or not sums[best]:
        return None
    if len(also := [i for i in sums if sums[i] >= max(3, sums[best] / 2)]) > 1:
        return {"room": None, "drawer": None, "also": also}
    drawers = next(r["drawers"] for r in all_ if r["id"] == best)
    return {"room": best, "drawer": max(drawers, key=lambda d: score.get(d, 0))}


def guess(desk, text, found=None):
    """A model on this computer decides whom a question is for where the words alone don't. It reads the question and what each colleague does,
    and nothing from the records. It can only answer with one of them. Without a model, or if it takes too long, the front desk keeps it."""
    here = desk.agents.awake([m for m in desk.agents.models() if m["place"] == "here"])
    if not here or desk.halted() or not str(text).strip():
        return found
    all_ = rooms(desk)
    names = {d: t["name"] for d, t in tables(desk).items()}
    lists = "\n".join(f"{r['id']}: {r['name']}. {colleagues.of(r).good}. Holds {', '.join(PAGES[d[6:]][0] if d.startswith('pages:') else THINGS[d].many if d in THINGS else names.get(d, 'a table') for d in r['drawers'])}." for r in all_ if r["drawers"])
    request = {"think": False, "format": {"type": "object", "properties": {"who": {"type": "string", "enum": [*(r["id"] for r in all_ if r["drawers"]), "nobody"]}}, "required": ["who"]},
               "messages": [{"role": "system", "content": f"You sit at the front desk of a company and send people to the right colleague. Who can answer the question? What somebody wants built or automated is for whoever builds agents. Contracts, documents, backups and what an AI may do belong together. Pick nobody only if no one fits.\n\n{lists}"},
                            {"role": "user", "content": str(text)[:1000]}], "options": {"temperature": 0, "seed": 7, "num_ctx": 2048, "num_predict": 24}}
    try:
        who = json.loads(desk.meter.ask("home", here[0], request, 20, "Front desk", 1)).get("who")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return found
    room = next((r for r in all_ if r["id"] == who), None)
    if not room:
        return found
    score = ontology.about(text, reader(desk))
    return {"room": who, "drawer": max(room["drawers"], key=lambda d: score.get(d, 0)), "by": here[0]["label"]}


def called_field(k):
    return next((name for i, name, _ in USUAL if i == k), None) or experts.all_()[k]["name"]


def card(kind, r):
    return {"kind": kind, "id": r["id"], "name": called(kind, r)}


def around(desk, kind, id_, read=None):
    read = read or reader(desk)
    groups = {}
    for how, other, r in ontology.around(kind, id_, read):
        groups.setdefault(how, []).append(card(other, r))
    r = ontology.one(kind, id_, read)
    return {**card(kind, r), "links": [{"how": how, "to": to} for how, to in groups.items()], "ways": [w[0] for w in can(kind, r, read)]}


def drawer(d, read, mine, hr):
    if d in KINDS:
        rows = read(KINDS[d][0])
        test, words = WAITS.get(d, (None, ""))
        needs = [r["id"] for r in rows if test and test(r)]
        return {"id": d, "name": THINGS[d].many, "count": len(rows), "waits": words.format(len(needs)) if needs else None, "needs": needs}
    if d.startswith("pages:"):
        name, pages = PAGES[d[6:]]
        return {"id": d, "name": name, "pages": [{"id": i, "line": line} for i, line in pages]}
    if d == "documents":
        return {"id": d, "name": THINGS[d].many}
    if d in STAFF:
        return {"id": d, "name": THINGS[d].many, "count": hr.get(d), "waits": f"{hr['asked']} to decide" if d == "leave" and hr["asked"] else None, "staff": True}
    return {"id": d, "name": mine[d]["name"], "count": mine[d]["rows"], "base": mine[d]["base"]}


def fits(name, all_):
    """The department whose drawers sound most like a new table. The back office takes what fits nowhere."""
    words = name.casefold()
    score = {r["id"]: sum(bool(re.search(rf"(?<!\w)(?:{THINGS[d].words})", words)) for d in r["drawers"] if d in THINGS) for r in all_}
    best = max(score, key=score.get)
    return best if score[best] else all_[-1]["id"]


def compared(read, money):
    """Two suppliers for the same material, side by side in price and in days, or None. The one with the most between them comes first."""
    pairs = [(m["name"], *sorted(m["offers"], key=lambda o: o["price"])[::len(m["offers"]) - 1]) for m in read("materials") if len(m["offers"]) > 1]
    pairs = [p for p in pairs if p[1]["price"] < p[2]["price"]]
    if not pairs:
        return None
    name, low, high = max(pairs, key=lambda p: p[2]["price"] / max(p[1]["price"], 1))
    more = low["days"] - high["days"]
    return f"{name} costs {money(low['price'])} from {low['supplier']} and {money(high['price'])} from {high['supplier']}" + (f", but the cheaper one takes {colleagues.count(more, 'day')} longer." if more > 0 else ", and the cheaper one isn’t slower.")


def greeting(desk, room, drawers, read, hr):
    """What the colleague says to somebody who walks in. It is made from the records, and no model is asked."""
    who = {d["id"]: d for d in drawers}
    if "invoice" in who and (late := [r for r in read("invoices") if r["status"] in ("late", "overdue")]):
        first = min(late, key=lambda r: r["due"])
        return f"{money(desk)(sum(r['total'] for r in late))} is overdue. The oldest is invoice {first['id']} of {first['customer']}, due {ontology.near(first['due'])}."
    if "machine" in who and (down := [r for r in read("machines") if r["stopped"]]):
        return " ".join(f"{r['name']} stands still: {r['stopped'].rstrip('.')}." for r in down[:2])
    if "order" in who and (ship := next((n for n in business.run(desk.file, "summary", {}).get("needs", []) if n["kind"] == "ship"), None)):
        return f"{colleagues.count(len(ship['orders']), 'order')} can go out today, worth {money(desk)(ship['money'])}: {', '.join(map(str, ship['orders'][:5]))}."
    if "product" in who and (last := known.lasting(read)) and last[0][0] < 60:
        (days, name, _), *others = last
        after = next((x for x in others if 0 < x[0] < 60), None)
        return f"{name} {'is spoken for: open orders need more than there is' if days <= 0 else 'lasts about ' + colleagues.count(days, 'day')}." + (f" After that comes {after[1]}, with {colleagues.count(after[0], 'day')}." if after else "")
    if set(STAFF) & set(who):
        words = [f"{colleagues.count(hr['asked'], 'request')} for leave {'waits' if hr['asked'] == 1 else 'wait'} for you."] if hr["asked"] else []
        return " ".join([*words, f"Payday is {ontology.near(str(hr['pay']))}.", *([f"{' and '.join(hr['off'])} {'is' if len(hr['off']) == 1 else 'are'} away today."] if hr["off"] else []), *([f"We are closed {ontology.near(str(hr['next'][0]))}, for {hr['next'][1]}."] if hr["next"] else [])])
    if "purchase" in who and (said := compared(read, money(desk))):
        late = sum(r["late"] for r in read("purchases"))
        return (f"{colleagues.count(late, 'delivery', 'deliveries')} {'is' if late == 1 else 'are'} late. " if late else "") + said
    if "pages:agents" in who:
        return "Tell me what takes too long. If a rule or a report does it, I say so, and nothing has to be built."
    if "pages:figures" in who:
        days = sorted((date.fromisoformat(r["paid"][:10]) - date.fromisoformat(r["day"][:10])).days for r in read("invoices") if r["paid"])
        return f"Half of your invoices are paid within {colleagues.count(days[len(days) // 2], 'day')}. That is from {colleagues.count(len(days), 'case')}" + (", so take it as a first hint." if len(days) < 30 else ", so you can count on it.") if days else "There is no number here yet that I would stand behind. Ask me how many cases one needs."
    if "pages:rules" in who:
        waiting = len(desk.tower.waiting(reconcile=False))
        said, panel = f"{colleagues.count(waiting, 'thing')} {'waits' if waiting == 1 else 'wait'} for your yes." if waiting else "No AI is asking for anything.", getattr(desk, "panel", None)
        keys, links = len(panel.keys.view()) if panel else 0, desk.links.view()["connections"] if hasattr(desk, "links") else []
        others = [colleagues.count(keys, "browser panel")] * bool(keys) + [f"{colleagues.count(len(links), 'connection')} ({', '.join(c['name'] for c in links[:3])})"] * bool(links)
        return f"{said} {'Besides you, a way in here has ' + ' and '.join(others) + '.' if others else 'Besides you, no program was given a key to these records.'}"
    return colleagues.hello(room, drawers)


def view(desk):
    read = reader(desk)
    all_, mine, hr, out = rooms(desk, read), tables(desk), staff(desk).counts(), []
    placed = {d for r in all_ for d in r["drawers"]}
    new = [t for t in mine if t not in placed]
    for r in all_:
        c, drawers = colleagues.of(r), [drawer(d, read, mine, hr) for d in r["drawers"] if d in mine or not d.startswith("table:")]
        out.append({"id": r["id"], "name": r["name"], "who": c.name, "good": c.good, "way": c.way, "never": c.never, "thing": c.thing, "habit": c.habit, "brief": r.get("brief", ""), "drawers": drawers, "hello": greeting(desk, r, drawers, read, hr),
                    "reads": sorted({op for d in r["drawers"] if d in THINGS for op in THINGS[d].reads})})
    ours = trade(desk)
    return {"one": colleagues.NAME, "rooms": out, "guests": [experts.guest(k, k in ours) for k in sorted(experts.fields(), key=lambda k: (k not in ours, k))], "new": [{"id": t, "name": mine[t]["name"], "room": fits(mine[t]["name"], all_)} for t in new]}


def name_of(said):
    name = " ".join(str(said or "").split())
    if not name or len(name) > 40 or not name.isprintable():
        raise ValueError("Give it a name of at most 40 characters.")
    return name


def judged(desk, whole):
    """A table that somebody of the staff knows by its columns, judged by them."""
    inside = lambda room: room if any(r["id"] == room for r in rooms(desk)) else None  # noqa: E731
    if a := ads.answer(whole):
        return {**a, "room": experts.GUEST + "ads"}
    if a := steps.answer(whole):  # Before a failed log, since a table of steps has failures in it too.
        return {**a, "room": inside("data")}
    if a := signins.answer(whole):
        return {**a, "room": inside("security")}
    if a := lab.answer(whole) or usage.answer(whole):
        return {**a, "room": experts.GUEST + ("construction" if a["id"] == "lab" else "adoption")}
    return None


def do(desk, body):
    what = body.get("do")
    if what == "due":
        if body.get("hidden") is True and (desk.slack.load() or {}).get("person") and not desk.bounds.sealed():
            return {"told": []}  # Nobody looks at the page, so it's told in Slack.
        desk.seen = time.time() if body.get("hidden") is not True else desk.seen
        return {"told": standing.due(desk)}
    if what == "around":
        return around(desk, body.get("kind"), body.get("id"))
    if what == "look":
        read = reader(desk)
        return {"things": [around(desk, kind, r["id"], read) for kind, r in ontology.look(body.get("text"), read)]}
    if what == "where":
        text = str(body.get("text") or "")[:4000]
        said = where(desk, text, body.get("room"))
        return said if said and said["room"] else guess(desk, text, said) or {"room": None, "drawer": None}
    if what == "crew":  # Something large. The people talk it through before anybody builds.
        return crew.talk(body.get("text") or "", body.get("given"), body.get("rest") is True)
    if what == "beside":
        text, read = str(body.get("text") or "")[:4000], reader(desk)
        if body.get("drop"):
            finds.drop(desk, body["drop"])
        if (body.get("room") or "") in {r["id"] for r in rooms(desk) if set(STAFF) & set(r["drawers"])} or (body.get("room") or "").startswith(experts.GUEST):
            return {"finds": []}  # What HR says stays with HR, and a guest knows nothing of the company.
        score = ontology.about(text, read)
        top = max(score.values(), default=0)
        return {"finds": finds.beside(desk, read, money(desk), text, str(body.get("said") or "")[:4000], {k for k, v in score.items() if v and v >= max(3, top / 2)})}
    if what == "expect":
        read = reader(desk)
        if body.get("change"):
            finds.decide(desk, body["change"], body.get("yes") is True, read)
        record = finds.replay(read)
        ways, next_ = finds.held(desk), finds.expected(read, record=record)
        return {"offer": finds.offer(desk, read, record), "on": ways["on"], "next": next_ if next_ and f"first:{next_['room']}" in ways["on"] else None}
    if what == "plan":
        home = next((r["id"] for r in rooms(desk) if "pages:agents" in r["drawers"]), None)
        said = architect.plan(desk, body.get("text") or "", bool(home) and body.get("room") == home)
        return {"plan": said, "room": home if said else None}
    if what == "files":
        if body.get("drawer") not in STAFF:
            raise ValueError("That drawer isn't there any more.")
        return {"files": staff(desk).files(body["drawer"], money(desk))}
    if what == "staff":
        return staff(desk).do(body.get("staff") if isinstance(body.get("staff"), dict) else {})
    if what == "project":  # The code for whoever builds with it, with the papers and questions of this company.
        return stack.write(desk, desk.scale.exports, str(body.get("text") or "")[:30_000])
    if what == "ask":  # Whoever looks after people answers from their own file, and the others what they are asked most.
        whole, at = earlier.spelled(str(body.get("text") or "")[:30_000]), body.get("room")
        if a := atonce.answer(desk, whole, body.get("before")):
            return a
        if hasattr(desk, "hold") and (a := access.answer(desk, whole)):  # Who may use which system, and who says yes.
            return a
        if talk.owing(whole):  # "Email everyone who hasn't paid" asks for letters, and not for a list of who owes.
            return {"say": None}
        followed = body.get("job") and architect.follow(desk, body["job"], whole)  # What is asked about the job at hand is about that.
        if not followed and hasattr(desk, "hold") and (a := complaint.answer(desk, whole, body.get("before")) or standing.answer(desk, whole, body.get("before")) or paper.answer(desk, whole) or handout.answer(desk, whole) or contacts.answer(desk, whole)):
            return a  # Where nothing can be changed, as in the public demo, none of this is offered.
        if a := judged(desk, whole):
            return a
        if a := trouble.answer(whole) or factcheck.answer(desk, whole) or formula.answer(whole) or limits.answer(desk, whole, body.get("before")):
            return {**a, "room": next((r["id"] for r in rooms(desk) if "pages:agents" in r["drawers"]), None) if a["id"] == "trouble" else None}
        if jobs.wanted(whole):  # What a company looks for in a person is what it can't do yet.
            return {**jobs.answer(desk, whole), "room": None}
        text = ground.at(desk, earlier.referred(desk, whole[:4000], {"ask": "Just before", "answer": str(body.get("before") or "")[:300]}))
        from . import people  # It needs the office itself.
        if a := people.invited(desk, text) or (those := people.People(desk)).rights.hear(text) or those.work.did(text) or desk.goes_out(text):
            return {**a, "room": None}
        if (job := body.get("job")) and (a := architect.follow(desk, job, text)):  # Whoever got the job answers what is asked about it.
            return {**a, "room": next((r["id"] for r in rooms(desk) if "pages:agents" in r["drawers"]), None)}
        if to := experts.entered(text):
            return {"say": experts.welcome(*to), "room": experts.GUEST + to[0], "rows": [], "how": "", "enter": True}
        if craft.wanted(text) and (a := craft.answer(text)):
            return a
        if a := sales.answer(desk, text, reader(desk), money(desk)):
            return {**a, "room": next((r["id"] for r in rooms(desk) if a["drawer"] in r["drawers"]), None)}
        if a := release.answer(desk, text):
            return {**a, "room": next((r["id"] for r in rooms(desk) if "pages:rules" in r["drawers"]), None)}
        if a := design.answer(text):  # The move of a database, or a system for many people: worked out, and decided.
            return {**a, "room": next((r["id"] for r in rooms(desk) if "pages:agents" in r["drawers"]), None)}
        if a := stack.answer(desk, text):
            return {**a, "room": next((r["id"] for r in rooms(desk) if "pages:agents" in r["drawers"]), None)}
        if a := aiwork.answer(desk, text):  # Whoever builds the agents does it, on what the company has.
            return {**a, "room": next((r["id"] for r in rooms(desk) if "pages:agents" in r["drawers"]), None)}
        if crew.wanted(text) and not (at and any(r["id"] == at and "pages:agents" in r["drawers"] for r in rooms(desk)) and architect.JOINT.search(text)):
            return {"say": None, "crew": crew.talk(text), "room": experts.GUEST + "manager"}
        if a := reckon.answer(text):
            return {**a, "room": experts.GUEST + a["room"] if a["room"] in experts.fields() else a["room"] if any(r["id"] == a["room"] for r in rooms(desk)) else None}
        if instinct.wanted(text) and not str(at or "").startswith(experts.GUEST) and (a := instinct.answer(reader(desk), text)):
            return {**a, "room": a["room"] if any(r["id"] == a["room"] for r in rooms(desk)) else None}
        home = next((r["id"] for r in rooms(desk) if set(STAFF) & set(r["drawers"])), None)
        there = home and (at == home or (where(desk, text, at) or {}).get("room") == home)
        if there and not ground.WHEN.search(text) and (a := staff(desk).answer(text, money(desk))):  # Another moment than today, that nobody named, isn't today.
            return {**a, "room": home}
        if a := known.answer(desk, text, reader(desk), money(desk)):
            return {**a, "room": next((r["id"] for r in rooms(desk) if a["drawer"] in r["drawers"]), None)}
        return {"say": None}
    with desk.lock:
        all_ = rooms(desk)
        room = next((r for r in all_ if r["id"] == body.get("room")), None)
        if what == "add":
            if len(all_) >= 12:
                raise ValueError("Twelve departments are the most.")
            all_.append({"id": secrets.token_hex(4), "name": name_of(body.get("name")), "drawers": []})
        elif not room:
            raise ValueError("That department isn't there any more.")
        elif what == "rename":
            room["name"] = name_of(body.get("name"))
        elif what == "who":
            room["who"] = name_of(body.get("name"))
        elif what == "brief":
            if len(text := str(body.get("text") or "").strip()) > 2000:
                raise ValueError("Say it in at most 2,000 characters.")
            room["brief"] = text
        elif what == "remove":
            if room["drawers"]:
                raise ValueError("Move its drawers to other departments first.")
            all_.remove(room)
        elif what == "move":
            d = body.get("drawer")
            if d not in {x for r in all_ for x in r["drawers"]} | set(tables(desk)):
                raise ValueError("That drawer isn't there any more.")
            for r in all_:
                r["drawers"] = [x for x in r["drawers"] if x != d]
            room["drawers"].append(d)
        else:
            raise ValueError("Unknown action")
        keep(desk, all_)
    return view(desk)
