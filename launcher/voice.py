"""One transcript in, one suggestion out. Only the desktop can approve a change."""

from datetime import date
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

    m = re.fullmatch(r"(?:we have|there are) (.+?) (?:left|in stock|on hand)", s)
    if m:
        words = m[1].split()
        n, used = count(words)
        product = " ".join(words[used:])
    else:
        m = re.fullmatch(r"(?:set |update )?(?:stock (?:of |for )?(.+?)|(.+?) stock) (?:to|is|at) (.+)", s)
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
APPS.update({"ai setup": "setup", "inventory": "stock", "products": "stock", "machines": "production",
             "work orders": "production", "dashboard": "overview", "supply chain": "supply", "supply": "supply", "purchasing": "supply", "proofs": "proof", "kernel": "proof", "rattle": "proof"})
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


def buying(s, state):
    """What the supply plan answers without a model: what to order, what is on its way, and when one thing comes."""
    s = re.sub(r"^(?:open|show(?: me)?|go to|bring up|list)(?: the)? ", "", s)
    if re.fullmatch(r"what (?:do|should|must) (?:we|i) (?:need to |have to )?(?:order|buy|reorder)(?: today| now| next)?|what (?:needs|has) to be ordered(?: today)?", s):
        return show("supply", "order")
    if re.fullmatch(r"(?:what is |what['’]?s )?(?:coming(?: in)?|on (?:the|its) way|arriving|(?:late |open )?deliveries|(?:open )?purchase orders)", s):
        return show("supply", "coming")
    if re.fullmatch(r"(?:our |all )?(?:(?:open|due) )?decisions|what (?:did|have) we decided?|(?:which|what) decisions (?:are|have to be) (?:due|open|checked)", s):
        return show("reports", "decisions")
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
    if target in APPS:
        return show(APPS[target])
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
    s = re.sub(r"^(?:(?:please|hey rattle|rattle|um+|uh+|er+|(?:can|could|would) you) )+", "", s)
    s = re.sub(r" (?:please|thanks|thank you)$", "", s)
    s = s.replace("the the ", "the ").replace("workorder", "work order")
    s = re.sub(r"^(ship|.+ scrap on work) or the (?=\d+$)", r"\1 order ", s)
    if s in ("stop", "cancel", "stop listening", "quit listening", "stop speaking", "stop talking", "be quiet", "never mind", "nevermind"):
        return reply("stop", "Stopped.")
    if s in ("help", "what can i say", "voice help", "help me"):
        return reply("help", "Try opening an app or naming a machine.")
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
    known = deciding(s, state) or buying(s, state)
    if known:
        return known
    if re.match(r"^(?:who|what|which|when|where|why|how many|how much|do we|is|are|did|has|have we|ask)\b", s) or (
            raw.endswith("?") and s.startswith(("we have ", "there are ", "invoice "))):
        return reply("ask", "Asking the assistant.", text=text)
    if re.search(r"\b(?:then|also|and (?:ship|cancel|stop|restart|add|turn|mark|open|set|create))\b", s):
        return repeat()
    app = context.get("app")
    action = desktop(s) or business(s, state, text) or navigate(s, state, app)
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
