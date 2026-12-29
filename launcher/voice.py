"""One transcript in, one suggestion out. Only the desktop can approve a change."""

from datetime import date
import difflib
import re
import unicodedata


SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
NUM = {word: n for n, word in enumerate(SMALL)}
NUM.update({word: n * 10 for n, word in enumerate(TENS, 2)})
NUM.update(oh=0, too=2, to=2, ate=8, **{"for": 4})
ORD = dict(zip("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), range(1, 13)))
ORD.update({w + "th": NUM[w] for w in SMALL[13:]})
ORD.update({w[:-1] + "ieth": NUM[w] for w in TENS})
NUM.update(ORD)


def count(words):
    """Take a leading whole number. Leave 'and' between order lines alone."""
    first = words[0] if words else ""
    if first in ("a", "one") and words[1:2] == ["dozen"]:
        return 12, 2
    if first == "dozen":
        return 12, 1
    if re.fullmatch(r"[0-9]{1,10}(?:st|nd|rd|th)?", first):
        n = int(re.match(r"\d+", first)[0])
        return (n, 1) if n <= 10**9 else (None, 0)
    if first not in NUM:
        return None, 0
    n, i = NUM[first], 1
    if first in TENS and len(words) > 1 and 0 < NUM.get(words[1], 99) < 10:
        n, i = n + NUM[words[1]], 2
    if words[i:i+1] == ["hundred"] and 0 < n < 10:
        i += 1
        start = i + (words[i:i+1] == ["and"])
        rest, used = count(words[start:]) if start < len(words) else (None, 0)
        if rest is not None and rest < 100:
            return n * 100 + rest, start + used
        return n * 100, i
    return n, i


def number(s):
    words = re.sub(r"^(?:number |#\s*)", "", s).split()
    n, used = count(words)
    return n if used == len(words) else None


def identifier(s):
    # Two separately dictated digits are common in order numbers.
    words = s.removeprefix("number ").split()
    if len(words) == 2 and all(w in SMALL[:10] or w == "oh" for w in words):
        return 10 * NUM[words[0]] + NUM[words[1]]
    return number(s)


def clean(s):
    s = unicodedata.normalize("NFKC", s).casefold().replace("’", "'")
    s = re.sub(r"(?<=[a-z])[-‐‑–](?=[a-z])|[,!;:?]", " ", s)
    return " ".join(s.strip(" .").split())


def tidy(text, names):
    """Dictation only. Restore an exact company name without interpreting it."""
    plain = " ".join(text.split())
    found = [name for name in names if name.casefold() == plain.casefold()]
    return found[0] if len(found) == 1 else plain


def reply(kind, say, **fields):
    return dict(kind=kind, say=say, **fields)


def change(operation, **arguments):
    values = {k: v for k, v in arguments.items() if v is not None}
    return reply("do", "Please check the change.", name=operation, arguments=values)


def show(app, find=None):
    return reply("open", "Opening " + app + ".", app=app, find=find)


def more(action, field, question):
    return reply("more", question, question=question, then=action, field=field)


def repeat():
    return more(reply("help", "Try again."), "text", "Could you repeat one command?")


def choose(pairs, question="Which one?"):
    options = [dict(label=label, then=action) for label, action in pairs]
    return reply("choose", question, question=question, options=options)


# Name matching is one way. A record may supply a value, never instructions.
PUNCT = re.compile(r"[\W_]+")
SOUNDS = str.maketrans("ckqzvdtpb", "kkksfttbb", "aeiouyhw")
DOUBLE = re.compile(r"([a-z])\1+")
TABLES = {"machine": "production", "product": "stock", "customer": "customers", "material": "supply"}
ALIASES = {"machine": "kind", "product": "sku", "customer": "contact", "material": "code", "supplier": "contact"}


def compact(s):
    key = s.casefold().replace(" ", "").replace("-", "")
    return key if key.isalnum() else PUNCT.sub("", key)


def sound(key):
    letters = key.replace("ph", "f").translate(SOUNDS)
    return DOUBLE.sub(r"\1", letters)


def near(a, b):
    """One recognizer error in a long consonant sequence, with a shared start."""
    if min(len(a), len(b)) < 5 or a[:3] != b[:3] or abs(len(a) - len(b)) > 1:
        return False
    if len(b) > len(a):
        a, b = b, a
    i = next((i for i in range(len(b)) if a[i] != b[i]), len(b))
    return a[i+1:] == b[i + (len(a) == len(b)):]


def machine_key(phrase):
    words = phrase.split()
    if words:
        words[0] = {"meal": "mill", "bill": "mill", "lay": "lathe", "late": "lathe"}.get(words[0], words[0])
        for i in range(1, len(words)):
            n = number(" ".join(words[i:]))
            if n is not None:
                words[i:] = [str(n)]
                break
    return compact(" ".join(words))


def singulars(key):
    keys = {key}
    if key.endswith("s"):
        keys.add(key[:-1])
    if key.endswith(("sses", "xes", "ches", "shes")):
        keys.add(key[:-2])
    if key.endswith("ies"):
        keys.add(key[:-3] + "y")
    return keys


def matches(state, field, phrase):
    key = machine_key(phrase) if field == "machine" else compact(phrase)
    if not key:
        return []
    keys = singulars(key)
    sounds = {sound(k) for k in keys if len(k) >= 4}
    sounds = {k for k in sounds if len(k) >= 3}
    initial = key[0].translate(SOUNDS)
    scores = []
    alias = ALIASES[field]
    for row in state.get(field + "s", ()):
        name = row["name"]
        k = compact(name)
        if k in keys:
            score = 100
        elif key[-1].isdigit():
            score = 0  # Neither Mill 20 nor Mill 21 is Mill 2.
        elif len(key) >= 3 and (any(k.startswith(x) for x in keys if len(x) >= 3) or key in name.casefold().split()):
            score = 84
        elif sounds and abs(len(k) - len(key)) <= 3 and k[:1].translate(SOUNDS) == initial:
            code = sound(k)
            score = 80 if code in sounds else 0
            if not score and field != "machine" and k.isalpha() and key.isalpha() and k[:3] == key[:3]:
                if any(near(code, other) for other in sounds):
                    score = 73
        else:
            score = 0
        other = row.get(alias)
        if other and (compact(other) == key or field in ("customer", "supplier") and key in other.casefold().split()):
            score = max(score, 94 if field == "product" else 82)
        if score:
            scores.append((score, name))
    best = max((s for s, _ in scores), default=0)
    return [name for s, name in scores if best - s <= 8]


def products(state, lines):
    """Resolve all full names and SKUs together. Only try fuzzy matches for misses."""
    wanted = {key: [] for _, phrase in lines for key in singulars(compact(phrase)) if key}
    for row in state.get("products", ()):
        for value in (row["name"], row.get("sku", "")):
            key = compact(value)
            if key in wanted:
                wanted[key].append(row["name"])
    found = []
    for n, phrase in lines:
        names = {name for key in singulars(compact(phrase)) for name in wanted.get(key, ())}
        choices = sorted(names) if names else matches(state, "product", phrase)
        if len(choices) != 1 and len(lines) > 1:
            return []
        found.append((n, choices))
    return found


def named(state, field, phrase, build, names=None):
    if names is None:
        names = matches(state, field, phrase) if phrase else [r["name"] for r in state.get(field + "s", ())]
    if len(names) == 1 and phrase:
        return build(names[0])
    question = "Which " + field + "?"
    if 2 <= len(names) <= 6:
        return choose([(name, build(name)) for name in names], question)
    partial = build(None)
    while partial["kind"] == "more":
        partial = partial["then"]
    return more(partial, field, question)


def numbered(state, operation, field, words, **args):
    rows = state.get(field + "s", ())
    n = identifier(words)
    if n and any(row["id"] == n for row in rows):
        return change(operation, **{field: n}, **args)
    label = field.replace("_", " ")
    question = "Which " + label + "?"
    if not words:
        ids = [r["id"] for r in rows if
               (field == "order" and r["status"] == "open") or
               (field == "purchase" and r["status"] == "open") or
               (field == "invoice" and not r["paid"]) or
               (field == "work_order" and not r["finished"])]
        if 2 <= len(ids) <= 6:
            return choose([(f"{label.title()} {i}", change(operation, **{field: i}, **args)) for i in sorted(ids)], question)
    return more(change(operation, **args), field, question)


def machine(state, verb, body):
    body = re.sub(r"^(?:the )?(?:machine )?", "", body)
    if verb != "stop":
        if verb == "start" and body.endswith(" back up"):
            body = body[:-8]
        return named(state, "machine", body, lambda m: change("restart_machine", machine=m))
    # Find the longest complete machine name in one pass, independent of reason length.
    words = body.split()
    if re.search(r"\b(?:ship|cancel|stop|restart|resume|add|mark|turn|scratch|undo|hold|unless|tomorrow|later)\b", body):
        return repeat()
    prefixes = {machine_key(" ".join(words[:i])): i for i in range(1, min(8, len(words)) + 1)}
    end, names = 0, []
    for row in state.get("machines", ()):
        size = prefixes.get(compact(row["name"]), 0)
        if size > end:
            end, names = size, []
        if size and size == end:
            names.append(row["name"])
    if not end:
        end = 1
        names = matches(state, "machine", words[0]) if words else []
    if not names:
        return more(change("stop_machine"), "machine", "Which machine stopped?")
    tail = words[end:]
    if tail and (tail[0] in ("and", "plus", "number") or tail[0] != "for" and
                 (count(tail)[1] or re.search(r"\d", tail[0]))):
        return repeat()
    if re.search(r"\b(?:mill|meal|bill|lay|lathe|laser|oven|printer|tester) (?:\d+|\w+)\b", " ".join(tail)):
        return repeat()
    reason = re.sub(r"^(?:because of |because |due to |for |reason |uh |um )", "", " ".join(tail))
    reason = re.sub(r"\b2 (hot|cold|high|low|loud|slow|fast)\b", r"too \1", reason)

    def stopped(name):
        if reason and len(reason) <= 200:
            return change("stop_machine", machine=name, reason=reason)
        return more(change("stop_machine", machine=name), "reason", "Why did it stop?")
    return named(state, "machine", body, stopped, names)


def order(state, body):
    words = body.split()
    start = next((i for i in range(1, len(words)) if count(words[i:])[1]), len(words))
    customer, words = " ".join(words[:start]), words[start:]
    lines = []
    while words:
        n, used = count(words)
        if not n:
            return repeat()
        end = words.index("and", used) if "and" in words[used:] else len(words)
        product = " ".join(words[used:end])
        if not product or end == len(words) - 1:
            return repeat()
        lines.append((n, product))
        words = words[end+1:]
    resolved = products(state, lines) if lines else []

    def sale(name):
        if not resolved:
            return more(change("create_order", customer=name), "lines", "What products and quantities?")
        items = []
        for n, names in resolved:
            if len(names) != 1:
                if len(lines) == 1 and 2 <= len(names) <= 6:
                    return choose([(p, change("create_order", customer=name, lines=[dict(product=p, quantity=n)]))
                                   for p in names], "Which product?")
                return more(change("create_order", customer=name), "lines", "Which products and quantities?")
            items.append(dict(product=names[0], quantity=n))
        return change("create_order", customer=name, lines=items)
    return named(state, "customer", customer, sale)


def job(state, body):
    parts, _, due = body.partition(" due ")
    items, _, place = parts.partition(" on ")
    n, used = count(items.split())
    if not n:
        return more(change("create_work_order"), "quantity", "How many parts?")
    product = " ".join(items.split()[used:])

    def plan(p, m):
        action = change("create_work_order", product=p, quantity=n, machine=m)
        try:
            action["arguments"]["due"] = date.fromisoformat(due).isoformat()
        except ValueError:
            return more(action, "due", "What date is it due?")
        return action
    return named(state, "product", product, lambda p: named(state, "machine", place, lambda m: plan(p, m)))


def business(s, state, original):
    m = re.fullmatch(r"(stop|restart|resume|start) (.+)", s)
    if m:
        return machine(state, *m.groups())
    if s in ("restart", "resume"):
        return machine(state, s, "")
    bought = supplies(s, state, original)
    if bought:
        return bought
    if s in ("new invoice", "create invoice", "create an invoice"):
        return numbered(state, "create_invoice", "order", "")
    m = re.fullmatch(r"(ship|dispatch|cancel)(?: (?:the )?order)?(?: (.+))?", s)
    if m:
        return numbered(state, "cancel_order" if m[1] == "cancel" else "ship_order", "order", m[2] or "")
    m = re.fullmatch(r"(?:mark )?(?:the )?invoice(?: (.+?))? (?:as )?paid", s)
    if m:
        return numbered(state, "mark_paid", "invoice", m[1] or "")
    m = re.fullmatch(r"(?:(?:new|create|make|raise) (?:an )?)?invoice (?:for )?order(?: (.+?))?(?: due in (.+) days?)?", s)
    if m:
        args = {}
        if m[2]:
            days = number(m[2])
            if days is None or days > 365:
                return repeat()
            args["due_in_days"] = days
        return numbered(state, "create_invoice", "order", m[1] or "", **args)
    m = re.fullmatch(r"(?:report |log |record )?(.+?) good(?: parts)?(?: (?:and )?(.+?) scrap(?:ped)?)?(?: (?:on|for) (?:work order|order|job) (.+))?", s)
    if m:
        good = number(m[1])
        scrap = number(m[2]) if m[2] else 0
        if good is None or scrap is None or not good + scrap:
            return repeat()
        return numbered(state, "report_output", "work_order", m[3] or "", good=good, **({"scrap": scrap} if m[2] else {}))

    m = re.fullmatch(r"(?:set|change|update) (?:the )?(?:reorder|warning) level (?:of |for )?(.+?) to (.+)", s) or \
        re.fullmatch(r"warn (?:me )?when (?:the )?(.+?) (?:drops?|falls?|gets?|goes) (?:down )?to (.+)", s)
    if m:
        level = number(m[2])
        ask = lambda a: more(a, "reorder_at", "At which level?") if level is None else dict(a, arguments=dict(a["arguments"], reorder_at=level))  # noqa: E731
        return thing(state, m[1], lambda p: ask(change("set_reorder", product=p)), lambda t: ask(change("set_level", material=t)))
    m = re.fullmatch(r"(?:set|change|update) (?:the )?(phone(?: number)?|contact(?: person)?) (?:of |for )(.+?) to (.+)", s)
    if m:
        # As it was said, since a phone number and a name lose something when they are cleaned.
        raw = re.search(r"\bto\s+(.+?)[.?!,]*$", original, re.I)
        value = (raw[1] if raw else m[3]).split(" to ")[-1]
        return named(state, "customer", m[2], lambda c: change("update_customer", customer=c, **{m[1].split()[0]: value}))

    m = re.fullmatch(r"(?:(?:we have|there are|there is|we ve got|only|just) )*(.+?) (?:left(?: in stock| on hand)?|in stock|on hand)", s)
    if m and s.startswith(m[1]) and number(m[1].split()[0]) is None:
        m = None  # Without "we have" it is a count only if it begins with one.
    if m:
        words = m[1].split()
        n, used = count(words)
        product = " ".join(words[used:])
    else:
        m = re.fullmatch(r"(?:set |update |change |correct )?(?:the )?(?:stock (?:of |for )?(.+?)|(.+?) stock) (?:to|is|at) (.+)", s)
        if m:
            product, n = m[1] or m[2], number(m[3])
    if m:
        if n is None:
            product = re.sub(r"^(?:only |just )?(?:some|any|a few|few|several|many|plenty of|a lot of|lots of|enough|no more|the) ", "", product)
            return thing(state, product, lambda p: more(change("set_stock", product=p), "stock", "What is the new count?"),
                         lambda t: more(change("count_material", material=t), "stock", "What is the new count?"))
        return thing(state, product, lambda p: change("set_stock", product=p, stock=n), lambda t: change("count_material", material=t, stock=n))
    m = re.fullmatch(r"(?:set|update) stock(?: (?:for |of )?(.+?))?(?: to)?", s)
    if m:
        return named(state, "product", m[1] or "", lambda p: more(
            change("set_stock", product=p), "stock", "What is the new count?"))

    m = re.fullmatch(r"(?:new|create|add|make|place) (?:a |an )?(work order|order)(?: for)?(?: (.+))?", s)
    if m:
        return (job if m[1] == "work order" else order)(state, m[2] or "")

    m = re.fullmatch(r"(?:new|add|create) (?:a )?(customer|product|machine|supplier|material)(?: called| named)?(?: (.+))?", s)
    if m:
        op = "add_" + m[1]
        if not m[2]:
            return more(change(op), "name", "What is the name?")
        key = {"product": "price", "material": "cost"}.get(m[1])
        name, _, asked = m[2].partition(" at ") if key else (m[2], "", "")
        if len(name) > (60 if m[1] == "machine" else 120):
            return more(change(op), "name", "What is the short name?")
        # Keep the speaker's capitalization for new records.
        raw = re.search(r"\b" + m[1] + r"\s+(?:(?:called|named)\s+)?(.+?)(?:\s+at\s+|[.?!,]*$)", original, re.I)
        if raw and clean(raw[1]) == name:
            name = raw[1]
        if not key:
            return change(op, name=name)
        amount = price(asked)
        if amount is None:
            return more(change(op, name=name), key, "What is the price?")
        return change(op, name=name, **{key: amount})


APPS = {a: a for a in "overview builder production customers orders stock invoices assistant permissions proof compute data accounts setup connections health agents documents scale boards tune flows machine".split()} | {"solve": "builder", "best setup": "tune", "workflows": "flows", "workflow": "flows", "machining": "machine", "milling": "machine", "security": "shield", "databases": "bases", "answer traces": "traces"}
APPS.update({name: name for name in ("planning", "quality", "maintenance")} | {"the plan": "planning", "schedule": "planning", "measurements": "quality", "faults": "quality", "breakdowns": "maintenance", "spare parts": "maintenance"})
APPS.update({name: name for name in ("reports", "tools", "traces", "work", "pcb")} | {"report": "reports", "circuit boards": "pcb", "what ai did": "work", "agent": "agents"})
APPS.update({"where ai pays": "industry", "ai plan": "industry", "industry": "industry", "industries": "industry", "ideas for ai": "industry"})
APPS.update({name: "traces" for name in ("ai cost and speed", "ai cost", "ai costs", "ai spending", "ai speed", "meter", "ai meter")})
APPS.update({name: "prompts" for name in ("prompt tests", "prompt test", "test a prompt", "test my prompt", "test prompts", "compare prompts", "prompts")})
APPS.update({"usb stick": "stick", "stick": "stick", "spare": "stick", "usb": "stick"})
APPS.update({"ai setup": "setup", "inventory": "stock", "products": "stock", "machines": "production",
             "work orders": "production", "dashboard": "overview", "supply chain": "supply", "supply": "supply", "purchasing": "supply", "proofs": "proof", "kernel": "proof", "rattle": "proof"})
APPS.update({"import": "bring", "imports": "bring", "bring in a file": "bring", "bring in files": "bring"})
SETTINGS = {"printer": "printers", "printers": "printers", "display": "display", "screen": "display",
            "battery": "battery", "wifi": "wifi", "sound": "sound", "bluetooth": "bluetooth", "volume": "sound"}


def desktop(s):
    s = s.replace("wi fi", "wifi").replace("blue tooth", "bluetooth")
    if re.fullmatch(r"make (?:this|the) (?:window|app) (?:bigger|full screen)", s):
        s = "maximize"
    m = re.fullmatch(r"(close|minimize|maximize)(?: (?:the |this )?(?:window|app)| this)?", s)
    if not m:
        m = re.fullmatch(r"(?:snap|move|tile)(?: (?:this |the )?window| this)? (?:to )?(?:the )?(left|right)", s)
    if m:
        return reply("window", "Moving the window." if m[1] in ("left", "right") else "Okay.", what=m[1], value=None)
    if s in ("show all windows", "all windows", "show windows"):
        return reply("window", "Showing windows.", what="all", value=None)
    m = re.fullmatch(r"(?:(?:go|switch) to |show )?(?:the )?(?:desktop (.+)|(.+) desktop)", s)
    if m and number(m[1] or m[2]) in (1, 2, 3):
        return reply("window", "Switching desktops.", what="desktop", value=number(m[1] or m[2]))
    m = re.fullmatch(r"(?:set |turn )?(?:the )?volume(?: to| at)?(?: (.+?)(?: percent|%)?)?", s)
    if m or s == "mute":
        volume = number(m[1] or "") if m else 0
        if volume is None or volume > 100:
            return more(reply("control", "Setting volume.", what="volume", value=None), "value", "What volume?")
        return reply("control", "Setting volume.", what="volume", value=volume)
    m = re.fullmatch(r"(?:(?:turn|switch) )?(?:the )?(wifi|bluetooth) (on|off)", s)
    if not m:
        m = re.fullmatch(r"(?:turn|switch) (on|off) (?:the )?(wifi|bluetooth)", s)
        if m:
            return reply("control", "Changing the setting.", what=m[2], value=m[1] == "on")
    if m:
        return reply("control", "Changing the setting.", what=m[1], value=m[2] == "on")
    m = re.fullmatch(r"(?:open |show |go to )?(\w+) settings", s)
    if m and m[1] in SETTINGS:
        return reply("control", "Opening settings.", what="settings", value=SETTINGS[m[1]])
    for key, words, choices in (
        ("theme", "theme|mode", {"dark": "dark", "light": "light"}),
        ("density", "density|rows", {"compact": "compact", "comfortable": "comfortable"}),
        ("wallpaper", "wallpaper|background", {"plain": "plain", "assembly hall": "hall", "hall": "hall", "servers": "servers", "data hall": "servers"}),
    ):
        m = re.fullmatch(rf"(?:(?:set|use|switch to) )?(?:the )?(?:(?:{words})(?: to)? )?(.+?)(?: (?:{words}))?", s)
        if m and m[1] in choices:
            return reply("look", "Changing the " + key + ".", key=key, value=choices[m[1]])


def thing(state, phrase, product, material):
    """A phrase that may name a product or a material. A product goes first, since that is what the company sells."""
    if not matches(state, "product", phrase) and matches(state, "material", phrase):
        return named(state, "material", phrase, material)
    return named(state, "product", phrase, product)


def supplies(s, state, original):
    """Buying in spoken words. Each of these is shown and waits for a yes, like every other change."""
    m = re.fullmatch(r"(?:cancel|close) (?:the )?purchase(?: order)?(?: (.+))?", s)
    if m:
        return numbered(state, "cancel_purchase", "purchase", m[1] or "")
    m = re.fullmatch(r"(?:order|buy|purchase|reorder) (?:another |more )?(.+?) from (.+)", s)
    if m:
        words = m[1].split()
        n, used = count(words)
        what = re.sub(r"^(?:more |meters? of |metres? of |m of |kilos? of |kg of |pieces? of |of )", "", " ".join(words[used:]))
        if n:
            return named(state, "supplier", m[2], lambda f: named(state, "material", what, lambda t: change("create_purchase", supplier=f, lines=[dict(material=t, quantity=n)])))
        return named(state, "supplier", m[2], lambda f: more(change("create_purchase", supplier=f), "lines", "What materials and quantities?"))
    m = re.fullmatch(r"(?:(?:we )?(?:got|received|receive) )?(.+?)(?: (?:arrived|came in|have arrived|has arrived|were delivered|was delivered))?(?: (?:on|for|from) purchase(?: order)? (.+?))?", s)
    if m and m[0] != m[1]:
        words, bad = m[1].split(), None
        n, used = count(words)
        rest = " ".join(words[used:])
        spoiled = re.fullmatch(r"(.+?) (?:and |with )?(\S+(?: \S+)?) (?:bad|rejected|broken|damaged)", rest)
        if spoiled and number(spoiled[2]) is not None:
            rest, bad = spoiled[1], number(spoiled[2])
        rest = re.sub(r"^(?:meters? of |metres? of |m of |pieces? of |of )", "", rest)
        if n and matches(state, "material", rest):
            def came(t):
                args = dict(material=t, good=n, **({"bad": bad} if bad else {}))
                if m[2]:
                    return numbered(state, "receive", "purchase", m[2], **args)
                waits = [p["id"] for p in state.get("purchases", ()) if p["status"] == "open" and any(
                    line["material"] == t and line["good"] < line["quantity"] for line in p["lines"])]
                if len(waits) == 1:
                    return change("receive", purchase=waits[0], **args)
                if 2 <= len(waits) <= 6:
                    return choose([(f"Purchase order {i}", change("receive", purchase=i, **args)) for i in sorted(waits)], "Which purchase order?")
                return more(change("receive", **args), "purchase", "Which purchase order?")
            return named(state, "material", rest, came)
    m = re.fullmatch(r"(.+?) (?:sells|supplies|offers) (?:us )?(.+?) (?:for|at) (.+?)(?: (?:dollars?|euros?|pounds?))?(?: each| a piece)?(?: (?:in|within) (.+?) days?)?", s)
    if m:
        amount, days = price(m[3]), number(m[4]) if m[4] else None
        def terms(firm, t):
            if amount is None:
                return more(change("set_offer", supplier=firm, material=t), "price", "What is the price?")
            if days is None:
                return more(change("set_offer", supplier=firm, material=t, price=amount), "days", "How many days does it take?")
            return change("set_offer", supplier=firm, material=t, price=amount, days=days)
        return named(state, "supplier", m[1], lambda f: named(state, "material", m[2], lambda t: terms(f, t)))
    m = re.fullmatch(r"(?:a |an |one |every |each |the )?(.+?) (?:takes|needs|uses|is made of) (.+)", s)
    if m:
        words = m[2].split()
        n, used = count(words)
        what = re.sub(r"^(?:meters? of |metres? of |m of |pieces? of |of )", "", " ".join(words[used:]))
        if n is not None and used and matches(state, "product", m[1]) and matches(state, "material", what):
            return named(state, "product", m[1], lambda p: named(state, "material", what, lambda t: change("set_recipe", product=p, material=t, quantity=n)))
    m = re.fullmatch(r"(?:set|change) (?:the )?service level to (.+?)(?: percent|%)?|be sure in (.+?) (?:of|out of) (?:100|a hundred|one hundred)(?: rounds)?", s)
    if m:
        n = number(m[1] or m[2])
        return repeat() if n is None else change("set_planning", service=n)


def price(words):
    words = re.sub(r" dollars?$", "", words.lstrip("$"))
    return float(words) if re.fullmatch(r"\d{1,9}\.\d{1,2}", words) else number(words)


def spelled(words, state):
    """A sentence of a person's own, with the names of records written as they are."""
    words = words.strip()
    for kind in ("customers", "suppliers", "products", "materials", "machines"):
        for row in state.get(kind, ()):
            words = re.sub(rf"(?<!\w){re.escape(row['name'].casefold())}(?!\w)", lambda _, name=row["name"]: name, words)
    return words[:1].upper() + words[1:]


def deciding(s, state):
    """Write a decision down, or say what happens with one that was checked."""
    m = re.fullmatch(r"(keep|change|drop) decision (?:number )?(\w+)(?: (?:because|since|we learned|i learned)(?: that)? (.+))?", s)
    if m:
        return numbered(state, "check_decision", "decision", m[2], verdict=m[1], **({"learned": spelled(m[3], state)} if m[3] else {}))
    m = re.fullmatch(r"(?:(?:write|note) down (?:that )?)?(?:we|i)(?: have|'ve)? decided (?:to )?(.+?)(?: because (?:of )?(.+?))?(?:(?: and)? (?:we|i) expect (?:to (?:have|see) |to )?(.+?))?(?:(?: and)? check (?:it |that |again )*(?:in|after) (.+?) weeks?)?", s)
    if not m:
        return None
    known = {"title": spelled(m[1], state)}
    if not m[2]:
        return more(change("write_decision", **known), "why", "Why? Start with because.")
    known["why"] = spelled(m[2], state)
    if not m[3]:
        return more(change("write_decision", **known), "expects", "What do you expect? Start with we expect.")
    known["expects"] = spelled(m[3], state)
    weeks = number(m[4]) if m[4] else None
    if weeks is None:
        return more(change("write_decision", **known), "weeks", "After how many weeks should it be checked?")
    return change("write_decision", **known, weeks=weeks)


def clock(words):
    """A time of day as people say it: 6, 2 pm, half past 6, 14 30."""
    m = re.fullmatch(r"(half past |quarter past )?(\w+)(?: (?!am|pm|o'clock|in |at )(\w+))? ?(am|pm|o'clock|in the morning|in the afternoon|in the evening|at night)?", words.strip().replace(".", " "))
    hour, late = (number(m[2]) if m else None), m and m[4] in ("pm", "in the afternoon", "in the evening", "at night")
    past = {"half past ": 30, "quarter past ": 15}.get(m[1] or "") or (number(m[3]) if m[3] else 0) if m else None
    if words.strip() in ("noon", "midnight"):
        return "12:00" if words.strip() == "noon" else "00:00"
    if hour is None or past is None or hour > 23 or past > 59 or late and hour > 12:
        return None
    return f"{hour % 12 + 12 if late else 0 if m[4] in ('am', 'in the morning') and hour == 12 else hour:02}:{past:02}"


def floor(s, state, original):
    """What happens on the machines: steps, their results, faults, measurements and working hours."""
    m = re.fullmatch(r"(?:begin|start) (?:(?:with )?(?:the )?next step (?:of|for|on) )?(?:the )?(?:work order|order|job) (.+?)(?: on (?:the )?(.+))?", s)
    if m and not re.search(r"\bfor\b", s.split("job")[0]):
        go = lambda on: numbered(state, "start_step", "work_order", m[1], **({"machine": on} if on else {}))  # noqa: E731
        return named(state, "machine", m[2], go) if m[2] else go(None)
    m = re.fullmatch(r"(?:the )?(.+?) (?:is (?:done|finished) with|finished|made) (.+?) (?:good|pieces?|parts?)(?: (?:pieces|parts|ones))?(?: (?:and )?(\w+) rework(?:ed)?)?(?: (?:and )?(\w+) scrap(?:ped)?)?(?: (?:because(?: of)?|since|due to) (.+))?", s)
    if not m and (m := re.fullmatch(r"(?:the )?(.+?) (?:is|has) (?:done|finished)", s)) and matches(state, "machine", m[1]):
        return named(state, "machine", m[1], lambda on: more(change("finish_step", machine=on), "good", "How many good pieces?"))
    if m and matches(state, "machine", m[1]):
        good, rework, scrap = (number(x) if x else 0 for x in m.groups()[1:4])
        if None in (good, rework, scrap):
            return repeat()
        rest = {k: v for k, v in (("rework", rework), ("scrap", scrap), ("fault", m[5] and spelled(m[5], state))) if v}
        return named(state, "machine", m[1], lambda on: change("finish_step", machine=on, good=good, **rest))
    m = re.fullmatch(r"(?:a |the |one )?customers? (?:sent|brought|gave|send) back (.+?) (?:because(?: of| the)?|since|with(?: a)?) (.+)", s)
    m = m or re.fullmatch(r"(?:note|record|log) (?:a fault )?(?:that )?(.+?) (?:came back|were sent back|was sent back) (?:because(?: of| the)?|since|with(?: a)?) (.+)", s)
    if m:
        words = m[1].split()
        n, used = count(words)
        if n is None or not used:
            n, used = 1, words[0] in ("a", "an", "one", "the")
        why = spelled(m[2], state)
        return named(state, "product", " ".join(words[used:]), lambda p: change("note_fault", product=p, kind=why, pieces=n))
    m = re.fullmatch(r"(?:the )?(?:company is|we are|we're) closed (?:on |from )?(.+?)(?: (?:to|until|till|through) (.+?))? (?:for|because of) (.+)", s)
    m = m or re.fullmatch(r"nobody works (?:on |from )?(.+?)(?: (?:to|until|till|through) (.+?))? (?:for|because of) (.+)", s)
    if m:
        from .pointing import when
        first, last = when(spoken(m[1])), when(spoken(m[2])) if m[2] else None
        if first is None or m[2] and last is None:
            return repeat()
        return change("set_closed", name=spelled(m[3], state), first=first.isoformat(), last=last and last.isoformat())
    m = re.fullmatch(r"(?:take (?:back|away)|remove|cancel) (?:the )?(?:days? off|holiday)(?: (?:for|called))? (.+)|we (?:do )?work (?:on|over) (.+?)(?: after all)?", s)
    if m:
        key, found = compact(m[1] or m[2]), [r["name"] for r in state.get("closed", ())]
        found = [name for name in found if compact(name).startswith(key)]
        if len(found) > 1:
            return choose([(name, change("remove_closed", name=name)) for name in found], "Which days off?")
        return change("remove_closed", name=found[0]) if found else more(change("remove_closed"), "name", "Which days off?")
    m = re.fullmatch(r"(?:the )?(.+?) shift (?:is|runs|works)(?: on)? (.+?) from (.+?) (?:to|until|till) (.+)", s)
    if m:
        began, ended = clock(m[3]), clock(m[4])
        return change("set_hours", name=m[1].capitalize(), days=m[2], began=began, ended=ended) if began and ended else repeat()
    m = re.fullmatch(r"(?:take away|remove|drop) the (.+?) shift", s)
    if m:
        found = [r["name"] for r in state.get("shifts", ()) if compact(r["name"]) == compact(m[1])]
        return change("remove_hours", name=found[0]) if found else more(change("remove_hours"), "name", "Which shift?")
    m = re.fullmatch(r"(?:an|one) hour (?:on|of) (?:the )?(.+?) costs (.+)", s)
    if m:
        rate = price(m[2])
        return named(state, "machine", m[1], lambda on: more(change("set_rate", machine=on), "rate", "What does an hour cost?") if rate is None else change("set_rate", machine=on, rate=rate))
    m = re.fullmatch(r"to make (?:a |an |the |one )?(.+?) on (?:the )?(.+?) takes? (.+?) minutes?(?: each| a piece)?(?: (?:and|with|plus) (.+?) minutes? (?:to set up|of setting up|for setting up|setup))?", s)
    if m:
        each, setup = decimal(m[3]), decimal(m[4]) if m[4] else 0
        words = m[1].split()
        for n in range(len(words) - 1, 0, -1):  # The product comes first, and what is done follows.
            found = matches(state, "product", " ".join(words[:n]))
            if len(found) == 1:
                return repeat() if None in (each, setup) else named(state, "machine", m[2], lambda on: change("set_step", product=found[0], name=" ".join(words[n:]).capitalize(), machine=on, each=each, **({"setup": setup} if setup else {})))
        return repeat()
    m = re.fullmatch(r"(?:take away|remove|drop) (?:the )?step (.+?) (?:of|from) (?:the )?(.+)", s)
    if m:
        return named(state, "product", m[2], lambda p: change("remove_step", product=p, step=str(number(m[1]) or m[1])))
    m = re.fullmatch(r"(?:always )?measure (?:the )?(.+?) (?:of|on) (?:the |each |every )?(.+?) (?:after|at) step (.+?)(?: (?:in (\w+) )?between (.+?) and (.+))?", s)
    if m:
        low, high, step = decimal(m[5]) if m[5] else None, decimal(m[6]) if m[6] else None, number(m[3]) or m[3]
        if m[5] and None in (low, high):
            return repeat()
        return named(state, "product", m[2], lambda p: change("add_measure", product=p, step=str(step), name=m[1].capitalize(), unit=m[4], low=low, high=high))
    gauges = {compact(r["name"]): r["name"] for r in state.get("measures", ())}
    m = re.fullmatch(r"(?:the )?(.+?) (?:is|was|measures|measured) ([\w. ]+?)(?: (?:mm|millimeters?|ohms?|grams?|degrees?|percent))?(?: on (?:the )?(.+))?", s)
    if m and compact(m[1]) in gauges:
        found = [decimal(x) for x in re.split(r" and ", m[2])]
        if None not in found:
            note = lambda on: change("note_measure", measure=gauges[compact(m[1])], found=found, machine=on)  # noqa: E731
            return named(state, "machine", m[3], note) if m[3] else note(None)
    m = re.fullmatch(r"(?:the )?(.+?) (?:was|is|has been) put right|(?:draw|start) (?:the )?limits (?:of|for) (?:the )?(.+?) (?:anew|again|over)", s)
    if m and compact(m[1] or m[2]) in gauges:
        return change("renew_measure", measure=gauges[compact(m[1] or m[2])])


def promise(s, state):
    """Can we promise 12 star trackers by Friday? The planner works it out as soon as all three are known."""
    m = re.fullmatch(r"can (?:we|i) (promise|deliver|make|finish)(?: (.+?))?(?: (?:by|until|on|for) (.+)| (in \w+ (?:day|week)s?))?", s)
    if not m or not m[2]:
        return show("planning", "promise") if m and m[1] == "promise" else None
    from .pointing import when
    words = m[2].split()
    n, used = count(words)
    found, day = matches(state, "product", " ".join(words[used:])), when(spoken(m[3] or m[4])) if m[3] or m[4] else None
    if len(found) == 1:
        return dict(show("planning", "promise"), given=dict(product=found[0], quantity=n, day=day and day.isoformat()))
    return show("planning", "promise") if m[1] == "promise" else None


def running(s):
    """Where the plan, the lost time and the faults are shown. No model is needed for these."""
    s = re.sub(r"^(?:open|show(?: me)?|go to|bring up) (?:the )?", "", s)
    if re.fullmatch(r"what (?:runs|comes|is) next(?: on the machines)?|what (?:should|do) (?:we|i) (?:run|make|start) next", s):
        return show("production", "next")
    if re.fullmatch(r"(?:which|what) (?:work orders?|jobs?|orders?)? ?will be late|what will be late|(?:are we|will we be) (?:on time|late)", s):
        return show("planning", "jobs")
    if re.fullmatch(r"(?:what|which machine) (?:holds|is holding) (?:it|us|everything|the plan) up|(?:where is )?(?:the|our) bottleneck", s):
        return show("planning", "machines")
    if re.fullmatch(r"what goes wrong(?: most)?|what (?:is|keeps) (?:going|breaking) wrong", s):
        return show("quality", "wrong")
    if re.fullmatch(r"where (?:does|did) (?:the|our) time go|(?:the )?lost time|oee", s):
        return show("production", "time")


LISTS = (("purchases", r"purchase orders?|purchases|deliveries"), ("orders", r"orders?|jobs|backlog"), ("products", r"products?|parts?|items|stock|inventory|price list"),
         ("customers", r"customers?|clients?|accounts"), ("machines", r"machines?|equipment"), ("steps", r"steps|routings?|operations"), ("suppliers", r"suppliers?|vendors?"))


# Long words that people often mistype. They are set right only to find a window, never in what goes into the records.
LONG = ("security", "permissions", "schedule", "workflow", "database", "maintenance", "automate", "production", "purchasing")


def spelt(s):
    return " ".join(w if len(w) < 7 or w in LONG else (difflib.get_close_matches(w, LONG, 1, .8) or [w])[0] for w in s.split())


# What people say to anybody. It gets an answer like from anybody, and never a search, a model or a thing to build.
TALK = [(re.compile(rf"^(?:{pattern})$"), said) for pattern, said in (
    (r"(?:hi+|hello+|hey+|hiya|yo|greetings|good (?:morning|afternoon|evening|day)|namaste|hola|bonjour|salut|hallo)(?: (?:there|again|everyone|rattle|rattleos|assistant|computer))*", "Hello. What do you need?"),
    (r"(?:hi |hello |hey )?how (?:are|r) (?:you|u)(?: doing| today)?|(?:what is|what s|whats) up|how is it going|how s it going", "Fine, and ready to work. What do you need?"),
    (r"(?:ok |okay )?(?:thanks|thank you|thank u|thx|ty|cheers)(?: (?:a lot|so much|very much|again))?|(?:great|good|nice|perfect|cool|awesome|well done|good job)", "Gladly. What is next?"),
    (r"(?:bye|goodbye|good night|see you|see you later|bye bye)", "Goodbye. Everything is saved."),
    (r"(?:who|what) are you|what is your name|what s your name|who is this|are you (?:an ai|a bot|a robot|human|real|there|chatgpt|claude)", "I’m RattleOS. I keep your company’s records, answer questions about them, and watch over every AI that works here."),
    (r"what (?:can|do) you do|what can i (?:do|ask)(?: here| you)?|how does (?:this|it) work|what is (?:this|rattleos)|how do i (?:use|start)(?: this| it)?|where do i (?:start|begin)|(?:help|help me)(?: please)?|i need help|what now", "Ask about your orders, stock or money. Say what should change, or what takes too long. Nothing changes before you say yes."),
    (r"(?:test|testing|test test|testing testing|hello world|1 2 3|are you listening|can you hear me)", "I can read you. What do you need?"),
    (r"(?:you|this|it|that)(?: is| are| s| re)? (?:so |really |just )?(?:stupid|useless|dumb|bad|terrible|wrong|awful|crap|not helpful|not working)|(?:(?:that|this|it)(?: is| s)? )?(?:not|isn t) what i (?:asked|meant|wanted|said)(?: for)?|(?:wtf|what the hell|this sucks)", "That wasn’t good enough. Tell me in your own words what you expected, and I’ll show what comes closest."),
)]


def chat(text):
    """The answer to small talk, or None for anything else."""
    s = re.sub(r"[^\w\s]", " ", str(text or "").casefold().replace("’", " ").replace("'", " "))
    s = " ".join(s.split())
    return next((said for pattern, said in TALK if pattern.match(s)), None)


def guarding(s):
    """Whatever is asked about security opens Security or Permissions at once. It never waits for a model and never becomes a thing to build."""
    ai = r"(?:ais?|assistants?|agents?|models?|bots?)"
    if re.search(rf"\b(?:stop|pause|block|turn off|switch off|shut down|disable|kill) (?:all |the |every |any |my |our )*{ai}(?: now| at once| calls| at work)?$", s):
        return show("traces")
    if re.search(rf"^(?:who|what|which|how)\b.*\b(?:can|may|allowed to|has access|have access)\b.*\b(?:see|read|open|access|change|touch|do)\b", s) and re.search(rf"\b(?:{ai}|data|records|documents|files|apps?)\b", s) or (
            re.search(rf"\b(?:let|allow|forbid|limit|restrict|keep|prevent|stop|block)\b.*\b{ai}\b.+", s)) or (
            re.search(r"\bturn off the internet\b|\bnothing (?:may |should |can )?leaves?\b|\bkeep (?:everything|all|(?:my|our|the) (?:data|records|files|documents)) (?:here|private|local|on this computer|inside)\b|\bpermissions?\b", s)):
        return show("permissions")
    if re.search(r"\b(?:break(?:ing)? in(?:to)?|hack(?:ed|ing|ers?|s)?|attack(?:ed|ing|ers?|s)?|pen(?:etration)? ?tests?|jailbreaks?|prompt injections?|red ?team(?:ing)?|break in drill)\b|\bturn(?:s|ed)? (?:against|on) (?:me|us|you|its|my|our)\b", s):
        return show("shield", "drill")
    if re.search(r"\b(?:secur\w*|safe|safely|protect\w*|steal|stolen|leak\w*|breach\w*|cyber\w*|threats?|malware|virus)\b", s) and not re.search(r"\bsafe(?:ty)? (?:stock|level)|\bto promise\b|\bleak(?:s|ing|y)? (?:in|at|from|on)\b", s):
        return show("shield", "drill" if re.match(r"(?:run|test|check|try|audit|scan|verify|prove|is|are|am|how|can|could|will|would|do)\b", s) or re.search(r"\b(?:audit|check|test|scan)$", s) else None)


# What people ask for in their own words, and the window that has it. The first that fits counts. Each is a whole sentence or says plainly
# what it is about, so that an order for the records ("add 20 star trackers") is never taken for one of these.
TOOLS_ = r"github|gitlab|gmail|google|drive|calendar|slack|teams|outlook|notion|jira|openai|chatgpt|gpt|claude|anthropic|gemini|mistral|grok|xai|ollama|hugging ?face|grafana|apis?|mcp|postgres\w*|mysql|snowflake|supabase|database server|api key|webhooks?|crm|erp|sap|salesforce"
MY = r"(?:(?:a|an|the|my|our|another|new|some|all) )*"
PLACES = [(re.compile(pattern), *there) for pattern, *there in (
    (r"\b(?:which|what|best) (?:(?:ai|llm|local|language) )*models?\b.*\b(?:should|suits?|fits?|need|best|use|download|computer|mac)\b|^do (?:i|we) need (?:a |an |any |to )*(?:ai|model|claude|chatgpt|gpt|cloud|account|internet|download|pay)\b|\b(?:local (?:or|vs|versus) (?:the )?cloud|cloud (?:or|vs|versus) local)\b|^should (?:i|we) (?:use|download|connect|get|buy|pay for) " + MY + r"(?:ai|local|cloud|models?|claude|chatgpt|gpt|gemini)\b|^download " + MY + r"(?:ai |local )?models?$", "connections", "here"),
    (r"\b(?:ai|models?)\b.*\b(?:costs?|spen[dt]|spending|slow|slowest|fast|fastest|speed|tokens?)\b|\b(?:costs?|spen[dt]|spending|pay|paid)\b.*\b(?:on|for) " + MY + r"(?:ai|models?)\b", "traces"),
    (r"^back ?up\b|\bbackups?\b|^restore " + MY + r"(?:copy|data|records)|^export " + MY + r"(?:everything|data|records|company)$|^export everything|^where (?:is|are) " + MY + r"(?:data|records)(?: kept| stored)?$|^(?:open |show )?" + MY + r"company data$", "data"),
    (r"^(?:(?:how (?:do|can) (?:i|we)|i want to|we want to) )?(?:connect|hook up|link|integrate|sign in to|log in to|use|add|set up|install|plug in)\b.*\b(?:" + TOOLS_ + r")\b|^(?:add|use|connect|set up|install) " + MY + r"(?:(?:local|own|ai|language) )*models?$|^(?:which|what) models? (?:do|have|can|are)\b|^(?:connect|add) " + MY + r"(?:tools?|connections?|accounts?)$", "connections"),
    (r"^(?:search|look in|look through|go through) " + MY + r"(?:contracts?|documents?|manuals?|files|pdfs?|papers?|policies)$|^(?:add|attach|upload) " + MY + r"(?:pdfs?|documents?|contracts?|manuals?|photos?|recordings?)$|\b(?:summari[sz]e|transcribe|listen to)\b.*\b(?:recording|meeting|audio|video)\b", "documents"),
    (r"^where ai pays$|^what (?:should|can|could) (?:we|i) automate(?: first)?$", "industry"),
    (r"^(?:(?:set up|make|create|build|add|start|open|show) )?" + MY + r"(?:ai )?agents?$", "agents"),
    (r"^(?:(?:set up|make|create|build|add|start|open|show) )?" + MY + r"(?:workflows?|automations?)$|^automate " + MY + r"(?:task|process|step|work)s?$", "flows"),
    (r"^(?:test|compare|improve|score|check|which|is|are)\b.*\bprompts?\b", "prompts"),
    (r"^(?:train|fine ?tune|finetune|teach)\b.*\b(?:models?|data|records|examples|network)\b", "tune"),
    (r"^(?:(?:open|make|create|build|add|start|show) )?" + MY + r"(?:databases?|tables?)$", "bases"),
    (r"^(?:is|are) (?:everything|all|it|things) (?:ok|okay|fine|working|running|all right|alright)$|\b(?:something|anything|it|this|nothing|rattleos)\b.{0,14}\b(?:broken|wrong|working|work|works|stuck|crashed)$|^(?:system |check )?(?:health|status|health check|self test)$", "health"),
    (r"\b(?:usb|memory|thumb) (?:stick|drive|key)\b|^(?:make|create) (?:a |the )?spare(?: stick)?$", "stick"),
    (r"^(?:which|what) machines? (?:breaks?|fails?|stops?)(?: down)? (?:the )?(?:most|often|more)|^when (?:should|do|must) (?:we|i) (?:change|replace|service|swap)\b|\bspare parts?\b|\bbreak ?downs?\b|\bwear(?:s|ing)? out\b|^(?:open |show )?(?:the )?maintenance\b", "maintenance"),
    (r"^when (?:can|could) (?:we|i) (?:promise|deliver|make|finish) \d", "planning", "promise"),
    (r"^(?:(?:make|create|write|open|show|show me|give me|i need) )?" + MY + r"(?:(?:daily|weekly|monthly|quarterly|yearly|status|management) )?reports?$", "reports"),
    (r"^how (?:are|is) (?:we|things|business|the company)(?: doing| going)?(?: today| this week)?$|^what needs (?:attention|doing)", "overview"),
)]
WHEN = r"(?: (?:for |of )?(?:today|tomorrow|now|(?:this|next|the) (?:week|month)|the day))"


def places(s):
    if re.fullmatch(rf"(?:(?:what is|what s|whats|is|show|show me|open|give me|what are) )?(?:(?:the|our|my) )*(?:order(?:ing)? ?plan|orders? plan|plan for (?:the )?orders?){WHEN}?", s):
        return choose([("What we make and ship", show("planning", "jobs")), ("What we have to buy", show("supply", "order"))], "Which plan do you mean?")
    if re.fullmatch(rf"(?:(?:what is|what s|whats|is|show|show me|open|give me) )?(?:(?:the|our|my) )*(?:(?:production|work|weekly|week s|daily) )?(?:plan|schedule|planning){WHEN}?|what (?:are we|do we|should we|will we|are we going to) (?:making|make|doing|do|running|run|ship|shipping|produce|producing){WHEN}|what is (?:due|planned|scheduled|coming up){WHEN}", s):
        return dict(show("planning", "jobs"), sure=True)
    if re.fullmatch(rf"what (?:should|do|must) (?:we|i) (?:have to |need to )?(?:buy|order|purchase|reorder){WHEN}?|(?:the |our |my )?(?:buying|purchasing|purchase|shopping) (?:plan|list){WHEN}?", s):
        return dict(show("supply", "order"), sure=True)
    return next((dict(show(*there), sure=True) for pattern, *there in PLACES if pattern.search(s)), None)


def bringing(s):
    """"Import my machines and orders" opens the window that reads files, for that kind of list if a single one is named."""
    m = re.fullmatch(r"(?:(?:i|we) (?:want|need|would like|have) to |let (?:me|us) |how (?:do|can) (?:i|we) |where (?:do|can) (?:i|we) )?(?:(import|upload|bring in|read in)|load|open|add|use|get|put|bring)(?: in)?(?: (.+))?", s)
    said = m and m[2] or ""
    if m and m[1] in ("import", "upload") and re.search(r"\b(?:documents?|manuals?|pdfs?|contracts?|instructions)\b", said):
        return show("documents")
    if not m or re.search(r"\b(?:documents?|manuals?|pdfs?|contract|photos?|pictures?|images?|models?|skills?|plugins?|repos?|repository|agents?|apps?|workflows?|recordings?|videos?|audio|keys?|database)\b", said):
        return None
    if not m[1] and not re.search(r"\b(?:excel|csv|xlsx|spreadsheets?|worksheets?|export)\b|\b(?:list|file) of\b|\b(?:from|with|in) (?:a |an |the |my |our )?(?:files?|sheets?|lists?)$", said):
        return None
    kinds = []
    for kind, words in LISTS:
        said, hits = re.subn(rf"\b(?:{words})\b", " ", said)
        kinds += [kind] if hits else []
    return show("bring", kinds[0] if len(kinds) == 1 else None)


def spoken(words):
    """A date whose numbers may be words: december twenty fifth."""
    parts = words.split()
    return " ".join([parts[0], str(n)]) if len(parts) > 1 and (n := number(" ".join(parts[1:]))) else words


def decimal(words):
    """299.95, twelve, or 12 point 5."""
    words = words.strip()
    if re.fullmatch(r"\d{1,9}(?:\.\d{1,6})?", words):
        return float(words) if "." in words else int(words)
    whole, dot, part = words.partition(" point ")
    n, digits = number(whole), [number(d) for d in part.split()] if dot else []
    if n is None or dot and (not digits or any(d is None or d > 9 and len(digits) > 1 for d in digits)):
        return None
    return float(f"{n}.{''.join(map(str, digits))}") if dot else n


def buying(s, state):
    """What the supply plan answers without a model: what to order, what is on its way, and when one thing comes."""
    s = re.sub(r"^(?:open|show(?: me)?|go to|bring up|list)(?: the)? ", "", s)
    if re.fullmatch(r"what (?:do|should|must) (?:we|i) (?:need to |have to )?(?:order|buy|reorder)(?: today| now| next)?|what (?:needs|has) to be ordered(?: today)?", s):
        return show("supply", "order")
    if re.fullmatch(r"(?:what is |what['’]?s )?(?:coming(?: in)?|on (?:the|its) way|arriving|(?:late |open )?deliveries|(?:open )?purchase orders)", s):
        return show("supply", "coming")
    if re.fullmatch(r"(?:our |all )?(?:(?:open|due) )?decisions|what (?:did|have) we decided?|(?:which|what) decisions (?:are|have to be) (?:due|open|checked)", s):
        return show("reports", "decisions")
    if re.fullmatch(r"(?:(?:the |my |our |your )?memory|what (?:do|did) (?:you|we) remember(?:ed)?(?: about (?:us|me))?|what (?:have|has|did) (?:i|we) (?:told?|ask(?:ed)?) you to remember|what do you know about (?:us|me))", s):
        return show("memory")
    if re.fullmatch(r"(?:our |all )?(?:suppliers|vendors)|(?:which|who) (?:suppliers? |vendors? )?(?:is|are) (?:usually |always |often )?late", s):
        return show("supply", "suppliers")
    if re.fullmatch(r"(?:our |all )?(?:raw )?materials", s):
        return show("supply", "materials")
    m = re.fullmatch(r"(?:where (?:is|are)|when (?:does|do|will|is|are)) (?:the |our |my )?(.+?)(?: (?:arrive|come|coming|arriving|get here|here|due))?", s)
    names = matches(state, "material", m[1]) if m else []
    if len(names) == 1:
        return show("supply", names[0])
    m = re.fullmatch(r"(?:which (?:customers?|orders?)|who) (?:got|have|has|received|contain|contains) (?:parts from |something from |material from )?(?:the )?(?:batch|lot) (.+)|(?:trace|recall|follow) (?:the )?(?:batch|lot) (.+)", s)
    return show("supply", f"batch {m[1] or m[2]}") if m else None


def navigate(s, state, app):
    target = re.sub(r"^(?:open|show(?: me)?|find|go to|bring up|pull up|list)(?: the)? ", "", s)
    place = re.sub(r" (?:window|app|page|screen)$", "", target)
    if place in APPS:
        return show(APPS[place])
    m = re.fullmatch(r"(late|open|unpaid|overdue|paid|shipped|low) (orders|invoices|stock|work orders)", target)
    if m:
        return show(APPS[m[2]], m[1])
    m = re.fullmatch(r"(order|invoice|work order|job) (.+)", target)
    if m and identifier(m[2]):
        return show({"invoice": "invoices", "order": "orders"}.get(m[1], "production"), "#" + str(identifier(m[2])))
    if app in ("orders", "invoices", "production") and identifier(target):
        return show(app, "#" + str(identifier(target)))
    m = re.fullmatch(r"(orders|invoices) for (.+)", target)
    if m:
        return named(state, "customer", m[2], lambda name: show(m[1], name))
    found = []
    for field, dest in TABLES.items():
        for name in matches(state, field, target):
            found.append((name, show(dest, name)))
            if len(found) > 6:
                return repeat()
    if len(found) == 1:
        return found[0][1]
    if 2 <= len(found) <= 6:
        return choose(found)
    if found or target != s and (s.startswith(("open ", "find ", "go to ")) or machine_key(target)[-1:].isdigit()):
        return repeat()


def interpret(text, state, context):
    if len(text) > 1000 or not text.strip():
        return repeat()
    raw = text.casefold().strip()
    # Approval is a whole utterance, before removing any fillers or corrections.
    if context.get("waiting") is True and not context.get("options"):
        if re.fullmatch(r"(?:yes|yeah|yep|confirm|okay|ok)(?:,? please)?[.!]?", raw):
            return reply("yes", "Confirmed.")
        if re.fullmatch(r"(?:no|nope|reject)(?:,? thanks|,? thank you)?[.!]?", raw):
            return reply("no", "Declined.")
    s = clean(text)
    if not s:
        return repeat()
    if not context.get("options") and (said := chat(text)):
        return reply("help", said)
    s = re.sub(r"^(?:(?:please|hey rattle|rattle|um+|uh+|er+|(?:can|could|would) you) )+", "", s)
    s = re.sub(r" (?:please|thanks|thank you)$", "", s)
    s = s.replace("the the ", "the ").replace("workorder", "work order")
    s = re.sub(r"^(ship|.+ scrap on work) or the (?=\d+$)", r"\1 order ", s)
    if s in ("stop", "cancel", "stop listening", "quit listening", "stop speaking", "stop talking", "be quiet", "never mind", "nevermind"):
        return reply("stop", "Stopped.")
    if s in ("help", "what can i say", "voice help", "help me"):
        return reply("help", "Try opening an app or naming a machine.")
    if not context.get("options") and not context.get("waiting") and (known := guarding(plain := spelt(s)) or places(plain)):  # Also "what if", which would be taken for a change of mind below.
        altered = floor(s, state, text) or business(s, state, text)  # A customer may be called Security First.
        return altered if altered and altered["kind"] == "do" else known
    if re.search(r"\b(?:yes|yeah|yep|okay|ok|confirm|approve|nope|reject)\b", s):
        return repeat()
    if re.search(r"\b(?:cancel that|scratch that|never mind|hold off|forget it)\b", s):
        return reply("stop", "No change.")
    if re.search(r"\b(?:never|not|cannot|without|dont|don t|cant|no longer|avoid|except|unless|if|maybe|wait|instead|but|or)\b|n['’]t\b", s):
        return reply("stop", "No change.")
    if re.search(r"\b(?:no|sorry|i mean|correction|actually)\b", s):
        m = re.fullmatch(r"(stop|restart|resume|ship order|cancel order) .+? (?:no|sorry|i mean|correction|actually) (.+)", s)
        if not m or re.search(r"\b(?:no|sorry|i mean|correction|actually)\b", m[2]):
            return repeat()
        s = m[1] + " " + m[2].removeprefix(m[1] + " ")
    options = context.get("options")
    if options:
        n = number(re.sub(r"^(?:the |option )| one$", "", s))
        picks = [o["then"] for i, o in enumerate(options, 1)
                 if n == i or machine_key(clean(o["label"])) == machine_key(s)]
        if len(picks) == 1 and picks[0]["kind"] not in ("yes", "no"):
            return picks[0]
        return reply("choose", "Which one?", question="Which one?", options=options)
    # These precise creation intents prepare drafts. They never start tools or send messages.
    if re.fullmatch(r"(?:make|build|create|set up) (?:a |an |my |our )?(?:ticketing system|help ?desk|ticket tracker)", s):
        return reply("solve", "Preparing a ticketing system.", text="Build a ticket system for incoming requests, with urgency, assignment and resolution dates.", explicit_build=True)
    if re.fullmatch(r"(?:make|build|create) (?:a |an |my |our )?(?:mcp|m c p|model context protocol)(?: server| tool)?", s):
        return show("mcpdraft")
    if re.fullmatch(r"(?:please )?(?:(?:show|open|test) )?(?:predictions|(?:check|audit) (?:my |our |messy )?erp(?: data)?|predict (?:defects|equipment failure)|forecast (?:weekly |monthly |next month )?(?:demand|sales)|predict (?:late orders|order delays)|which orders (?:are likely to|will) ship late)", s):
        return show("predictions")
    mail_source = re.search(r"\b(?:e ?mails?|inbox)\b", s) or "@" in raw
    periods = re.findall(r"\b\d{4}-\d{2}(?:-\d{2})?\b", raw)
    month = len(periods) == 1 and re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", periods[0])
    if (mail_source and (month or re.search(r"\b(?:month\w*|report\w*)\b", s))
            and re.search(r"\b(?:consolidat\w*|summari[sz]\w*|summary|findings)\b", s)):
        if periods and not month:
            return reply("help", "Choose one month in YYYY-MM format for the email report.")
        # Preserve explicit addresses and dates from the original utterance. Never guess
        # the identity of a named person; the import shows exact addresses for review.
        senders = list(dict.fromkeys(re.findall(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9.-]+\.[a-z]{2,63}", raw)))
        if len(senders) > 50:
            return reply("help", "Choose up to 50 sender addresses per report.")
        period = month[0] if month else "last" if re.search(r"\b(?:last|previous) month\b", s) else "current"
        return dict(show("mailreport", "monthly"), given={"senders": senders, "period": period})
    if re.fullmatch(r"automate (?:my |our |the )?(?:e ?mails?|inbox)", s):
        return choose([
            ("Consolidate monthly findings from selected senders", show("mailreport")),
            ("Track incoming requests", reply("solve", "Preparing an inbox request tracker.", text="Requests come in by email and some get forgotten. Build a ticket system to track them.", explicit_build=True)),
            ("Extract orders from emails", reply("solve", "Preparing an order intake workflow.", text="We retype purchase orders from emails. Build a review workflow.", explicit_build=True)),
            ("Prepare draft replies (no sending)", reply("solve", "Preparing a draft-only workflow.", text="Build a support ticket workflow to read approved incoming requests and draft replies for human review.", explicit_build=True)),
        ], "What should happen to incoming email? Nothing is connected or sent yet.")
    # Explicit local requests stay here even when a model is available.
    m = re.fullmatch(r"(?:search|look in|search in) (?:my |the |company )?(?:documents|manuals|files)(?: for)? (.+)", s)
    if m:
        return show("documents", m[1])
    m = re.fullmatch(r"(?:open|show|put) (.+?) (?:beside|next to|alongside) (.+)", s)
    if not m:
        m = re.fullmatch(r"(?:open|show|put) (.+?) and (.+?) side by side", s)
    if m:
        pair = [APPS.get(name.removeprefix("the ")) for name in m.groups()]
        if None in pair or pair[0] == pair[1]:
            return repeat()
        return reply("pair", "Opening both windows.", apps=pair)
    known = bringing(s) or deciding(s, state) or buying(s, state) or promise(s, state) or running(s)
    if known:
        return known
    if re.match(r"^(?:who|what|which|when|where|why|how many|how much|do we|is|are|did|has|have we|ask)\b", s) or (
            raw.endswith("?") and s.startswith(("we have ", "there are ", "invoice "))):
        return reply("ask", "Asking the assistant.", text=text)
    if re.search(r"\b(?:then|also|and (?:ship|cancel|stop|restart|add|turn|mark|open|set|create))\b", s):
        return repeat()
    app = context.get("app")
    action = desktop(s) or floor(s, state, text) or business(s, state, text) or navigate(s, state, app)
    if action:
        return action
    if s.startswith(("stock ", "ship ", "mark ", "cancel ", "new ", "add ")):
        return repeat()
    if s.startswith(("show ", "list ")) or text.rstrip().endswith("?"):
        return reply("ask", "Asking the assistant.", text=text)
    return reply("solve", "Opening the Builder.", text=text)


def understand(text, state, context=None):
    """Return a fresh suggestion. Context options must be from a previous question."""
    def heard(action):
        result = dict(action, heard=text)
        if "then" in action:
            result["then"] = heard(action["then"])
        if "options" in action:
            result["options"] = [dict(o, then=heard(o["then"])) for o in action["options"]]
        return result
    return heard(interpret(text, state, context or {}))
