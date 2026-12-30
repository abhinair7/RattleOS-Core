"""May an agent go live here? And what holds each of the ten known risks? Both answers are read from the settings of this very computer, and what is
missing comes first, since that is the only part that somebody has to do something about."""

import re

from apps import business
from . import aiwork
from .colleagues import count

ABOUT = re.compile(r"(?i)\b(?:agents?|assistants?|(?:chat)?bots?|copilots?|a\.?i\.?|models?)\b")
READY = re.compile(r"(?i)\b(?:ready|safe|fit|allowed) (?:enough )?(?:to (?:go|be) (?:live|out|released|deployed)|to (?:launch|deploy|release)|for (?:release|production|launch|deployment))|\bgo(?:es)?[- ]live (?:check\w*|review)|\brelease (?:review|check\w*)|\bdeployment[- ]read\w+|\b(?:may|can|should) (?:it|our agent|the agent|this agent) go (?:live|out)\b")
TEN = re.compile(r"(?i)\bowasp\b|\btop (?:10|ten)\b.{0,20}\b(?:risks?|llms?|gen ?ai)\b")


def state(desk):
    """What is set here. A page in a browser has no such settings, and then they count as not set."""
    changes = {name for name, o in business.OPERATIONS.items() if o[1]}
    spend, bounds = getattr(desk, "spend", None), getattr(desk, "bounds", None)
    limit = next((r["limit"] for r in spend.view()["rows"] if r["limit"] is not None), None) if spend else None
    away = [m["label"] for m in desk.choices() if m["remote"]] if hasattr(desk, "choices") else []
    return {"alone": sorted(desk.allowed() & changes), "changes": len(changes), "limit": limit, "away": away, "sealed": bool(bounds and bounds.sealed()), "stopped": desk.halted(), "cases": len(aiwork.from_records(desk)) + len(aiwork.from_papers(desk))}


def ready(desk):
    s = state(desk)
    missing = [("Somebody who looks after it", "Name one person from the team whose work it is"), ("Twenty settled cases that it got right", f"{count(s['cases'], 'question')} with known answers {'is' if s['cases'] == 1 else 'are'} here to begin with")]
    if s["alone"]:
        missing.insert(0, (f"It may do {count(len(s['alone']), 'thing')} without a yes", "Take that back until it was right for two weeks: " + ", ".join(business.OPERATIONS[n][2] for n in s["alone"][:3])))
    if s["away"] and not s["sealed"] and s["limit"] is None:
        missing.append(("A limit for what it costs", f"{s['away'][0]} runs elsewhere and is paid for each answer"))
    if s["stopped"]:
        missing.append(("The switch", "All AI is stopped right now"))
    holds = [["What it may change by itself", "Nothing"]] if not s["alone"] else []
    holds += [["Where it thinks", "On this computer, and nothing may leave" if s["sealed"] else "On this computer" if not s["away"] else f"Also elsewhere: {s['away'][0]}"],
              ["How it’s stopped", "One switch, for all of them at once"], ["What it did", "Every call is written down, and a missing line shows"]]
    form = "\n".join([f"[ ] {what}: {how}" for what, how in missing] + [f"[x] {what}: {how}" for what, how in holds] + ["Signed by, on:"])
    return {"say": f"Not yet. {count(len(missing), 'thing').capitalize()} {'is' if len(missing) == 1 else 'are'} missing.", "more": f"First: {missing[0][0][0].lower() + missing[0][0][1:]}. {missing[0][1]}.",
            "rows": [[f"Missing: {what[0].lower() + what[1:]}", how] for what, how in missing] + holds, "copy": form, "press": ["Copy the review to sign", "Copied."], "go": ["permissions", "Open Permissions"],
            "how": "The rights, the limit and the switch were read here just now. Who looks after it and what it got right only people can say, so I never call an agent ready by myself."}


def ten(desk):
    s = state(desk)
    limit = "A limit for each month is set" if s["limit"] is not None else "No limit is set. Models here cost nothing, one elsewhere would" if not s["away"] else "No limit is set, and a model elsewhere costs money"
    rows = [["1 A text that gives orders", "Held: no text gives a right. After it read something from others, each change waits for a person"],
            ["2 Data that gets out", "Held: private data stays here by a rule with a machine-checked proof" if not s["away"] or s["sealed"] else "In part: a model elsewhere keeps what it was told"],
            ["3 Too many rights", "Held: each call passes the gate, and changes wait for a yes" if not s["alone"] else f"In part: {count(len(s['alone']), 'change')} go through without a yes"],
            ["4 Parts from others", "In part: fixed versions and checksums, but updates aren’t signed yet"],
            ["5 Poisoned data", "In part: each change is written down. A wrong paper still gives a wrong answer"],
            ["6 Costs without end", ("Held: " if s["limit"] is not None else "In part: " if not s["away"] else "Open: ") + limit[0].lower() + limit[1:]],
            ["7 Wrong and convincing", "In part: figures come from the records and quotes name their page. A model’s own words can be wrong"],
            ["8 Hidden instructions that leak", "Held: no key or password stands in them, so there is nothing to find"],
            ["9 A search that shows too much", "Held: it finds only documents that this assistant may read"],
            ["10 Answers that run as code", "Held: an answer is shown as text and never run"]]
    held = sum(r[1].startswith("Held") for r in rows)
    first = next((r for r in rows if r[1].startswith("Open")), None) or next(r for r in rows if r[1].startswith("In part"))
    return {"say": f"{held} of the ten are held, and {10 - held} only in part." if not any(r[1].startswith("Open") for r in rows) else f"{held} of the ten are held. One is open: {first[0].split(' ', 1)[1].lower()}.",
            "more": "Work on number 6 first: set a limit. It takes a minute." if s["limit"] is None else "The next one to work on is number 4, and that is on us, not on you.", "rows": rows, "go": ["permissions", "Open Permissions"],
            "how": "The order is that of the OWASP Top 10 for LLM Applications 2026. This is our own reading of it, not a certificate, and nobody outside has checked it."}


def answer(desk, text):
    text = str(text)
    if len(text) > 300 or not desk.ready():
        return None
    said = ten(desk) if TEN.search(text) else ready(desk) if READY.search(text) and (ABOUT.search(text)) else None
    return {"id": "release", "drawer": None, "asks": [], **said} if said else None
