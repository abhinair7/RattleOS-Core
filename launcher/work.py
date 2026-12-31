"""A colleague's work, done and not only answered: what they say is prepared, shown to them, and carried out after their yes.

Seeing something isn't the right to change it. The owner gives both. The Rattle kernel is asked about the exact operation twice: when it is
prepared, and again at the yes, since the right may be gone by then. The records refuse on their own if something else changed in between.
"""

from datetime import date, datetime, timedelta
import json
import re
import secrets
import time

from apps import business
from . import known, office, talk as letters, voice
from .listening import understand
from .pointing import when

# What each operation changes, and after it what else it shows. Whatever isn't here is done by the owner only.
WORK = {
    "stop_machine": ("machine",), "restart_machine": ("machine",), "create_work_order": ("job", "product", "machine"), "report_output": ("job", "product", "machine"),
    "start_step": ("job", "product", "machine"), "finish_step": ("job", "product", "machine"), "note_fault": ("job", "product"), "create_order": ("order", "customer", "product"),
    "ship_order": ("order", "customer", "product"), "cancel_order": ("order", "customer", "product"), "add_customer": ("customer",), "update_customer": ("customer",), "set_stock": ("product",),
    "set_reorder": ("product",), "count_material": ("material",), "set_level": ("material",), "create_purchase": ("purchase", "supplier", "material"), "receive": ("purchase", "supplier", "material"),
    "cancel_purchase": ("purchase", "supplier", "material"), "add_supplier": ("supplier",), "set_offer": ("supplier", "material"), "create_invoice": ("invoice", "order", "customer", "product"),
    "mark_paid": ("invoice", "order", "customer", "product"),
}
HANDS = {"machine": "record machine stops", "job": "create work orders", "order": "ship orders", "customer": "update customers", "product": "correct stock counts", "material": "correct material counts",
         "purchase": "place purchase orders", "supplier": "update suppliers", "invoice": "write invoices"}
ASKS = {"quantity": "How many?", "due": "When is it due?", "reason": "Why did it stop?", "good": "How many are good?", "stock": "What is the new count?", "lines": "What, and how many?"}
YES = re.compile(r"(?i)^(?:yes|yeah|yep|ok(?:ay)?|sure|confirm|do it|go ahead|please do)(?:,? (?:please|do it|go ahead))?[.!]?$")
NO = re.compile(r"(?i)^(?:no|nope|don['’]t|stop|cancel|never ?mind|not now|leave it)(?:,? (?:thanks|thank you|please))?[.!]?$")
BACK = re.compile(r"(?i)^(?:please )?(?:undo|take (?:that|it) back|reverse)(?: (?:that|it|this|the last one))?[.!]?$")
MANY = re.compile(r"(?i)^(?:please )?(ship|mark)(?: out)? (?:the )?(?:order|invoice)s (\d[\d, and]*?)(?: as paid)?[.!]?$")
LETTER = re.compile(r"(?i)^(?:please |can you |could you )?(?:write|draft|prepare|send)\b[^?]*\breminder\b(?: (?:to|for))?(.*?)[?.!]?$")
DID = re.compile(r"(?i)^what (?:did|has|have) (.+?) (?:do|done|changed?)(?: (today|yesterday|this week|so far))?\??$")
OPEN = 300  # Seconds that something waits for a yes.


class Seen(dict):
    """The records as the part that understands a sentence gets them: only the lists that this person may see, and each one read when it is needed."""

    def __init__(self, read, lists):
        self.read, self.lists = read, lists

    def __missing__(self, name):
        self[name] = self.read(name) if name in self.lists else []
        return self[name]

    def get(self, name, other=None):
        return self[name]


class Work:
    def __init__(self, people):
        self.people, self.desk, self.file = people, people.desk, people.desk.home / "done.jsonl"

    def allowed(self, person, may, names):
        """What the kernel says to these exact operations now."""
        wanted = [n for n in names if n in WORK and WORK[n][0] in person.get("does", ()) and set(WORK[n]) <= may]
        return all(v == 1 for v in self.desk.policy.decide({"person": list(names)}, {"person": wanted})["person"].values())

    def hear(self, person, may, text, talk):
        """What a sentence would do. None if it isn't work, so that it is answered instead."""
        held, talk.held = talk.held, None  # A yes is only ever for what was said last.
        if YES.match(text):
            return self.decide(person, may, talk, held, True) if held else said("Nothing is waiting for your yes.")
        if NO.match(text) and (held or talk.open):
            talk.open = None
            return said("Then I leave it as it is.")
        if len(text) > 400 or "\n" in text or "\t" in text:
            return None
        if BACK.match(text):
            return self.back(person, may, talk)
        if m := LETTER.match(text):
            if not {"invoice", "customer"} <= may:
                raise self.people.held
            return letters.reminder(self.desk, m[1])
        if m := MANY.match(text):
            name, field = ("ship_order", "order") if m[1].lower() == "ship" else ("mark_paid", "invoice")
            return self.prepare(person, may, talk, [(name, {field: int(n)}) for n in dict.fromkeys(re.findall(r"\d+", m[2]))][:20], text)
        seen, was, talk.open = Seen(self.people.reader(may), {k for k, kind in self.people.lists.items() if kind in may}), talk.open, None
        meant = understand(text, seen, {})
        if was and not text.endswith("?") and meant["kind"] != "do" and (a := self.fill(person, may, talk, was, text, seen)):
            return a
        return self.meant(person, may, talk, meant, text)

    def meant(self, person, may, talk, m, text):
        then = m if m["kind"] == "do" else m.get("then") or {}
        if m["kind"] == "choose":
            options = [(o["label"], o["then"]) for o in m["options"] if o["then"].get("kind") in ("do", "more")]
            first = options and (options[0][1].get("then") or options[0][1])
            if not options or first.get("name") not in business.OPERATIONS:
                return None
            if a := self.closed(person, may, [first["name"]]):
                return a
            talk.open = {"options": options, "heard": text}
            return {**said(m["question"]), "asks": [label for label, _ in options]}
        if then.get("kind") != "do" or not business.OPERATIONS.get(then["name"], (0, False))[1]:
            return None
        if m["kind"] == "do":
            return self.prepare(person, may, talk, [(then["name"], then["arguments"])], text)
        return self.closed(person, may, [then["name"]]) or self.wants(talk, then["name"], then["arguments"], m["field"], m["question"], text)

    def wants(self, talk, name, arguments, field, question, heard, again=False):
        talk.open = {"name": name, "arguments": arguments, "field": field, "question": question, "heard": heard, "again": again}
        return said(f"I didn’t get that. {question}" if again else question)

    def fill(self, person, may, talk, was, text, seen):
        """The answer to what was asked back, which completes the work."""
        if "options" in was:
            plain = voice.clean(text)
            fits = [a for label, a in was["options"] if voice.clean(label) == plain] or [a for label, a in was["options"] if plain and plain in voice.clean(label)]
            return self.meant(person, may, talk, fits[0], was["heard"]) if len(fits) == 1 else None
        name, field, value = was["name"], was["field"], None
        fields, needed = business.OPERATIONS[name][4:]
        if field in ("machine", "product", "customer", "supplier", "material"):
            names = voice.matches(seen, field, re.sub(r"(?i)^(?:on|for|from|the|it['’]s|at) ", "", text))
            if len(names) > 1:
                talk.open = {"options": [(n, {"kind": "do", "name": name, "arguments": {**was["arguments"], field: n}}) for n in names[:6]], "heard": was["heard"]}
                return {**said(was["question"]), "asks": names[:6]}
            value = names[0] if names else None
        elif field == "due":
            value = (day := when(re.sub(r"(?i)^(?:by|on|until) ", "", text))) and day.isoformat()
        elif fields.get(field, {}).get("type") == "integer":
            value = voice.number(voice.clean(text)) or next((int(n) for n in re.findall(r"\d+", text)), None)
        elif field in fields and fields[field].get("type") == "string":
            value = text[:200]
        if value is None:
            m = understand(f"{was['heard'].rstrip('.!')}, {text}", seen, {})
            if m["kind"] == "do" or m["kind"] == "more" and m.get("field") != field:
                return self.meant(person, may, talk, m, was["heard"])
            return None if was["again"] else self.wants(talk, name, was["arguments"], field, was["question"], was["heard"], True)
        arguments = {**was["arguments"], field: value}
        missing = next((f for f in needed if f not in arguments), None)
        if missing:
            return self.wants(talk, name, arguments, missing, ASKS.get(missing, f"Which {missing.replace('_', ' ')}?"), was["heard"])
        return self.prepare(person, may, talk, [(name, arguments)], was["heard"])

    def closed(self, person, may, names):
        """Why this person may not do it, or None. What they may not even see gets the same refusal as a question about it."""
        if self.allowed(person, may, names):
            return None
        if not all(set(WORK.get(n, ("",))) <= may for n in names):
            raise self.people.held
        return {**said("I can show you that, but it isn’t yours to change.", "Whoever let you in can open it for you."), "refused": True}

    def prepare(self, person, may, talk, changes, heard, rights=None):
        """Try it, take it back again, and show exactly what would be done. Nothing is changed here."""
        rights = rights or [name for name, _ in changes]
        if a := self.closed(person, may, rights):
            return a
        try:
            tried = business.propose_all(self.desk.file, changes)
        except business.Refused as error:
            return said(str(error))
        final = next((f for name, exact, *_ in tried if (f := business.final(name, exact))), None)
        label = business.operation(changes[0][0])[2]
        talk.held = {"id": secrets.token_hex(16), "changes": [(name, exact, seal) for name, exact, _, seal, _ in tried], "until": time.monotonic() + OPEN, "heard": heard, "rights": rights}
        return {**said(f"Shall I {label[0].lower()}{label[1:]}?" if len(changes) == 1 else f"Shall I do these {len(changes)} together?", final or "I can take it back afterwards."),
                "rows": [r for _, _, shown, *_ in tried for r in (shown if len(tried) == 1 else [[shown[0][1], shown[1][1] if len(shown) > 1 else ""]])], "act": {"id": talk.held["id"], "label": "Yes, do it"}}

    def decide(self, person, may, talk, held, yes):
        if not yes:
            return said("Then I leave it as it is.")
        if time.monotonic() >= held["until"]:
            return said("That waited too long, so I did nothing. Tell me again.")
        if "run" in held:
            return held["run"]()
        if a := self.closed(person, may, held["rights"]):
            return a
        try:
            results = business.run_all(self.desk.file, held["changes"])
        except business.Refused as error:
            return said(str(error))
        self.note(person, results, held["heard"])
        talk.done = [(r["change"], name) for r, (name, *_) in zip(results, held["changes"]) if "change" in r and name not in business.STAYS_DONE and name != "take_back"]
        things = self.people.start(person["id"])["things"]
        return {**said(" ".join(r["done"] for r in results[:4]) + (f" And {len(results) - 4} more." if len(results) > 4 else ""), f"Next I would {things[0]['text'][:1].lower()}{things[0]['text'][1:]}." if things else "Nothing else needs you right now."),
                "done": True, "things": things}

    def pressed(self, person, may, talk, body):
        """The button. It is good for what it was shown with, and only once."""
        with self.desk.lock:
            held, talk.held = talk.held, None
        if not held or body.get("id") != held["id"]:
            raise ValueError("That was already done or decided. Tell me again if you still want it.")
        return self.decide(person, may, talk, held, body.get("yes") is True)

    def back(self, person, may, talk):
        if not talk.done:
            return said("I have nothing of yours to take back.", "I can only take back the last thing I did for you, and an invoice or a purchase order stays as it was written.")
        done = talk.done
        a = self.prepare(person, may, talk, [("take_back", {"change": c}) for c, _ in reversed(done)], "Take it back", [n for _, n in done])
        return {**a, "say": "Shall I take it back?", "more": ""} if "act" in a else a

    def offer(self, person, may, need):
        """What Mellobell can do itself about something that needs somebody: the button, and the sentence that it stands for."""
        kind = need["kind"]
        if kind == "stopped" and self.allowed(person, may, ["restart_machine"]):
            return {"label": "It runs again", "text": f"{need['machine']} is running again"}
        if kind == "ship" and self.allowed(person, may, ["ship_order"]):
            some = need["orders"][:20]
            return {"label": "Ship them" if len(some) > 1 else "Ship it", "text": f"Ship order {some[0]}" if len(some) == 1 else f"Ship orders {known.listed(some) if len(some) < 7 else ', '.join(map(str, some))}"}
        if kind == "owed" and {"invoice", "customer"} <= may:
            return {"label": "Write the reminder", "text": f"Write a reminder to {need['customer']}"}
        return None

    # Who did what

    def note(self, person, results, heard):
        """Who said yes to it. The log of the records keeps what was changed, and this keeps for whom."""
        with self.desk.lock:
            new = not self.file.exists()
            with self.file.open("a") as f:
                for r in results:
                    f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "person": person["id"], "name": person["name"], "change": r.get("change"), "did": r["done"], "heard": heard[:200]}, ensure_ascii=False) + "\n")
            if new:
                self.file.chmod(0o600)
            self.desk.heard.update({r["change"]: f"{person['name']}: {heard[:200]}" for r in results if "change" in r})

    def did(self, text):
        """"What did Ana do today?", for whoever runs the company."""
        m = DID.match(" ".join(str(text).split()))
        if not m or not self.file.exists():
            return None
        lines, whom, today = [json.loads(x) for x in self.file.read_text().splitlines() if x.strip()], m[1].casefold().removeprefix("the "), date.today()
        everybody = whom in ("everybody", "everyone", "the team", "my team", "people", "colleagues")
        mine = [x for x in lines if everybody or whom in (x["name"].casefold(), x["name"].split()[0].casefold())]
        if not mine and not any(whom in (p["name"].casefold(), p["name"].split()[0].casefold()) for p in self.people.load()):
            return None
        first = {"today": today, "yesterday": today - timedelta(1), "this week": today - timedelta(today.weekday())}.get((m[2] or "").lower())
        mine = [x for x in mine if not first or (x["at"][:10] == first.isoformat() if m[2].lower() == "yesterday" else x["at"][:10] >= first.isoformat())]
        who = "Together they" if everybody else mine[0]["name"].split()[0] if mine else m[1]
        return {**said(f"{who} had me do {known.count(len(mine), 'thing')}{' ' + m[2].lower() if m[2] else ''}." if mine else f"{who} had me do nothing{' ' + m[2].lower() if m[2] else ''}."),
                "rows": [((f"{x['name'].split()[0]}, " if everybody else "") + (x["at"][11:16] if x["at"][:10] == today.isoformat() else known.near(x["at"][:10])), x["did"]) for x in mine[-12:][::-1]], "how": "Each of these was done after their yes.", "id": "did", "drawer": None}


def said(say, more=""):
    return {"say": say, "more": more, "rows": [], "how": ""}
