"""How Athenclaw answers "build an agent for …": first how the problem looks from here, then the way it would be built, what has to be there, and
where it can go wrong. One proposal with its reason, and nothing is made or downloaded before a person says so.

What a trade loses and what helps comes from trades/, worked out by the engine. A job that is described in words, such as sorting emails, is
matched with the few kinds of work that agents are asked for. No model takes part, so the same words always get the same plan.
"""

import re

WANT = re.compile(r"(?i)^\W*(?:(?:please|ok|okay|hey|hi|can you|could you|would you|will you|i (?:want|need|would like)|i'd like|let'?s|you to|to|we need)\W+)*(?:(?:build|make|create|set up|design|write|give|get|develop)\s+)?(?:me\s+|us\s+)?(?:(?:an?|the|some|another|my|our|new|custom|simple|smart|good|ai|local|private)\s+)*"
                  r"(?:ai\s+)?(?:agent|assistant|bot|chatbot|copilot|automation|worker)s?\b[\s,:]*(?P<what>.*)$", re.S)
JOINT = re.compile(r"(?i)^(?:for|that|which|who|to|can|could|will|should|and|it|help(?:s)?(?: me| us)?|with|in|at|of)\b\s*")

# What a way of building is, in the words of somebody who doesn't build software: what it does, why it was picked, and where it goes wrong.
WAYS = {
    "table": ("One shared table", "It keeps the list in one place, and shows what is open.", "The steps are few, and people decide each one.", "It only knows what somebody writes down."),
    "rule": ("A fixed rule", "It compares dates, amounts and states, the same way every time.", "The rule is known, so no AI is needed, and it never guesses.", "It misses whatever the rule doesn’t name."),
    "calculation": ("A calculation", "It works out the best order or amount from your numbers.", "This is arithmetic, and a language model is bad at that.", "It is only as good as the numbers it gets."),
    "forecast": ("A forecast", "It learns from your past records which case is at risk.", "The past says enough, and it is tested on days it hasn’t seen.", "It is wrong when things change, so it shows how sure it is."),
    "search": ("A search in your own papers", "It finds the page that answers, and quotes it with its place.", "The answer is already written down, so nothing has to be made up.", "It finds nothing where nothing was written down, and then says so."),
    "model": ("A model with fixed steps", "It reads the text and fills in the fields. Rules check them.", "Everybody writes differently, and only a model can read that.", "It can misread. What it isn’t sure of goes to a person, unchanged."),
    "agent": ("An agent", "It decides by itself which records to look up next.", "Each case takes another path, so fixed steps don’t fit.", "It is the slowest way, and hardest to test. It gets the fewest tools."),
}
# The jobs that agents are asked for: what it is, the way, what comes in, what it does with it, what a person decides, and what it has to have.
JOBS = (
    ("read", r"(?:read|extract|scan|enter|type|process|pull|capture|digiti\w+)\w*\b.*\b(?:invoice|order|receipt|form|pdf|paper|document|contract|bill|email|cv|resume)", "model", "Reading papers into your records",
     "Somebody types in what is already written down.", "Each paper is read once, and its fields are laid beside the record it belongs to.", "Every field that differs from the record", ("papers",), "documents"),
    ("sort", r"(?:sort|triage|route|classif|label|organi[sz]|prioriti|filter|tag|forward)\w*\b.*\b(?:e-?mail|mail|inbox|message|request|ticket|complaint|call|lead)", "model", "Sorting what comes in",
     "What comes in waits until somebody has time to look, and urgent things wait with it.", "Each message gets a kind, a deadline and the person who takes it.", "Everything that fits no kind, or two", ("mail",), "flows"),
    ("answer", r"(?:answer|repl|respond|support|chat|faq|help ?desk|customer service|customer support)\w*", "search", "Answering questions",
     "The same questions are answered again and again, and each time a little differently.", "The page that answers is found in your own papers and quoted.", "Everything about money, health or law, and whatever your papers don’t say", ("papers",), "documents"),
    ("chase", r"(?:remind|chase|follow(?:s)? up|follow-up|collect|dun|nudge|overdue)\w*", "rule", "Chasing what is late",
     "Nobody likes to do it, so it happens too late.", "A fixed rule finds what is late, and drafts the reminder with its amount and date.", "Each reminder before it goes out", ("records",), "flows"),
    ("watch", r"(?:watch|monitor|alert|detect|notice|warn|track|keep an eye)\w*", "rule", "Watching for what goes wrong",
     "It is noticed once a customer calls.", "Each number is held against its own limit, and only a change is reported.", "What to do about it", ("records",), "flows"),
    ("write", r"(?:writ|draft|generat|summari[sz]|report|propos|quot)\w*", "model", "Writing drafts",
     "Every draft begins with an empty page and the same facts looked up again.", "Facts come from your records, and sentences from what you wrote before.", "Every text before it goes out", ("papers", "records"), "flows"),
    ("plan", r"(?:schedul|plan|assign|rout|dispatch|roster|book|allocat|optimi[sz])\w*", "calculation", "Planning who does what",
     "The plan lives in somebody’s head, and one sick day breaks it.", "Skills, times and promises are weighed together, and it plans again when something changes.", "The plan before anybody gets it", ("plan",), "planning"),
    ("predict", r"(?:predict|forecast|estimat|expect|churn|risk)\w*", "forecast", "Seeing it coming",
     "It is known once it has happened.", "Your past records say which case is at risk, and how sure that is.", "What to do about each case", ("records",), "reports"),
)
NEEDS = {"papers": ("Your papers", "documents"), "mail": ("The messages, as a file or through a connection", "connections"), "records": ("Your records in Mello", None), "plan": ("Who can do what, and when", "bases")}
SAYS = {"chase": "Customers pay late and chasing them takes time"}  # The Builder’s own words for a job that it knows well.
ASK = {"say": "For which trade is it, or what takes too long today?", "ways": ["A dental office", "A law firm", "Sort our emails", "Chase late invoices"]}


def asked(text):
    """What an agent is wanted for, or None if the sentence doesn't ask for one."""
    said = WANT.match(str(text)[:4000])
    if not said or re.match(r"(?i)\W*(?:one of )?(?:our|my|the|this|that|your)\b", str(text)):  # “Our agent sent it twice” is about one that is there.
        return None
    what = said["what"].strip().rstrip(".!?")
    while (cut := JOINT.sub("", what, count=1)) != what:
        what = cut
    return what


def model(desk, way):
    """The model that this way takes, if any: one that is here, or the one to download, with its size and where it comes from."""
    if way not in ("model", "agent"):
        return {"say": "No model is needed.", "get": None}
    here = [m for m in desk.agents.models() if not m["remote"]]
    if here:
        return {"say": f"{here[0]['label']} is already on this computer.", "get": None}
    from .local import LOCAL
    m = LOCAL[0]
    return {"say": f"{m['label']}, {m['gb']:g} GB in memory, from the Ollama library. The exact size of the download is shown before it starts.", "get": m["id"]}


def listed(names):
    return ", ".join([names[0], *(n[0].lower() + n[1:] for n in names[1:])]) + "." if names else "What you give it."


def steps(way, comes, does, person, keeps):
    name, how, _, _ = WAYS[way]
    return [{"name": "Comes in", "say": comes, "who": "records"}, {"name": name, "say": f"{does} {how}" if way in ("model", "agent") else does, "who": "ai" if way in ("model", "agent", "forecast") else "rule"},
            {"name": "The gate", "say": "The Rattle kernel lets it read this and nothing else.", "who": "gate"}, {"name": "A person", "say": f"{person}.", "who": "person"}, {"name": "Is kept", "say": keeps, "who": "records"}]


def for_trade(desk, heard):
    held = desk.industry.pick(heard["code"], heard["lines"] or None)
    plan = desk.industry.work_out(held)
    by, bases = {i["id"]: i for i in plan["ideas"]}, {b["id"]: b for b in plan["bases"]}
    best, *others = [by[i] for i in plan["order"] if by[i].get("way") in WAYS][:4]
    way, word = best["way"], plan["word"]
    proof = (best.get("proof") or {}).get("what")
    return {
        "for": word, "name": best["name"], "hurts": best["hurts"], "way": way, "why": f"{WAYS[way][0]}. {WAYS[way][2]}",
        "steps": steps(way, listed([bases[n]["name"] for n in best["needs"] if n in bases]), best["what"], "Anything that goes out, costs money or can’t be taken back", f"What was decided{f', and the number of {proof}' if proof else ''}. That shows whether it helps."),
        "needs": [{"name": bases[n]["name"], "here": bool(bases[n]["have"]), "app": bases[n]["app"]} for n in best["needs"] if n in bases], "model": model(desk, way), "fails": WAYS[way][3],
        "worth": {k: float(f"{best[k]:.2g}") for k in ("low", "high")}, "time": round(best["hours"] + sum(bases[n]["hours"] for n in best["needs"] if n in bases and not bases[n]["have"])),
        "build": best["first"], "next": [{"name": o["name"], "way": WAYS[o["way"]][0], "ask": f"Build an agent for {word}: {o['name']}"} for o in others[:3]],
    }


def for_job(desk, what):
    found = next((j for j in JOBS if re.search(rf"(?i)\b{j[1]}", what)), None)
    if not found:
        return None
    _, _, way, name, hurts, does, person, needs, app = found
    ready = {"records": bool(desk.ready()), "papers": desk.documents.file.exists() and bool(desk.documents.view()["rows"])}
    return {
        "for": None, "name": name, "hurts": hurts, "way": way, "why": f"{WAYS[way][0]}. {WAYS[way][2]}", "steps": steps(way, listed([NEEDS[n][0] for n in needs]), does, person, "What it did, and what people corrected. Corrections become tests."),
        "needs": [{"name": NEEDS[n][0], "here": ready.get(n, False), "app": NEEDS[n][1]} for n in needs], "model": model(desk, way), "fails": WAYS[way][3], "worth": None, "time": None,
        "build": {"task": {"name": name, "ask": what[:1].upper() + what[1:], "rules": f"{does} {person} goes to a person. Say where each statement comes from. If something is missing, say what."}} if way in ("model", "agent", "search") else {"say": SAYS.get(found[0], what)}, "next": [],
    }


def plan(desk, text, inside=False):
    """The plan for a sentence, a question back if it says too little, or None if it asks for something else. `inside` is for somebody who stands
    in the department that builds: there it is enough to name the trade or the job."""
    what = asked(text)
    if what is None and inside and not re.match(r"(?i)\W*(?:who|whose|what|which|when|where|why|how|is|are|do|does|did|can|show|list|open|find)\b|.*\?\s*$", str(text)):
        return for_job(desk, str(text)[:4000]) or ((heard := desk.industry.hear(str(text)[:4000]))["code"] and for_trade(desk, heard)) or None
    if what is None:
        return None
    if not what:
        return ASK
    trade, _, idea = what.partition(":")
    heard = desk.industry.hear(trade)
    job = for_job(desk, what)
    # "Sorts emails for a law firm" names the job, so the trade only says where.
    if job and not re.match(r"(?i)^\W*(?:build|make|create|design|set up|i|we)?.*\b(?:agent|assistant|bot)s?\s+for\b", str(text)):
        return job
    if heard["code"]:
        out = for_trade(desk, heard)
        if (idea := idea.strip().casefold()) and out["name"].casefold() != idea:
            return for_idea(desk, heard, idea) or out
        return out
    return job or {**ASK, "say": "I can’t tell the work from that yet. For which trade is it, or what takes too long today?"}


def for_idea(desk, heard, name):
    """The same trade, beginning with another of its ideas."""
    held = desk.industry.pick(heard["code"], heard["lines"] or None)
    full = desk.industry.work_out(held)
    if not any(i["name"].casefold() == name for i in full["ideas"]):
        return None
    kept = desk.industry.work_out

    class Only:  # The proposal is made the same way. Only what comes first differs.
        industry = type("I", (), {"pick": staticmethod(desk.industry.pick), "work_out": staticmethod(lambda held: {**(p := kept(held)), "order": sorted(p["order"], key=lambda i: next(x["name"].casefold() for x in p["ideas"] if x["id"] == i) != name)})})
        agents = desk.agents
    return for_trade(Only, heard)


# Whoever gives the job keeps talking to the one who does it. Each question about it is answered from there, on the plan that was made.
ABOUT = (
    ("test", r"\btest\w*|\bright\b|\bprove\b|\btrust\b|\beval\w*|how (?:do|will|would|can) (?:we|i|you) know|\baccura\w*|good enough|quality"),
    ("wrong", r"\bwrong\b|\brisk\w*|\bfail\w*|\bdanger\w*|\bsafe\w*|\bsecur\w*|\bmistakes?\b|\bbreak\w*|guard ?rails?"),
    ("cost", r"\bcosts?\b|\bprice\b|\bpay\b|\bcheap\w*|\bexpensive\b|\bbudget\b|worth it"),
    ("access", r"\btools?\b|\baccess\b|\ballowed\b|\bpermissions?\b|\brights\b|may it\b|can it (?:see|read|change|send)"),
    ("memory", r"\bmemory\b|\bremember\w*|\bforget\w*|\blearns?\b"),
    ("frame", r"lang ?graph|lang ?chain|crew ?ai|llama ?index|\bframework\b|multi-agent|(?:more|several|two|many) agents"),
    ("time", r"\bhow long\b|\bwhen\b.*\b(?:ready|done|finished|start)\b|\bfirst week\b|\bschedule\b"),
    ("own", r"\bwho (?:runs|owns|looks after|is responsible)\b|\bhand(?:ing)? over\b|\bmaintain\w*"),
    ("next", r"\brecommend\w*|\bsuggest\w*|\bimprove\w*|\bbetter\b|what would you|\bnext\b|\badvice\b|\bopinion\b|should (?:i|we)\b"),
)


def follow(desk, job, text):
    """What the one who builds it says to a question about it, or None if the question is about something else. `job` is the sentence that gave the job."""
    said = " ".join(str(text).split())
    if len(said) > 200 or not (made := plan(desk, str(job)[:4000])) or "steps" not in made:
        return None
    kind = next((k for k, words in ABOUT if re.search(words, said, re.I)), None)
    if not kind or re.search(r"(?i)\b(?:customers?|invoices?|orders?|suppliers?|stock|mill|machine|payroll)\b", said) and not re.search(r"(?i)\b(?:it|this|agent|that)\b", said):
        return None
    from . import aiwork
    way, name = made["way"], made["name"]
    asks_model = way in ("model", "agent")
    cases = len(aiwork.from_records(desk))
    person = next(s["say"] for s in made["steps"] if s["who"] == "person")
    sure = f"I have {cases} questions with known right answers from your records already. " if cases and way in ("agent", "search") else ""
    out = {
        "test": ("I let it run beside your people for a week, without sending anything.", f"{sure}Take twenty real cases that are already settled, with the difficult ones among them. It goes live once it does as well as your people did, and never before.",
                 [["Before it starts", "Twenty settled cases, each with its right result"], ["In the first week", "It proposes and a person compares"], ["Later", "Each correction becomes a case, so no mistake comes back"]]),
        "wrong": (made["fails"], "What can’t be taken back waits for a person, so a mistake costs a click and not a customer.",
                  [["It does the same thing twice", "Each case carries a number, and the second time does nothing"], *([["A mail or paper tells it what to do", "That is text for it, never an order"], ["It goes in circles", "It stops after ten steps and says where it stands"]] if asks_model else [["The rule doesn’t fit a case", "It says so and leaves that one to a person"]]), ["Somebody has to stop it", "One switch, and nothing else depends on it"]]),
        "cost": ("Nothing for each case." if not asks_model else "Nothing for each case, as long as the model runs on this computer.", f"{made['model']['say']} What it does cost is your time for the first week, and somebody who looks at it each month.",
                 [["To run", "Nothing for each case"], ["To look after", "About an hour a month, for one person by name"], ["What it’s worth", "Say: business case for 300 a month, 6 minutes each, $40 an hour"]]),
        "access": ("As little as the job needs.", "It may read what stands below and nothing else. The kernel holds it to that, and not a sentence in a prompt.", [["It reads", listed([n["name"] for n in made["needs"]])], ["It changes", "Nothing without a yes"], ["A person decides", person]]),
        "memory": ("It remembers what was decided, and nothing about how it got there.", "Your records are its memory. A second one of its own would be out of date by the next day, and nobody could check it.", [["Kept", "What it did, and what people corrected"], ["Looked up each time", "Everything that can change"]]),
        "frame": ("One is enough, without a framework.", f"{made['why']} A second agent costs a second answer and is one more place for a mistake. I would add one only if it does better on the same twenty cases.", [["Now", WAYS[way][0]], ["LangGraph later", "If steps have to wait for a person over days"], ["Several agents later", "If one can’t hold all the tools apart"]]),
        "time": ("It proposes from the first day, and works alone after about two weeks.", "The first week it runs beside your people. The second week a person says yes to each case. After that, only what is unusual comes to you.", [["This week", "Collect twenty settled cases"], ["Next week", "It runs beside your people"], ["After that", "Only the unusual ones need you"]]),
        "own": ("One person by name, from the team whose work it is.", "Not from the computer department. They know when a result looks odd, and that is what it takes.", [["They get", "One page: what it does, what to do when it fails, how to stop it"], ["It’s theirs", "Once they repaired a mistake without me"]]),
        "next": (f"Begin with {name[0].lower() + name[1:]} alone, and leave everything else for later.", "One job that is really done is worth more than three that are half done. Give me twenty settled cases, and I start with those.", [["First", "Twenty settled cases"], ["Then", "A week beside your people"], ["Not yet", "A second agent, a memory of its own, or a larger model"]]),
    }[kind]
    return {"id": "agent", "drawer": None, "say": out[0], "more": out[1], "rows": out[2], "how": f"This is about “{name}”.", "asks": []}
