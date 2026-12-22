"""From a problem in plain words to what to build for it: a page, an app, a workflow, an agent, a connection or an API.

It reads the words for five facts, shows them so that a person can put them right, and adds up what each fact speaks for.
No model runs here, so the same facts always give the same answer, at once and without sending anything anywhere.
"""

import re

LIMIT = 4000
# Key, question, and the choices with the words that point to them. The first match wins, and the first choice is the guess.
FACTS = (
    ("who", "Who is it for?", (
        ("team", "Our team", r"\b(we|our|team|staff|operators?|shift|floor|department|everyone|planners?|warehouse|technicians?|inspectors?)\b"),
        ("public", "Customers or suppliers", r"\b(customers?|clients?|suppliers?|vendors?|visitors?|public|buyers?|partners?|website)\b.*\b(call\w*|ask\w*|see|check|track|order|request\w*|find|want|need|email\w*|know)\b|\b(website|web ?page|public|portal)\b"),
        ("systems", "Other software", r"\b(sync\w*|integrat\w*|api|endpoint|webhook|software|between (the |our |two )?\w* ?systems?|to (the|their|another|a) ([\w'’]+ )?systems?)\b"),
        ("me", "Just me", r"\b(i|my|me|myself)\b"),
    )),
    ("when", "When does it happen?", (
        ("ask", "When someone needs it", r"\b(whenever (some|any)one|on demand|sometimes|when i ask)\b"),
        ("repeat", "Again and again, or on a schedule", r"\b(every|each|daily|weekly|monthly|hourly|nightly|always|automatic\w*|schedule\w*|morning|overnight|alert\w*|remind\w*|re-?typ\w*|cop(y|ies|ying)|repeat\w*|as soon as)\b"),
    )),
    ("steps", "Are the steps the same each time?", (
        ("same", "Yes, the same steps", r"\b(same|cop(y|ies|ying)|re-?typ\w*|forward\w*|export\w*|import\w*|report\w*|paper|spreadsheets?|excel|fill\w*|send\w*|remind\w*|checklist)\b"),
        ("vary", "No, it depends", r"\b(why|figure out|investigat\w*|depends|different|decid\w*|diagnos\w*|root cause|complain\w*|complaints?|unclear|judge\w*|research\w*|troubleshoot\w*|plan\w*|negotiat\w*|keeps? (stopping|failing|breaking)|nobody knows)\b"),
    )),
    ("data", "Where is the information?", (
        ("here", "In RattleOS", r"\b(stock|invoices?|orders?|work orders?|unpaid)\b"),
        ("machines", "In machines or sensors", r"\b(sensors?|plc|scada|temperature|vibration|cycle times?|telemetry|machine data|opc|mqtt|energy)\b"),
        ("system", "In another system", r"\b(erp|sap|crm|mes|odoo|netsuite|oracle|salesforce|sharepoint|database|sql|jira|systems?|quickbooks|servicenow)\b"),
        ("files", "In documents, emails or pictures", r"\b(emails?|pdfs?|documents?|drawings?|photos?|pictures?|images?|scans?|manuals?|certificates?|paper|forms?|spreadsheets?|excel|contracts?|quotes?|notes?)\b"),
    )),
    ("goal", "What should come out of it?", (
        ("act", "A job gets done", r"\b(automat\w*|send\w*|create|creates|creating|updat\w*|enter\w* (it|them) in|re-?typ\w*|cop(y|ies|ying)|process\w*|schedul\w*|sync\w*|remind\w*|alert\w*|push\w*|chas\w*|repl(y|ies|ying))\b"),
        ("why", "We learn why something happens", r"\b(why|root cause|diagnos\w*|investigat\w*|troubleshoot\w*|keeps? (stopping|failing|breaking)|nobody knows|figure out)\b"),
        ("record", "Things get written down and tracked", r"\b(track\w*|log\w*|record\w*|on paper|written down|sign-?off|checklists?|enter|register\w*|count\w*|inspections?)\b"),
        ("know", "Someone gets an answer", r"\b(know|see|ask\w*|answer\w*|find|look up|search\w*|what|when|where|how many|status|show|check)\b"),
    )),
)
# When a sentence has words for several choices, the more telling one is looked for first.
FIRST = {"who": ("systems", "public", "team", "me"), "steps": ("vary", "same"), "data": ("machines", "system", "files", "here"), "goal": ("why", "act", "record", "know"), "when": ("repeat", "ask")}

# What each fact speaks for: points, and the reason in words that a person can check.
WEIGHTS = {
    ("who", "public"): {"webpage": (6, "People outside your company can open a page without an account or training.")},
    ("who", "systems"): {"api": (6, "Another program has to use it, and programs talk through an API.")},
    ("who", "team"): {"app": (2, "Your team can share one screen, so everyone sees the same thing."), "workflow": (0, "")},
    ("who", "me"): {"mcp": (2, "One person can simply ask an AI, so there is no need for a new screen."), "agent": (1, "One person can hand it the whole job and check the result.")},
    ("when", "repeat"): {"workflow": (4, "It comes back again and again, so it should start by itself."), "api": (1, "It runs without a person.")},
    ("when", "ask"): {"mcp": (2, "Someone asks when they need it."), "app": (1, "Someone opens it when they need it."), "agent": (1, "Someone starts it when they need it."), "webpage": (1, "Someone opens it when they need it.")},
    ("steps", "same"): {"workflow": (2, "The steps are known, so fixed steps are cheaper and easier to trust than an agent."), "app": (1, "The steps are known, so a screen can guide people through them."), "api": (1, "The steps are known.")},
    ("steps", "vary"): {"agent": (4, "Nobody can write the steps down beforehand, so the AI has to choose the next one."), "mcp": (1, "Questions differ each time.")},
    ("data", "here"): {"app": (1, "The records are already in RattleOS."), "mcp": (1, "The assistant can already read these records.")},
    ("data", "system"): {"mcp": (3, "The AI needs a safe way into that system, and an MCP server is that way in."), "api": (1, "That system has to be reached from outside.")},
    ("data", "files"): {"workflow": (1, "A model can read the documents as one of the steps."), "agent": (1, "It has to read documents before it can decide.")},
    ("data", "machines"): {"workflow": (2, "Machine data arrives all the time, so something has to watch it."), "api": (2, "Machines need an address to send their data to.")},
    ("goal", "act"): {"workflow": (2, "A job has to be finished, not just answered."), "agent": (2, "A job has to be finished, not just answered."), "api": (1, "Another system gets something done.")},
    ("goal", "why"): {"agent": (4, "Finding a cause means following clues from one place to the next.")},
    ("goal", "record"): {"app": (5, "People have to enter things, and a form with checks beats paper and spreadsheets.")},
    ("goal", "know"): {"mcp": (3, "An answer is enough, so let the AI look it up."), "webpage": (1, "An answer is enough, and a page can show it.")},
}
# In order from the simplest to the most demanding, which also settles a tie.
APPROACHES = {
    "mcp": {
        "name": "MCP connection", "short": "Let the AI look things up in a system you already have.", "job": "questions",
        "path": (("person", "Someone asks"), ("ai", "AI"), ("shield", "Rattle decides"), ("plug", "MCP server"), ("data", "Your system")),
        "steps": ("Write down five real questions people ask today.", "Connect the system with an account that can only read.", "Allow the lookups in RattleOS and leave changes blocked.", "Compare its answers with the system for a week."),
        "unless": "people need to enter things, or the job should run by itself",
    },
    "webpage": {
        "name": "Web page", "short": "Publish it once, so nobody has to call or ask.", "job": "code",
        "path": (("person", "Visitor"), ("page", "Web page"), ("shield", "Only what you share"), ("data", "Your records")),
        "steps": ("List the three things people ask for most.", "Decide which facts may be public, and what needs a sign-in.", "Build one page and try it with one customer.", "Count the calls and emails before and after."),
        "unless": "it's only for your own team, or people need to change records",
    },
    "app": {
        "name": "App", "short": "Give your team one screen instead of paper and spreadsheets.", "job": "code",
        "path": (("person", "Your team"), ("app", "App"), ("shield", "Checks"), ("data", "Records"), ("chart", "Overview")),
        "steps": ("Take the paper form or spreadsheet as the first draft.", "Keep only the fields that someone really uses.", "Try it with one shift on one line.", "Then add the overview for the supervisor."),
        "unless": "no person has to enter anything",
    },
    "workflow": {
        "name": "Workflow", "short": "Fixed steps that start by themselves, with AI only where reading is needed.", "job": "documents",
        "path": (("clock", "It starts"), ("page", "Read"), ("ai", "AI fills in"), ("shield", "Rattle decides"), ("done", "Done")),
        "steps": ("Write the steps down as someone does them today.", "Use AI only for the step that needs reading. Make the others plain rules.", "Let a person approve each result for the first two weeks.", "Then let the ones that are always right go through."),
        "unless": "the steps change every time",
    },
    "api": {
        "name": "API", "short": "A fixed address where other software sends or fetches data.", "job": "code",
        "path": (("app", "Their software"), ("shield", "Key and limits"), ("plug", "API"), ("data", "Your system")),
        "steps": ("Agree with the other side on the fields and their units.", "Start with one read-only call.", "Give each partner a separate key that you can switch off.", "Log each call, and warn someone when they stop."),
        "unless": "a person will use it directly",
    },
    "agent": {
        "name": "Agent", "short": "AI that chooses its own next step, and asks before it changes anything.", "job": "tasks",
        "path": (("person", "You set the goal"), ("ai", "Agent plans"), ("shield", "Rattle decides"), ("plug", "Uses tools"), ("done", "Reports back")),
        "steps": ("Pick three past cases where you know the answer.", "Give it read access to what a person would look at.", "See whether it reaches the same answer, and how.", "Keep every change waiting for a person's approval."),
        "unless": "you can write the steps down, because then a workflow is cheaper and steadier",
    },
}
READY = (  # What RattleOS can do already.
    ("production", "Production", r"\b(machines?|downtime|stops?|stopped|stopping|work orders?|scrap|production|shift)\b"),
    ("stock", "Stock", r"\b(stock|inventory|parts|raw material|reorder)\b"),
    ("orders", "Orders", r"\b(customer orders?|ship\w*|deliver\w*)\b"),
    ("invoices", "Invoices", r"\b(invoices?|unpaid|overdue|payments?|pays?|paid)\b"),
)
SOURCE = {
    "text": "Start with the simplest thing that works. Fixed workflows suit well-defined tasks, and agents suit open-ended ones.",
    "title": "Building effective agents", "by": "Anthropic, 2024", "url": "https://www.anthropic.com/engineering/building-effective-agents",
}


def read(text):
    """The facts that the words point to, and which of them are only guesses."""
    words, facts, guessed = " ".join(text.lower().split()), {}, []
    for key, _, choices in FACTS:
        patterns = {choice: pattern for choice, _, pattern in choices}
        found = next((choice for choice in FIRST[key] if re.search(patterns[choice], words)), None)
        facts[key] = found or choices[0][0]
        if not found:
            guessed.append(key)
    return facts, guessed


def solve(text, facts=None):
    if not isinstance(text, str) or not text.strip() or len(text) > LIMIT:
        raise ValueError("Describe the problem in at most 4,000 characters.")
    known, guessed = read(text)
    for key, choice in (facts or {}).items():
        if key not in known or choice not in {option[0] for option in next(f[2] for f in FACTS if f[0] == key)}:
            raise ValueError("Unknown answer.")
        known[key] = choice
        guessed = [other for other in guessed if other != key]
    points, reasons = dict.fromkeys(APPROACHES, 0), {name: [] for name in APPROACHES}
    for fact in known.items():
        for name, (weight, reason) in WEIGHTS[fact].items():
            points[name] += weight
            if reason:
                reasons[name].append((weight, reason))
    order = sorted(APPROACHES, key=lambda name: -points[name])  # A stable sort, so the simplest wins a tie.
    top = points[order[0]] or 1
    ranked = []
    for name in order:
        about = APPROACHES[name]
        why = list(dict.fromkeys(reason for _, reason in sorted(reasons[name], key=lambda pair: -pair[0])))[:3]
        ranked.append({
            "id": name, "name": about["name"], "short": about["short"], "job": about["job"], "steps": about["steps"], "unless": about["unless"],
            "path": about["path"], "why": why, "fit": round(100 * points[name] / top),
        })
    words = text.lower()
    return {
        "text": " ".join(text.split()), "facts": known, "guessed": guessed, "ranked": ranked, "close": ranked[1]["fit"] >= 85,
        "questions": [{"key": key, "ask": ask, "choices": [[choice, label] for choice, label, _ in choices]} for key, ask, choices in FACTS],
        "ready": [{"id": app, "name": name} for app, name, pattern in READY if re.search(pattern, words)][:2], "source": SOURCE,
    }
