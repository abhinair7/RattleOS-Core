"""The work of an AI engineer, done on what this company has: search in its papers, a test with known right answers, how good the answers
are, and whether a model has to be trained. Each answer is measured at that moment on the company's own records and papers. No model runs
here, and nothing leaves this computer.

The right answers of the test come from a direct count in the records, so no model can have made one up. What a person said stays on this
computer isn't in it, since a test is made to be handed on. Sentences from papers are, and whoever copies the test is told so."""

from contextlib import closing
from datetime import date, timedelta
import json
from math import comb
import re
import sqlite3
from statistics import median

from apps import ask, business, search
from .colleagues import count

AI = r"(?:ai|a\.i\.|assistant|agents?|llm|rag|models?|chat ?bot|bot|mello|mellobell|answers?)"
WORK = (  # The first that fits. Words of the trade only, so that an everyday sentence never lands here.
    ("case", r"business case|\broi\b|return on investment|pay(?:s)? for itself|pay ?back (?:time|period)|is it worth (?:building|automating)|worth automating"),
    ("judge", rf"(?:llm|model|ai)[- ]as[- ](?:an?[- ]|the[- ])?judge|judge model|let (?:an? |the )?(?:ai|model|llm) (?:judge|grade|mark|score)|(?:llm|ai|model) (?:judge|grader)"),
    ("train", r"fine[- ]?tun\w*|\bq?lora\b|(?:pre)?train (?:an?|our|my|the)(?: own)? (?:llm|language model)|instruction tuning"),
    ("cut", r"\bchunk\w*|(?:passage|chunk) (?:size|length)|embeddings?\b|vector (?:search|database|store|db|index)|\b(?:faiss|chroma(?:db)?|weaviate|pinecone|qdrant|pgvector)\b|rerank\w*|recall at \d+"),
    ("score", rf"(?:evaluat\w*|test|measure|benchmark|score|check) (?:our|the|my|your|this) {AI}\b|how (?:good|accurate|reliable|correct|right) (?:is|are) (?:our|the|my|your|this) {AI}\b|"
              rf"where (?:does|do|is|are) (?:our|the|my|your) {AI} (?:fail\w*|wrong|go wrong|weak\w*)|error analysis|can (?:i|we) (?:trust|rely on) (?:your|the|our) {AI}\b|(?:llm|ai|rag) evaluation"),
    ("set", r"(?:test|eval\w*|golden|gold|benchmark)[- ]?(?:data ?)?(?:sets?|cases|questions)\b|synthetic (?:test |training |eval\w* )?data|ground truth|known (?:right |correct )?answers"),
    ("frame", r"lang ?graph|lang ?chain|llama ?index|crew ?ai\b|autogen\b|multi-agent"),
    ("map", r"map (?:out )?(?:our|the|my|this|how)\b.*\b(?:workflow|process\w*|orders?|purchas\w*|billing|works?|handled?)|(?:workflow|process) (?:map\w*|mining)|(?:our|the|my|order|purchas\w+) (?:workflow|process) (?:end[- ]to[- ]end|from start to end)|"
            r"where (?:do|does|did) (?:an? |our |the |my )?(?:orders?|purchases?|process\w*|work) (?:wait|get stuck|hang|lose time)|how long does (?:an?|our|the) (?:order|purchase|process) (?:take|need)|write (?:me )?(?:an?|the) spec\w*\b.*\b(?:process|workflow|orders?|purchas\w*)"),
    ("guard", r"guard ?rails?|escalation (?:paths?|rules?)|human in the loop|(?:is|are) (?:any|an|the|our) (?:ai|agents?|models?) allowed to|when (?:does|should|must|do|will) (?:it|you|the ai|an? (?:ai|agent|person|human)|somebody|we) (?:ask|hand over|step in|take over|escalate)|what (?:may|can) (?:the ai|an ai|you|it) do (?:alone|by (?:itself|yourself)|without (?:asking|me|us))"),
    ("papers", r"\brag\b|retrieval[- ]augmented|retrieval (?:pipeline|system)|(?:semantic|hybrid) search"),
)
SIZE, OTHERS, MOST_WORDS = 220, (110, 440), 150_000


def wanted(text):
    return next((kind for kind, words in WORK if re.search(rf"(?i)(?<!\w)(?:{words})", str(text))), None)


# Papers

def pages(desk):
    """The newest version of each paper: [(document, page, text)] and their names."""
    if not desk.documents.file.is_file():
        return [], {}
    with closing(desk.documents.open()) as db:
        names = dict(db.execute("SELECT id, name FROM documents WHERE id NOT IN (SELECT old FROM versions) ORDER BY id"))
        rows = [tuple(r) for r in db.execute("SELECT document, page, text FROM pages ORDER BY document, page") if r[0] in names]
    return rows, names


def sentences(rows, most=40):
    """Sentences spread over all papers, each with the place that it comes from. One that stands in two places could be found in either, so it's left out."""
    found = {}
    for document, page, text in rows:
        for m in re.finditer(r"[^.!?\n]{40,300}[.!?](?=\s|$)", text):
            said = m[0].strip()
            if len(dict.fromkeys(search._terms(said))) >= 6:
                found.setdefault(said, []).append((document, page))
    alone = [(said, *at[0]) for said, at in found.items() if len(at) == 1]
    return [alone[i * len(alone) // most] for i in range(most)] if len(alone) > most else alone


def tried(rows, names, asked, size=SIZE):
    """For each sentence, the place at which the passage that holds it is found, by half of the sentence's words. 0 if it isn't among the first three."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("CREATE TABLE pages(document INTEGER, page INTEGER, text TEXT);" + search.SCHEMA)
        db.executemany("INSERT INTO pages VALUES(?,?,?)", rows)
        for document in dict.fromkeys(r[0] for r in rows):
            search.index(db, document, size)
        places = []
        for said, document, page in asked:
            half = " ".join(list(dict.fromkeys(search._terms(said)))[::2])
            hits = search.search(db, half, list(names), limit=3)
            start = said[:40]
            places.append(next((n for n, h in enumerate(hits, 1) if h["document"] == document and h["page"] == page and (start in h["text"] or said[-40:] in h["text"])), 0))
        return places, db.execute("SELECT count(*) FROM passages").fetchone()[0]


def chance(a, b):
    """How likely a gap like this is between two that are equally good, from the questions on which they differ (exact sign test)."""
    up, down = sum(x and not y for x, y in zip(a, b)), sum(y and not x for x, y in zip(a, b))
    n = up + down
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(up, down) + 1)) / 2 ** n) if n else 1.0


def measured(desk, others=()):
    rows, names = pages(desk)
    held, words = [], 0
    for r in rows:  # A large library is tested on its first part, and that is said.
        words += len(r[2].split())
        if words > MOST_WORDS and held:
            break
        held.append(r)
    asked = sentences(held)
    if len(asked) < 5:
        return {"papers": len(names), "asked": len(asked)}
    here, passages = tried(held, names, asked)
    return {"papers": len(names), "asked": len(asked), "first": sum(p == 1 for p in here), "three": sum(p > 0 for p in here), "passages": passages, "whole": len(held) == len(rows), "places": here,
            "others": [(size, there) for size in others for there, _ in [tried(held, names, asked, size)]]}


# Records

def spread(rows, n):
    return [rows[i * len(rows) // n] for i in range(n)] if len(rows) > n else rows


def from_records(desk):
    """Questions as people ask them, each with the answer that a direct count gives: [(question, answer, where it stands)]."""
    if not desk.ready():
        return []
    read = lambda name: business.run_veiled(desk.file, name, {})  # noqa: E731
    orders, customers, products, bills, bought, makers = (read(n) for n in ("orders", "customers", "products", "invoices", "purchases", "suppliers"))
    out, today = [], date.today().isoformat()
    number = lambda question, rows, n, where: out.append((question, n, where)) if rows else None  # noqa: E731
    number("How many customers do we have?", customers, len(customers), "Customers")
    number("How many products do we have?", products, len(products), "Stock")
    number("How many suppliers do we have?", makers, len(makers), "Supply chain")
    number("How many open orders do we have?", orders, sum(o["status"] == "open" for o in orders), "Orders")
    number("How many orders are cancelled?", orders, sum(o["status"] == "cancelled" for o in orders), "Orders")
    number("How many orders are late?", [o for o in orders if o["due"]], sum(o["status"] == "open" and bool(o["due"]) and o["due"] < today for o in orders), "Orders")
    number("How many invoices are unpaid?", bills, sum(b["status"] not in ("paid", "cancelled") for b in bills), "Invoices")
    number("How many purchase orders are open?", bought, sum(p["status"] == "open" for p in bought), "Supply chain")
    out += [(f"Who placed order {o['id']}?", o["customer"], "Orders") for o in spread(orders, 5)]
    out += [(f"Who has to pay invoice {b['id']}?", b["customer"], "Invoices") for b in spread(bills, 4)]
    out += [(f"How many {p['name']} are in stock?", p["stock"], "Stock") for p in spread([p for p in products if p["counted"]], 4)]
    return out


def from_papers(desk, most=12):
    rows, names = pages(desk)
    return [(f"Which document says “{said}”?", names[document], f"{names[document]}, page {page}") for said, document, page in sentences(rows, most)]


def holds(text, right):
    """Whether the answer says it. A number counts only as a whole number, so 12 isn't found in 1,200."""
    if isinstance(right, int):
        first = re.match(r"\D*?([\d,]+)", text)
        return bool(first and first[1].replace(",", "") == str(right)) or not right and bool(re.match(r"(?i)no(?:ne|body)?\b", text))
    return right.casefold() in text.casefold()


def scored(desk):
    """Mello's own answers to the questions about the records, held against the direct count."""
    cases, wrong = from_records(desk), []
    if cases:
        with closing(business.connect(desk.file)) as db:
            held = ask.gather(db)
        for question, right, _ in cases:
            said = ask.read(held, question)["answers"]
            text = said[0]["text"] if said else "No answer"
            shown = text + " " + " ".join(str(v) for row in (said[0].get("list") or [])[:3] for v in (row.values() if isinstance(row, dict) else row if isinstance(row, list) else [row])) if said else text
            if not holds(text if isinstance(right, int) else shown, right):
                wrong.append((question, f"{text[:80]} Right is {right:,}." if isinstance(right, int) else f"{text[:80]} Right is {right}."))
    return len(cases), wrong


# What is said

def papers(desk):
    m = measured(desk)
    if not m["papers"]:
        return {"say": "Your papers are all it takes. The search is built.", "more": "Put them into Documents: PDF, Word, mails or text. From then on, each answer quotes the page that it comes from.", "go": ["documents", "Open Documents"]}
    whose = {1: "Your paper answers", 2: "Both of your papers answer"}.get(m["papers"], f"Your {m['papers']:,} papers answer")
    say = f"It’s built. {whose} questions now, each with its page."
    if "first" not in m:
        return {"say": say, "more": "There is too little text yet to measure how well it finds things. Ask it something.", "go": ["documents", "Open Documents"]}
    return {"say": say, "more": f"I tested it on {m['asked']} sentences from them. The right place came first for {m['first']}, and among the first three for {m['three']}.", "go": ["tune", "Test it with your own questions"],
            "rows": [["Cut into", count(m["passages"], "passage")], ["Found first", f"{m['first']} of {m['asked']}"], ["Among the first three", f"{m['three']} of {m['asked']}"]], "how": HOW + ("" if m["whole"] else " Your library is large, so this was its first part.")}


HOW = "Half of a sentence’s words had to lead back to its place. People ask in other words than the paper uses, so their own questions are the harder test."


def cut(desk):
    m = measured(desk, OTHERS)
    if "first" not in m:
        return {"say": "At headings and paragraphs, up to 220 words each. That is how it’s done here.", "more": "There are too few papers yet to try other sizes on them." if m["papers"] else "Once your papers are here, I try other sizes on them and tell you which finds more.", "go": ["documents", "Open Documents"]}
    best = max(m["others"], key=lambda o: sum(p == 1 for p in o[1]))
    first = [p == 1 for p in m["places"]]
    better = sum(p == 1 for p in best[1]) > m["first"] and chance(first, [p == 1 for p in best[1]]) < .05
    rows = sorted([(SIZE, m["places"]), *m["others"]])
    return {"say": f"Up to {best[0]} words each would find more in your papers." if better else "Leave it: at headings and paragraphs, up to 220 words each.",
            "more": f"I cut your papers in three sizes and looked for {m['asked']} of their sentences. " + ("The gap is larger than chance." if better else "No other size was better by more than chance.") +
                    " Whether an embedding model adds anything shows once your people’s own questions are tested, with words, with meaning and with both.",
            "rows": [[f"Up to {size} words{', as it is now' if size == SIZE else ''}", f"{sum(p == 1 for p in there)} of {m['asked']} found first"] for size, there in rows], "how": HOW, "go": ["tune", "Test it with your own questions"]}


def set_(desk):
    records, texts = from_records(desk), from_papers(desk)
    all_ = [*({"question": q, "answer": a, "source": s, "kind": "records"} for q, a, s in records), *({"question": q, "answer": a, "source": s, "kind": "papers"} for q, a, s in texts)]
    if not all_:
        return {"say": "Bring in your records or papers first. The questions and right answers come from them.", "go": ["bring", "Bring in a file"]}
    parts = [f"{len(rows)} from your {name}" for name, rows in (("records", records), ("papers", texts)) if rows]
    return {"say": f"Here are {len(all_)} questions with known right answers, {' and '.join(parts)}.", "more": "Give them to any AI that should work for you, before you trust it and after each change.",
            "rows": [[c["question"] if len(c["question"]) < 90 else c["question"][:86] + "…”?", f"{c['answer']:,}" if isinstance(c["answer"], int) else c["answer"]] for c in [*all_[:len(records)][:6], *all_[len(records):][:2]]],
            "copy": "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in all_), "press": ["Copy all of them", "Copied. They hold data of your company, so mind where they go."],
            "how": "Each answer is a direct count or the place itself, so no model made one up. Records that stay on this computer aren’t in it. One question stands on each line, as JSON."}


def score(desk):
    n, wrong = scored(desk)
    m = measured(desk)
    if not n and "first" not in m:
        return {"say": "There is nothing to test me on yet.", "more": "Once your records or papers are here, I ask myself questions with known answers.", "go": ["bring", "Bring in a file"]}
    said = [f"{n - len(wrong)} of {count(n, 'question')} about your records right"] if n else []
    if "first" in m:
        said.append(f"the right page among the first three for {m['three']} of {m['asked']} sentences from your papers")
    return {"say": f"I got {' and found '.join(said)}." if n else f"I found {said[0]}.", "more": "I just tested myself, without a model. " + ("Here is what went wrong." if wrong else "The right answers are direct counts, so I can’t have marked my own work kindly." if n else HOW),
            "rows": [list(w) for w in wrong[:6]], "how": "These questions are plain ones. For a language model, Best setup tests your own questions and says whether the search, the model or the papers were at fault.", "go": ["tune", "Open Best setup"]}


def train(desk):
    new = 0
    if desk.ready():
        month = f"{date.today():%Y-%m}"
        new = sum(o["day"].startswith(month) for o in business.run(desk.file, "orders", {}))
    return {"say": "No. Let the model look things up instead.", "more": (f"{new:,} of your orders are from this month alone. " if new > 1 else "Your records change every day. ") + "A model that was trained on them would go on answering with what was true that day.",
            "rows": [["Facts from your records and papers", "Look them up"], ["A tone or a fixed form", "Examples in the prompt"], ["A number, a date or a yes or no", "Learn from your own table"], ["Still the wrong form, with some hundred corrected answers", "Then fine-tune"]],
            "how": "Mello doesn’t fine-tune language models. It does train small models that predict a column of your table, and judges them on rows they never saw.", "go": ["bases", "Open Databases"]}


def judge(desk):
    n = len(from_records(desk)) + len(from_papers(desk))
    return {"say": "Not where the right answer is known.", "more": (f"For {n} questions I know it from your records and papers, and comparing is stricter than a second model’s opinion. " if n else "Comparing is stricter than a second model’s opinion. ") + "For free text, such as a reply to a customer, a judge is of use once its marks agree with a person’s.",
            "rows": [["A fact or a number", "Compare with the known answer"], ["Names its source or not", "A fixed rule"], ["Tone, tact, completeness", "A judge, checked against people first"]], "how": "In Prompts, each mark can be corrected by a person, and that holds from then on.", "go": ["prompts", "Open Prompts"]}


def frame(desk):
    return {"say": "You don’t need one here. Start with fixed steps and one model.", "more": "LangGraph, LlamaIndex and CrewAI pay off once several steps depend on each other and have to go on after a break. Each hand-over between agents is one more place for a mistake.",
            "rows": [["Answers from your papers", "Is built here"], ["Steps that repeat", "A flow with fixed steps"], ["Each case takes another path", "One agent with few tools"], ["Written in a framework already", "Keep it, and test it with the known answers"]],
            "how": "If an agent of yours uses tools over MCP, the gate can stand in front of them, whatever it was written in. Say “make a test set” for the questions with known answers.", "go": ["builder", "Open the Builder"]}


def days(n):
    return "the same day" if not n else count(round(n), "day")


def steps(desk, bought):
    """What an order goes through, from the days that stand in the records: [(step, how many took it, median days, how many wait there now, longest wait)]."""
    since, today = (date.today() - timedelta(365)).isoformat(), date.today()
    gap = lambda a, b: (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days  # noqa: E731
    with closing(business.connect(desk.file)) as db:
        read = lambda sql: [tuple(r) for r in db.execute(sql, {"since": since})]  # noqa: E731
        if bought:
            rows = read("SELECT p.day, (SELECT max(r.day) FROM receipts r JOIN purchase_lines l ON l.id=r.line WHERE l.purchase=p.id), NULL, NULL, p.status FROM purchases p WHERE p.day>=:since AND p.status<>'cancelled'")
            legs = [("Ordered until it arrives", 0, 1, lambda r: r[4] == "open")]
        else:
            rows = read("""SELECT o.day, o.shipped, (SELECT min(i.day) FROM invoices i WHERE i.sale=o.id), (SELECT max(i.paid) FROM invoices i WHERE i.sale=o.id), o.status FROM orders o WHERE o.day>=:since AND o.status<>'cancelled'""")
            billed = any(r[2] for r in rows)
            legs = [("Ordered until it leaves", 0, 1, lambda r: r[4] == "open"), *([("Left until it is invoiced", 1, 2, lambda r: r[1] and not r[2]), ("Invoiced until it is paid", 2, 3, lambda r: r[2] and not r[3])] if billed else [])]
    out = []
    for name, a, b, waits in legs:
        took = [max(0, gap(r[a], r[b])) for r in rows if r[a] and r[b]]
        still = [gap(r[a], today.isoformat()) for r in rows if waits(r) and r[a]]
        if took or still:
            out.append((name, len(took), median(took) if took else None, len(still), max(still, default=0)))
    return out, len(rows)


BUILD = {  # What is done about the step that takes longest: what to do, how, and what a person keeps.
    "Ordered until it leaves": ("Say each morning which orders can go out and what is missing for the others", "A fixed rule, no AI", "Which order goes first", "Orders that are complete in the morning leave without anybody’s yes"),
    "Left until it is invoiced": ("Draft the invoice the moment an order leaves", "A fixed rule, no AI", "The yes to each invoice", "The invoice travels with the goods, and nothing waits"),
    "Invoiced until it is paid": ("Draft the reminder on the day after an invoice is due", "A fixed rule, no AI", "Each reminder before it goes out", "Customers pay when they order, by card or direct debit"),
    "Ordered until it arrives": ("Ask the supplier before the promised day, not after it", "A fixed rule, no AI", "Whether to order elsewhere", "What is bought every month comes by itself, on a standing order"),
}


def map_(desk, text=""):
    bought = bool(re.search(r"(?i)\bpurchas|\bsuppl|\bbuy", text))
    legs, n = steps(desk, bought) if desk.ready() else ([], 0)
    timed = [leg for leg in legs if leg[2] is not None]
    if not timed:
        return {"say": "I can’t time it yet: the records don’t say when the steps happened.", "more": "A file of your orders with the days on which they were placed and left is enough. I read both from it.", "go": ["bring", "Bring in a file"]}
    slow, whole = max(timed, key=lambda s: s[2]), "purchase" if bought else "order"
    does, how, person, away = BUILD[slow[0]]
    waits = lambda s: f", {s[3]:,} waiting now, the longest for {count(s[4], 'day')}" if s[3] else ""  # noqa: E731
    rows = [[name, f"{days(mid) if mid is not None else 'nobody wrote it down'}{waits((name, took, mid, still, longest))}"] for name, took, mid, still, longest in legs]
    spec = "\n".join([f"# How {'a purchase' if bought else 'an order'} goes through, and what to change", "", f"Worked out from {n:,} {whole}s of the last twelve months, {date.today():%B} {date.today().day}, {date.today().year}.", "", "## As it is",
                      *[f"{i}. {name}: {f'half of {took:,} took {days(mid)} or less' if mid is not None else 'no days are written down'}{waits((name, took, mid, still, longest))}." for i, (name, took, mid, still, longest) in enumerate(legs, 1)], "",
                      "## Ask first whether it could go away", f"{away}. If that works for you, build nothing.", "", "## Otherwise, build this", f"{does}. {how}.", "", "## A person decides", f"{person}.", "", "## Done when", f"The middle time of “{slow[0].lower()}” falls below {days(slow[2])}, measured the same way.", "",
                      "## Not now", "An agent that decides by itself. The steps are known, so a rule is quicker, cheaper and never guesses.", ""])
    return {"say": f"{slow[0]} takes longest: {days(slow[2])} for the middle one." if len(timed) > 1 else f"{slow[0]} takes {days(slow[2])} for the middle one.",
            "more": f"I would change one thing first: {does[0].lower() + does[1:]}. {how}.", "rows": [*rows, ["Could it go away?", away]], "copy": spec, "press": ["Copy the one-page spec", "Copied. It holds numbers of your company, and no names."], "go": ["builder", "Build it"],
            "how": f"Counted from {n:,} {whole}s of the last twelve months. Half took less than the middle one, and half took more."}


def guard(desk, text=""):
    changes = {name for name, o in business.OPERATIONS.items() if o[1]}
    alone = desk.allowed() & changes
    return {"say": "Before anything is changed, sent or paid." if not alone else f"Before anything is changed, except {count(len(alone), 'thing')} that you allowed.",
            "more": f"An AI may look up {len(desk.allowed() - changes)} kinds of records here by itself. {'Each' if not alone else 'Any other'} of the {len(changes)} kinds of changes waits for a person’s yes, and shows exactly what it would do.",
            "rows": [["It isn’t sure", "It says so and stops"], ["The records or papers don’t say", "It says that, and doesn’t guess"], ["A document tells it to do something", "That is text, never an order"], *([[business.OPERATIONS[n][2], "You allowed this"] for n in sorted(alone)[:4]])],
            "how": "The Rattle kernel holds the model to this. No sentence in a prompt can change it, and every call is written down.", "go": ["permissions", "Open Permissions"]}


def number(text, form):
    m = re.search(form, text, re.I)
    return float(next(g for g in m.groups() if g).replace(",", "")) if m else None


def case(desk, text=""):
    """Whether something is worth building: the time it saves at half of what is hoped for, held against its price. Without those numbers, what one day less is
    worth in the records. Nothing is assumed that nobody said."""
    n, minutes = number(text, r"([\d,]+) (?:times |cases |of them |\w+ )?(?:a|per|each|every) month"), number(text, r"([\d.,]+) ?min(?:ute)?s?\b")
    wage, price = number(text, r"\$ ?([\d,.]*\d) ?(?:an|per|/) ?h(?:ou)?r?|([\d,.]*\d) dollars an hour"), number(text, r"(?:costs?|build\w*|price|for) (?:it |this |about |around |is |of )*\$ ?([\d,]+)(?! ?(?:an|per|/) ?h)|\$ ?([\d,]+) to build")
    if n and minutes and wage:
        hours = n * minutes / 60
        worth, half = hours * wage, hours * wage / 2
        rows = [["Time it takes today", f"{hours:,.0f} hours a month"], ["What that costs", f"${worth:,.0f} a month"], ["If half of it goes away", f"${half:,.0f} a month"]]
        if price:
            back = price / half
            say = f"Do it. It’s paid back after {count(round(back + .49), 'month')}, even if it saves only half." if back <= 12 else f"Leave it. If it saves half, it takes {round(back)} months to be paid back."
            rows.append(["Paid back after", count(round(back + .49), "month")])
        else:
            say = f"It may cost up to ${half * 12:,.0f} to build and look after in the first year."
        text_ = "\n".join(["# Business case", "", *[f"- {a}: {b}" for a, b in rows], "", f"Measured before the start: {n:,.0f} cases a month, {minutes:g} minutes each, ${wage:,.2f} an hour.", "", "Measure the same three numbers the same way after 30 and 90 days, and let Finance do the sum.",
                             "", "Saved time is only money if somebody does something else with it. Write down here what that will be, and who decides it:", ""])
        return {"say": say, "more": "I count half of the time as saved, because the first estimate is nearly always too high.", "rows": rows, "copy": text_, "press": ["Copy the business case", "Copied."],
                "how": "Cases times minutes times cost an hour. Running costs and mistakes aren’t in it: add them if they matter here."}
    legs = [leg for leg in (steps(desk, False)[0] if desk.ready() else []) if leg[2]]
    paid = next((leg for leg in legs if leg[0] == "Invoiced until it is paid"), None)
    need = "Tell me how many a month, how many minutes each, what an hour costs and what it costs to build, such as: business case for 300 a month, 6 minutes each, $40 an hour, $5,000 to build."
    if not paid:
        return {"say": "I need four numbers for that.", "more": need, "asks": ["Business case for 300 a month, 6 minutes each, $40 an hour, $5,000 to build"]}
    since = (date.today() - timedelta(365)).isoformat()
    with closing(business.connect(desk.file)) as db:
        sums, first = db.execute("SELECT coalesce(sum(total),0), min(day) FROM invoices WHERE day>=?", (since,)).fetchone()
    a_day = sums / max(1, (date.today() - date.fromisoformat(first[:10])).days)
    from .office import money
    show = money(desk)
    return {"say": f"Each day that customers pay sooner frees {show(round(a_day, -2))}, once.", "more": f"Half of your invoices are paid after {days(paid[2])} or less. {need}",
            "rows": [["Today, the middle one", days(paid[2])], ["Two days sooner", show(round(2 * a_day, -2))], ["Five days sooner", show(round(5 * a_day, -2))]], "how": "What you invoiced since the first invoice of the last twelve months, divided by the days. It is money that comes sooner, not more money.",
            "asks": ["Map our order workflow end to end"]}


SAY = {"map": map_, "case": case, "guard": guard, "papers": papers, "cut": cut, "set": set_, "score": score, "train": train, "judge": judge, "frame": frame}


def answer(desk, text):
    """What an AI engineer would say and do here, or None if the sentence is about something else."""
    kind = None if re.match(r"(?i)\W*(?:when|why) (?:should|would|do|does|is|are)\b|\W*what(?:['’]s| is) the difference\b", str(text)) else wanted(text)  # Asked in general, it is no order.
    return {"id": "aiwork", "drawer": None, "rows": [], "how": "", **(SAY[kind](desk, str(text)) if kind in ("map", "guard", "case") else SAY[kind](desk))} if kind else None
