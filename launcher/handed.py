"""The apps on a person's screen, as on a car's: one for each part of the company, each with the few things that can be done in it today.

Whoever looks after IT decides which ones a person gets. An app is only words. Each row goes the way it would if the person had typed it, so a row
is there only for somebody who may see what it takes, and whatever changes something still waits for their yes. IT can also make a tile of its own
from a few steps, which run in order.

Each app is a beta: it holds what the system can do today and nothing that it can't.
"""

import re

MOST, STEPS = 8, 5

# Filled pictures for the apps, drawn for a square of 24.
TRUCK = "M2 5h12v10H2zM15 8h4l3 4v3h-7zM6.5 20a2.3 2.3 0 1 1 0-4.6 2.3 2.3 0 0 1 0 4.6zM17.5 20a2.3 2.3 0 1 1 0-4.6 2.3 2.3 0 0 1 0 4.6z"
BANK = "M12 3l9 5v2H3V8zM5 11h3v7H5zM10.5 11h3v7h-3zM16 11h3v7h-3zM3 19h18v2H3z"
TAG = "M3 3h8l10 10-8 8L3 11zM7.6 5.9a1.7 1.7 0 1 0 0 3.4 1.7 1.7 0 0 0 0-3.4z"
FACTORY = "M3 21V10l6 4v-4l6 4V4h4.5l1.5 17z"
PEOPLE = "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21c0-5 3-8 7-8s7 3 7 8zM17 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM17.6 13c3 .3 4.4 3 4.4 8h-4.3c0-3-.9-5.4-2.4-6.9.7-.6 1.5-1 2.3-1.1z"
SHIELD = "M12 2l8 3v6c0 5-3.4 9.4-8 11-4.6-1.6-8-6-8-11V5zM8.2 11.6l-1.5 1.5 3.9 3.9 6.8-6.8-1.5-1.5-5.3 5.3z"
STAR = "M12 3l2.6 6 6.4.6-4.9 4.3 1.5 6.4L12 17l-5.6 3.3 1.5-6.4L3 9.6l6.4-.6z"
BOLT = "M13.5 2L4 14h6.5L9.5 22 20 9.500h-6.500z"

# A name, its two colours, its picture, and its rows: what the row says, what it asks, and what somebody has to see for it. "lets" is not a drawer:
# it is what whoever looks after IT has. Every row is tried in the tests with exactly what it names here.
PHONE = "M5 3h4l2 5-2.5 2a11 11 0 0 0 5.5 5.5L16 13l5 2v4a2 2 0 0 1-2 2C10.2 21 3 13.8 3 5a2 2 0 0 1 2-2z"
# Call cards are for the people who take customer calls. IT can hand them to somebody else, and nobody else has them on their own.
REPS = r"customer (?:service|support|success|care)|\bsupport\b|\bsales\b|account (?:manager|executive)|(?:call|contact) cent(?:re|er)"


def reps(role):
    return bool(re.search(rf"(?i){REPS}", role)) and not re.search(r"(?i)\b(?:it|desktop|systems?)\b", role)


APPS = (
    ("Finance", "#7d5c17", "#b58d2e", BANK, (
        ("Who owes us", "Who owes us money?", "customer order invoice"),
        ("Chase first", "Who should I chase first?", "customer invoice purchase"),
        ("Cash position", "What’s our cash position?", "invoice purchase"),
        ("Came in last month", "How much came in last month?", "customer order invoice"),
    )),
    ("Supply chain", "#a8761b", "#dca843", TRUCK, (
        ("Running low", "What is running low?", "product material"),
        ("Late suppliers", "Which supplier is late?", "supplier purchase"),
        ("Ready to ship", "Which orders can ship?", "order product"),
        ("Owed to suppliers", "What do we owe suppliers?", "invoice supplier purchase"),
    )),
    ("Sales", "#c8871a", "#efba4e", TAG, (
        ("Open orders", "How many open orders are there?", "customer order"),
        ("Best customers", "Who are our best customers?", "customer order"),
        ("Ready to ship", "Which orders can ship?", "order product"),
    )),
    ("Calls", "#9a6a12", "#d3a23c", PHONE, (
        ("On a call", "Listen to my call", "customer"),
    )),
    ("Production", "#8d6b2c", "#c0a058", FACTORY, (
        ("Stopped machines", "Which machines are stopped?", "machine"),
        ("At work now", "What are the machines working on?", "machine"),
        ("Late jobs", "Which jobs are late?", "product machine job"),
    )),
    ("People", "#b87a37", "#e3a964", PEOPLE, (
        ("Off next week", "Who is off next week?", "person leave"),
        ("Leave requests", "Who has asked for leave?", "person leave"),
        ("Head count", "How many people work here?", "person leave"),
        ("Next holiday", "When is the next holiday?", "person leave"),
    )),
    ("IT", "#5f4c26", "#8d733c", SHIELD, (
        ("Who sees what", "Who sees what?", "lets"),
        ("Changes to access", "Who changed access?", "lets"),
    )),
)
OWN, FLOW = ("#b99129", "#e6c463", STAR), ("#b99129", "#e6c463", BOLT)  # A tile of IT's own, and one with steps.


def app(name):
    return next((a for a in APPS if a[0].casefold() == name.casefold()), None)


def rows(name, person, may):
    """The rows of an app that this person gets answers from."""
    has = set(may) | ({"lets"} if person.get("lets") else set())
    return [{"name": says, "ask": ask} for says, ask, needs in app(name)[4] if set(needs.split()) <= has]


def usual(person, may):
    """What somebody has when nobody has chosen: every app that holds something for them."""
    return [{"name": name, "asks": []} for name, *_ in APPS if rows(name, person, may) and (name != "Calls" or reps(person.get("role", "")))][:MOST]


def of(person, may):
    chosen = person.get("tiles")
    return chosen if isinstance(chosen, list) else usual(person, may)


def lacks(tile, person, may, about):
    """The drawers that somebody still has to see for all of it. `about` says which ones a sentence is about."""
    needed = set().union(*(about(step) for step in tile["asks"])) if tile["asks"] else set().union(*(set(needs.split()) for _, _, needs in app(tile["name"])[4]))
    return needed - set(may) - {"lets"}


def shown(person, may):
    """As the person's page draws them. An app with nothing in it for them is not drawn."""
    drawn = []
    for tile in of(person, may):
        if not tile["asks"]:
            if (found := app(tile["name"])) and (here := rows(found[0], person, may)):
                drawn.append({"name": found[0], "from": found[1], "to": found[2], "path": found[3], "rows": here})
            continue
        dark, light, path = FLOW if len(tile["asks"]) > 1 else OWN
        drawn.append({"name": tile["name"], "from": dark, "to": light, "path": path, "asks": tile["asks"]})
    return drawn
