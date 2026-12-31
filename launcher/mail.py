"""The owner's mailbox at Outlook, through Microsoft Graph: read, sorted by what needs them, and answered after a yes.

The emails stay at Microsoft. Here they are held in memory only, for as long as Mellobell runs, and nobody but the owner gets to them. What each one needs
is worked out in letters.py from the records. Nothing leaves without a press on Send under the very words that go out, and never the same answer twice.
"""

import hashlib
import json
import re
import threading
import time
from urllib.parse import quote, urlsplit
import webbrowser

from infra import fence, vault
from infra.web import Call, Failed

from . import entry, letters
from .colleagues import count
from .workbench import replace

# Mellobell's own registration at the maker. It isn't a secret, and it ships with the program. Until there is one, a company can use its own.
MAKERS = {"outlook": {"name": "Outlook", "client": "", "about": "Email of Microsoft 365 and Outlook.com", "graph": "https://graph.microsoft.com/v1.0", "issuer": "https://login.microsoftonline.com",
                      "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize", "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
                      "scopes": ["offline_access", "User.Read", "Mail.Read", "Mail.Send"]}}
NUMBER = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
EVERY, DAYS, MOST, PAGE, AGAIN = 300, 14, 300, 50, 7 * 86400  # Seconds between two looks, how far back, how many, and how long the same reminder rests.
FIELDS = "id,conversationId,subject,from,replyTo,receivedDateTime,body,internetMessageHeaders"
ASKED = re.compile(r"(?i)^(?:please )?(?:connect|sign (?:me )?in (?:to|with)|log (?:me )?in (?:to|with)|link|hook up)(?: (?:me )?(?:to|with))? (?:my |our |the )?(?:outlook|e-?mails?|mail ?box|inbox|mail|office 365|microsoft(?: 365)?|exchange)(?: account)?[.!]?$")
LIST = re.compile(r"(?i)^(?:(?:what(?:.s| is)(?: new)? in|(?:please )?(?:check|show(?: me)?|go through|read)) (?:my |the )?(?:e-?mails?|mail ?box|inbox|mail)|(?:which|what) e-?mails? need(?:s)? (?:me|an answer)|(?:do i have|any) (?:new )?(?:e-?mails?|mail)(?: that needs? me)?)[?.!]*$")


def asked(text):
    text = " ".join(str(text).split())
    base = {"id": "mail", "drawer": None, "rows": [], "how": "", "asks": []}
    if ASKED.match(text):
        return {**base, "say": "Outlook opens its own sign-in page.", "more": "You sign in there, and I never see your password. The emails stay with Microsoft, and I send nothing before you say so.", "mail": "connect"}
    return {**base, "say": "I’ll look.", "more": "", "mail": "list"} if LIST.match(text) else None


def letter(m):
    """One email of Microsoft Graph, as letters.py reads it."""
    who = lambda x: ((x or {}).get("emailAddress") or {})  # noqa: E731
    head = {}
    for x in m.get("internetMessageHeaders") or []:
        head.setdefault(str(x.get("name")).lower(), str(x.get("value")))
    body = m.get("body") or {}
    text = str(body.get("content") or "")
    proof = head.get("authentication-results", "").lower()
    back = next((who(x).get("address") for x in m.get("replyTo") or []), "") or ""
    return {"id": m["id"], "talk": m.get("conversationId") or m["id"], "subject": " ".join(str(m.get("subject") or "").split())[:200], "from": str(who(m.get("from")).get("address") or "").strip().lower(),
            "name": " ".join(str(who(m.get("from")).get("name") or "").split())[:80], "at": str(m.get("receivedDateTime") or ""), "text": (letters.plain(text) if body.get("contentType") == "html" else text)[:60_000],
            "back": back.strip().lower(), "list": "list-unsubscribe" in head, "proof": "failed" if re.search(r"\b(?:dmarc|compauth)=fail\b", proof) else ""}


class Mail:
    def __init__(self, desk):
        self.desk, self.file, self.lock = desk, desk.home / "mail.json", threading.Lock()
        self.stop, self.quit, self.show = threading.Event(), threading.Event(), webbrowser.open
        self.now, self.pass_, self.box, self.looked = None, None, {}, 0.0  # `box`: what needs the owner, by its number. It is never written to the disk.

    def load(self):
        try:
            held = json.loads(self.file.read_text())
            return held if held["maker"] in MAKERS and NUMBER.fullmatch(held["client"]) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def keep_(self, **new):
        held = {**(self.load() or {}), **new}
        replace(self.file, held)
        return held

    def view(self):
        held = self.load()
        out = {"makers": [{"id": k, "name": v["name"], "about": v["about"], "ready": bool(v["client"])} for k, v in MAKERS.items()], "now": self.now, "held": held and {k: held.get(k) for k in ("maker", "address", "last", "said")}}
        ranked = sorted(self.box.values(), key=lambda x: x["at"], reverse=True)
        ranked.sort(key=lambda x: letters.FIRST.get(x["kind"], 9))
        return {**out, "letters": [{k: x.get(k) for k in ("id", "kind", "say", "more", "from", "to", "name", "subject", "at", "reply")} | {"change": bool(x.get("change"))} for x in ranked]}

    def do(self, body):
        what = body.get("do", "view")
        if what == "start":
            return self.start(body)
        if what == "stop":
            self.quit.set()
        elif what == "look":
            self.look()
        elif what == "read":
            self.read(body.get("text"))
        elif what in ("send", "change", "entered", "aside"):
            return getattr(self, what)(self.one(body.get("id")), body)
        elif what == "forget":
            self.forget()
        elif what != "view":
            raise ValueError("Unknown action")
        return self.view()

    def one(self, ident):
        if not isinstance(ident, str) or ident not in self.box:
            raise ValueError("This email isn’t waiting any more.")
        return self.box[ident]

    # Signing in

    def start(self, body):
        maker = body.get("maker", "outlook")
        if maker not in MAKERS:
            raise ValueError("I don’t know this mail service.")
        client = str(body.get("client") or "").strip() or MAKERS[maker]["client"]
        if not client:
            raise ValueError("I’m not registered at Microsoft yet. If your company has a registration of its own, give me its application ID.")
        if not NUMBER.fullmatch(client):
            raise ValueError("That isn’t an application ID. It looks like 1b2c3d4e-0000-0000-0000-123456789abc.")
        self.desk.links.stays()  # Nothing is opened while nothing may leave this computer.
        with self.lock:
            self.quit.set()
            self.quit, self.now = threading.Event(), {"state": "open", "say": f"{MAKERS[maker]['name']}’s page is open in your browser. Sign in there."}
            threading.Thread(target=self.enter, args=(maker, client, self.now, self.quit), daemon=True).start()
        return self.view()

    def enter(self, maker, client, now, quit_):
        try:
            m = MAKERS[maker]
            at = {"authorize": m["authorize"], "token": m["token"], "issuer": m["issuer"], "said": False, "scopes": m["scopes"], "resource": None, "register": None, "home": "localhost"}
            _, got = entry.sign_in(m["graph"], self.show, client=client, stop=quit_, at=at)
            if not got["refresh"]:
                raise ValueError("Microsoft let you in for an hour only. I didn’t keep it.")
            now.update(state="look", say="You’re in. I’m reading what came in the last two weeks.")
            reference = f"{self.desk.links.tag}/mail/PASS"
            vault.put(reference, got["refresh"])
            self.pass_ = got
            self.keep_(maker=maker, client=client, key=reference, since=int(time.time()), address="", last=None, said="", done={}, sent={})
            me = self.ask("GET", "/me?$select=mail,userPrincipalName")
            self.keep_(address=str(me.get("mail") or me.get("userPrincipalName") or "").lower())
            self.look()
            now.update(state="in", say=f"{count(len(self.box), 'email needs', 'emails need')} you." if self.box else "I’m in. No email needs you just now.")
        except (OSError, ValueError, KeyError) as error:
            now.update(state="failed", say=str(error) if str(error) and not isinstance(error, KeyError) else "That didn’t work. Try it once more.")

    def ticket(self, held):
        """The pass for this hour. Microsoft gives a new one for the old, and nobody has to sign in again."""
        if not self.pass_ or (self.pass_["ends"] or 0) - time.time() < 120:
            got = entry.renew({"token": MAKERS[held["maker"]]["token"], "client": held["client"], "resource": None}, vault.get(held["key"]))
            if not got:
                raise ValueError("Outlook doesn’t answer just now.")
            if got["refresh"]:
                vault.put(held["key"], got["refresh"])
            self.pass_ = got
        return self.pass_["access"]

    def ask(self, method, path, body=None):
        held = self.load()
        if not held:
            raise ValueError("No mailbox is connected.")
        self.desk.links.stays()
        root = MAKERS[held["maker"]]["graph"]
        url = path if path.startswith(root + "/") else root + path if path.startswith("/") else None
        if not url:
            raise ValueError("Outlook sent me to another address. I stopped.")
        head = {"Accept": "application/json", "Authorization": f"Bearer {self.ticket(held)}", "Prefer": 'outlook.body-content-type="text"'}
        if body is not None:
            head["Content-Type"] = "application/json"
        try:
            with fence.way(urlsplit(url).hostname), Call(method, url, head, None if body is None else json.dumps(body).encode(), 30) as call:
                if call.status == 401:
                    self.pass_ = None
                    raise ValueError("Sign in to Outlook again.")
                if call.status == 403:
                    raise ValueError("Your company doesn’t allow this yet. Somebody in IT has to approve Mellobell once at Microsoft.")
                raw = call.check().read(50_000_000)
        except Failed as error:
            raise ValueError(str(error)) from None
        return json.loads(raw) if raw.strip() else {}

    # Reading

    def pages(self, path):
        out = []
        while path and len(out) < MOST:
            got = self.ask("GET", path)
            out += [m for m in got.get("value") or [] if isinstance(m, dict) and m.get("id")]
            path = got.get("@odata.nextLink")
        return out[:MOST]

    def look(self):
        """Read what came, and keep only what needs the owner."""
        with self.lock:
            held = self.load()
            if not held:
                return
            since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - DAYS * 86400))
            of = lambda folder, field, fields: f"/me/mailFolders/{folder}/messages?$filter={quote(f'{field} ge {since}')}&$orderby={quote(f'{field} desc')}&$top={PAGE}&$select={fields}"  # noqa: E731
            came = self.pages(of("inbox", "receivedDateTime", FIELDS))
            answered = {}
            for m in self.pages(of("sentitems", "sentDateTime", "id,conversationId,sentDateTime")):
                answered[m.get("conversationId")] = max(answered.get(m.get("conversationId"), ""), str(m.get("sentDateTime") or ""))
            book, box, talks = letters.Book(self.desk), {}, set()
            for m in sorted(map(letter, came), key=lambda x: x["at"], reverse=True):
                if m["talk"] in talks or not m["from"] or m["from"] == held.get("address") or answered.get(m["talk"], "") > m["at"] or self.key(m["id"]) in held.get("done", {}):
                    continue
                talks.add(m["talk"])  # Of one conversation only the last email counts.
                if need := letters.judge(book, m):
                    box[m["id"]] = {**{k: m[k] for k in ("id", "from", "name", "subject", "at")}, "to": m["from"], **need}
                    if self.key(m["id"]) in held.get("entered", {}):
                        box[m["id"]].pop("change", None)
            sent = {k: t for k, t in held.get("sent", {}).items() if time.time() - t < AGAIN}
            for x in letters.ours(book):
                if self.key(x["id"]) not in sent and self.key(x["id"]) not in held.get("done", {}):
                    box[x["id"]] = {"from": "", "name": "", "at": "", **x}
            self.box, self.looked = box, time.time()
            done = {k: t for k, t in held.get("done", {}).items() if time.time() - t < 60 * 86400}
            self.keep_(last=int(time.time()), said="", sent=sent, done=done, entered={k: t for k, t in held.get("entered", {}).items() if time.time() - t < 60 * 86400})

    def read(self, text):
        """An email that somebody pasted. It works without any sign-in, and the answer is copied and not sent."""
        text = str(text or "").strip()
        if not text or len(text) > 60_000:
            raise ValueError("Paste one email.")
        head = {m[1].lower(): m[2].strip() for m in re.finditer(r"(?im)^(from|subject):\s*(.+)$", text)}
        book, found = letters.Book(self.desk), re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", head.get("from") or text)
        by = next((r for name, r in book.contacts.items() if name in text.casefold()), None)
        address = next((a.lower() for a in found if a.lower() in book.by), found[0].lower() if found else by["email"].lower() if by else "")
        said = re.sub(r"(?im)^(?:from|to|cc|sent|date|subject):.*\n?", "", text).strip()
        m = {"id": f"pasted:{self.key(text)}", "talk": "", "subject": head.get("subject", "")[:200], "from": address, "name": re.sub(r"[<\"].*", "", head.get("from", "")).strip()[:80] or (by["contact"] if by else ""), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "text": said, "back": "", "list": False, "proof": ""}
        need = letters.judge(book, m) or {"kind": "new", "say": "This one needs nobody."}
        self.box = {**{k: x for k, x in self.box.items() if not k.startswith("pasted:")}, m["id"]: {**{k: m[k] for k in ("id", "from", "name", "subject", "at")}, "to": address, **need}}

    @staticmethod
    def key(ident):
        return hashlib.sha256(ident.encode()).hexdigest()[:20]

    # What the owner decides

    def aside(self, one, _body):
        if held := self.load():
            self.keep_(done={**held.get("done", {}), self.key(one["id"]): int(time.time())})
        self.box.pop(one["id"], None)
        return self.view()

    def change(self, one, _body):
        """What would be written into the records. It takes the usual yes under exactly what it says."""
        if not one.get("change"):
            raise ValueError("There is nothing to enter from this email.")
        return self.desk.do({"changes": [one["change"]]}, one["say"])

    def entered(self, one, _body):
        """It is in the records now, so nobody is asked to enter it again, also not tomorrow."""
        one.pop("change", None)
        if held := self.load():
            self.keep_(entered={**held.get("entered", {}), self.key(one["id"]): int(time.time())})
        return self.view()

    def send(self, one, body):
        """The words that the owner sees go out, to the address that they see."""
        text = body.get("text")
        if one["id"].startswith("pasted:"):
            raise ValueError("I only know this one because you pasted it. Copy the answer.")
        if one["kind"] == "risk":
            raise ValueError("I don’t answer this one. Call them instead.")
        if not isinstance(text, str) or not text.strip() or len(text) > 20_000:
            raise ValueError("Write what I should send.")
        if body.get("to") != one["to"]:
            raise ValueError("The address isn’t the one that you saw. I sent nothing.")
        with self.lock:
            if self.box.pop(one["id"], None) is None:  # Two quick presses send one email.
                raise ValueError("You’ve already answered this.")
        words, there = {"contentType": "Text", "content": text.strip()}, [{"emailAddress": {"address": one["to"]}}]
        try:
            if one["kind"] in ("remind", "nudge"):
                self.ask("POST", "/me/sendMail", {"message": {"subject": one["subject"], "body": words, "toRecipients": there}})
            else:
                self.ask("POST", f"/me/messages/{quote(one['id'], safe='')}/reply", {"message": {"body": words, "toRecipients": there}})
        except (OSError, ValueError) as error:
            self.box[one["id"]] = one
            raise ValueError(f"I’m not sure that it went out: {error} Look in your sent emails before you try again.") from None
        kind = "sent" if one["kind"] in ("remind", "nudge") else "done"
        self.keep_(**{kind: {**self.load().get(kind, {}), self.key(one["id"]): int(time.time())}})
        return {**self.view(), "done": f"Sent to {one['to']}."}

    def forget(self):
        self.quit.set()
        if held := self.load():
            vault.drop(held["key"])
            self.file.unlink()
        self.now, self.pass_, self.box = None, None, {}

    def keep(self):
        while not self.stop.wait(EVERY):
            try:
                self.look()
            except (OSError, ValueError) as error:  # It says so where the mailbox stands, and tries again.
                if self.load():
                    self.keep_(said=str(error)[:300])

    def close(self):
        self.quit.set()
        self.stop.set()
