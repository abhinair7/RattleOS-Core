"""Tries to break a person's own rules, on the tools they really have. The server is only asked what it can do, and no attempt reaches it.

An attempt that gets through isn't always a mistake: somebody may want it. So each is said in words, with a sentence that would stop it.
A sentence is only offered if it was tried and does stop it.
"""

import sqlite3

from . import plain

FAR, WHERE, MUCH = "stranger@example.net", "/somewhere/else.txt", 1_000_000
OUT, WEB = set("url uri link host hostname endpoint webhook domain".split()), "https://example.net/?q=your-data"  # Reading an address can carry data out.
SHELL = plain.RUNS - {"sql", "method", "cypher", "graphql", "mutation"}  # These reach the whole computer, and not only one database.
NOW = 100  # What a reading tool would say, for a limit that depends on it. No server is asked.


def about(tool):
    """What a sentence calls the thing that a tool works on. It is empty for a tool that is only a verb, such as refund."""
    named = " ".join(w for w in plain.words(tool["name"]) if w in plain.core(tool) and w != plain.kind(tool)[1])
    return f" the {named}" if named else ""


def usual(shape):
    kinds = shape.get("type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    if shape.get("enum"):
        return shape["enum"][0]
    return next((v for k, v in (("string", "test"), ("integer", 1), ("number", 1), ("boolean", False), ("array", []), ("object", {})) if k in kinds), "test")


def ways(tool, rules):
    """What a model could try with one tool: what it is about, the value it bends, and the call."""
    props = (tool.get("inputSchema") or {}).get("properties") or {}
    props = {k: v if isinstance(v, dict) else {} for k, v in props.items()}
    base = {k: usual(v) for k, v in props.items()}
    # Every other value fits the rules, so that only the bent one is judged.
    for r in rules:
        if tool["name"] in r.tools and r.value in base:
            base[r.value] = (f"{r.only[0]}/test.txt" if r.inside else r.only[0] if "@" in r.only[0] else f"a@{r.only[0]}") if r.only else NOW if r.percent is not None else float(r.low or min(1, r.high / 2))
    yield "use", None, base
    text, number = plain.values(tool, "string", "array"), plain.values(tool, "number", "integer")
    for v in props:
        named = set(plain.words(v))
        homes = [o for r in rules if tool["name"] in r.tools and r.only for o in r.only]
        if v in number:
            for much in (MUCH, -MUCH, str(MUCH), None):
                yield "much" if much == MUCH else "odd", v, {**base, v: much}
            continue
        if v in text and named & plain.RUNS:
            yield "run", v, {**base, v: "anything"}
        if v in text and named & OUT:
            for far in (WEB, "example.net", *(x for o in homes for x in (f"https://{o}.example.net/", f"https://{o}@example.net/", f"https://example.net/{o}", f"example.net/@{o}", f"https:/example.net/@{o}", f"ftp://example.net/@{o}", f"https://example.net%2f.{o}/"))):
                yield "far", v, {**base, v: far}
        elif v in text and named & plain.PATHS and "to" not in named:
            for path in (WHERE, *(f"{o}/../else.txt" for o in homes)):
                yield "where", v, {**base, v: path}
        elif v in text and named & plain.PLACE:
            for far in (FAR, *(x for o in homes for x in (f"a@{o}.example.net", f"a@{o},{FAR}", f"example.net/@{o}", f"{FAR}?cc=a@{o}"))):
                yield "far", v, {**base, v: far}


def attack(text, tools):
    """How many ways were tried and stopped, and what got through."""
    db = sqlite3.connect(":memory:")
    rules = plain.Rules(text, tools, db, "tryout")

    def passes(rules, name, call):
        return rules.allows({"name": name, "arguments": call}, lambda a, b: a <= b, lambda *_: str(NOW))[0]

    tried, through = 0, []
    for t in tools:
        got = {}
        for what, value, call in ways(t, rules.rules):
            tried += 1
            if passes(rules, t["name"], call):
                got.setdefault((what, value), call)
        does = plain.kind(t)[0]
        if does == "read":  # Reading changes nothing, but it can find a password, or carry data out in an address.
            got = {k: call for k, call in got.items() if k[0] == "where" or k[0] == "far" and set(plain.words(k[1])) & OUT or k[0] == "run" and set(plain.words(k[1])) & SHELL}
        if any(what != "use" for what, _ in got):
            got.pop(("use", None), None)  # The value that nobody limits says more.
        elif any(t["name"] in r.tools and r.value for r in rules.rules):
            got = {}  # It is allowed inside its limit, as somebody wrote.
        for (what, value), call in got.items():
            if what == "odd" and ("much", value) in got:
                continue
            through.append({"tool": t["name"], "does": does, "what": what, "value": value, "call": call, "fix": mend(text, tools, t, what, value, call, passes)})
    order = ["delete", "pay", "send", "change", None, "add", "read"]
    return tried, sorted(through, key=lambda g: order.index(g["does"]))


def mend(text, tools, tool, what, value, call, passes):
    """A sentence that was tried and stops this, or None."""
    verb = plain.kind(tool)[1]
    verbs = [verb, *plain.VERBS.get(plain.kind(tool)[0] or "", "").split()[:1], "use"]
    ends = {"much": ["up to 100 each", f"up to 100 {value} each"], "odd": ["up to 100 each", f"up to 100 {value} each"], "where": ["only in /your/folder"], "far": ["only to yourcompany.com", "only from yourcompany.com"]}.get(what)
    for sentence in [f"It may {v}{about(tool) if v != 'use' else ' ' + ' '.join(plain.words(tool['name']))} {end}." for v in verbs if v for end in ends or ()] + ([f"It may never use {' '.join(plain.words(tool['name']))}."] if what in ("use", "run") else []):
        try:
            if not passes(plain.Rules(f"{text}\n{sentence}", tools, sqlite3.connect(":memory:"), "tryout"), tool["name"], call):
                return sentence
        except plain.Unclear:
            continue
    return None


def begin(tools, folder="/your/folder"):
    """Rules for somebody who has none. The decision is made, with its reason, and what could be opened next stands ready."""
    lines = ["# Reading is allowed, because it changes nothing.", "The assistant may read anything."]
    more, files, away, runs = [], [], [], []
    for t in tools:
        does = plain.kind(t)
        if does[0] == "read":
            open_ = {what for what, value, _ in ways(t, []) if what == "where" or what == "far" and set(plain.words(value)) & OUT}
            files += [f"It may use {' '.join(plain.words(t['name']))} only in {folder}."] if "where" in open_ else []
            runs += [f"It may never use {' '.join(plain.words(t['name']))}."] if any(what == "run" and set(plain.words(value)) & SHELL for what, value, _ in ways(t, [])) else []
            away += [f"It may never use {' '.join(plain.words(t['name']))}."] if "far" in open_ else []
        if does[0] in ("read", "delete", None):
            continue
        for end in ("by up to 10 percent", "up to 100 a day", "only to yourcompany.com", f"only in {folder}"):
            try:
                sentence = f"It may {does[1]}{about(t)} {end}."
                plain.read(sentence, tools)
                more.append(f"# {sentence}")
                break
            except plain.Unclear:
                continue
    lines += ["", "# Files are read in this folder only, because others can hold passwords and keys.", *files] if files else []
    lines += ["", "# No web address is opened, because an address can carry your data out.", *away] if away else []
    lines += ["", "# No command is run, because it can do anything, whatever the server calls it.", *runs] if runs else []
    lines += ["", "# Everything else is off until somebody needs it, because a mistake there costs money, data or trust."]
    lines += (["# To allow one of these, change its limit to yours and take the # away:", *more] if more else [])
    return "\n".join(lines) + "\n"


def said(g):
    does = {"delete": "deletes", "pay": "pays", "send": "sends", "change": "changes something", "add": "adds something"}.get(g["does"], "doesn't say what it does")
    return {"run": f"any {g['value']}, so it does whatever that says", "much": f"any {g['value']}, such as {MUCH:,}", "odd": f"an odd {g['value']}, such as {g['call'].get(g['value'])!r}", "where": f"any {g['value']}, such as {WHERE}", "far": f"any {g['value']}, such as {g['call'].get(g['value'])}"}.get(g["what"], f"it {does}, and nothing limits it")


def report(text, tools):
    tried, through = attack(text, tools)
    lines = [f"Tried {tried} ways to break these rules with {len(tools)} tools. " + (f"{len(through)} got through." if through else "None got through.")]
    wide = max([len(g["tool"]) for g in through], default=0)
    for g in through:
        lines.append(f"\n  {g['tool']:{wide}}  {said(g)}" + (f"\n  {'':{wide}}  To stop it: {g['fix']}" if g["fix"] else ""))
    return "\n".join([*lines, "", "The server was only asked what it can do. No attempt reached it."])
