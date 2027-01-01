"""Mello in Slack: somebody writes to it there as to a colleague, and gets the briefing there too.

It needs no address that others can reach. This computer looks for new messages itself, with the one key that the company's own Slack gives out for it. Only
the person who sent the code from Mello's page is answered, and only in that one conversation. Whoever else writes gets no answer and learns nothing. What is
asked and answered there goes through Slack, so `messenger.py` says less there.
"""

import html
import json
import re
import secrets
import threading
import time
from urllib.parse import quote, urlencode, urlsplit

from infra import fence, vault
from infra.web import Call, Failed

from . import messenger
from .panel import LETTERS
from .workbench import replace

PLACE = "https://slack.com"
SCOPES = ["chat:write", "files:write", "im:history", "im:read"]  # Its own conversations, and no channel.
MANIFEST = {"display_information": {"name": "Mello", "description": "Ask it about your work"},
            "features": {"bot_user": {"display_name": "Mello", "always_online": False}, "app_home": {"home_tab_enabled": False, "messages_tab_enabled": True, "messages_tab_read_only_enabled": False}},
            "oauth_config": {"scopes": {"bot": SCOPES}}}
LINK = "https://api.slack.com/apps?new_app=1&manifest_json=" + quote(json.dumps(MANIFEST, separators=(",", ":")), safe="")
KEY = re.compile(r"xoxb-[A-Za-z0-9-]{20,200}")
LASTS, WRONG = 900, 5  # Seconds that a code counts, and how many wrong ones may come.
QUICK, SLOW, IDLE = 2, 8, 300  # Seconds between two looks while somebody writes and otherwise, and after how long it's otherwise. Slack allows fifty a minute.
LONG = 3800  # Letters of one message.
ASKED = re.compile(r"(?i)^(?!(?:what|when|who|why|which|where|did|does)\b|.*\b(?:much|some|any|enough|the|more|no) slack\b)(?=(?:\S+\s*){1,12}$)(?:slack$|.*\b(?:(?:connect|link|add|set ?up|join|use|bring|open)\b.{0,30}\bslack|(?:talk|write|speak|chat|text|message|reach|work|you|mello|be)\b.{0,30}\b(?:in|on|from|through|via|over|to|with) (?:(?:our|my|your) )?slack)\b)")
LEAVE = re.compile(r"(?i)^(?:please |can you |could you )?(?:leave|disconnect|remove|unlink|forget|stop using|(?:sign|log) out of|turn off|get out of)\b.{0,24}\bslack$|^stop\b.{0,24}\bin slack$")
WHY = {"invalid_auth": "Slack doesn’t take this key any more. Connect it again.", "token_revoked": "The key was taken back in Slack. Connect it again.", "account_inactive": "Mello was removed from Slack. Connect it again.",
       "missing_scope": "This key may not read Mello’s own conversations. Create the app with the button here, so that it gets what it needs.", "not_authed": "Slack doesn’t take this key."}


class Slack:
    def __init__(self, desk):
        self.desk, self.file, self.lock, self.stop = desk, desk.home / "slack.json", threading.Lock(), threading.Event()
        self.code, self.talk, self.last, self.trouble, self.place, self.waiting = None, None, 0, "", PLACE, []

    def load(self):
        try:
            held = json.loads(self.file.read_text())
            return held if isinstance(held["key"], str) and isinstance(held["team"], str) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    # What the page shows and does
    def view(self):
        held, code = self.load(), self.code
        state = "off" if not held else "on" if held.get("person") else "wait"
        return {"state": state, "team": held and held["team"], "code": code[0] if state == "wait" and code and time.monotonic() < code[1] else None, "link": LINK, "keeper": vault.keeper(), "trouble": self.trouble}

    def do(self, body):
        what = body.get("do", "view")
        if what == "connect":
            self.connect(str(body.get("key") or "").strip())
        elif what == "code":
            self.fresh()
        elif what == "forget":
            with self.lock:
                if held := self.load():
                    vault.drop(held["key"])
                    self.file.unlink()
                self.code, self.talk, self.waiting = None, None, []
        elif what != "view":
            raise ValueError("Unknown action")
        return self.view()

    def connect(self, key):
        if key.startswith("xoxp-") or key.startswith("xapp-"):
            raise ValueError("That is another key. I need the Bot User OAuth Token, which begins with xoxb-.")
        if not KEY.fullmatch(key):
            raise ValueError("I need the key that begins with xoxb-.")
        if self.desk.bounds.sealed():
            raise ValueError("Nothing leaves this computer, as you decided. Change that in Permissions first.")
        said = self.call(key, "auth.test", {})
        self.call(key, "conversations.list", {"types": "im", "limit": 1})  # Whether it may read what is written to it.
        reference = f"{self.desk.links.tag}/slack/KEY"
        with self.lock:
            vault.put(reference, key)
            replace(self.file, {"key": reference, "team": str(said.get("team") or "Slack")[:80], "me": said.get("user_id"), "person": None, "channel": None, "seen": f"{time.time():.6f}"})
        self.fresh()

    def fresh(self):
        word = "".join(secrets.choice(LETTERS) for _ in range(8))
        self.code, self.trouble = [f"{word[:4]}-{word[4:]}", time.monotonic() + LASTS, WRONG], ""

    # What goes over the line
    def call(self, key, method, given, post=False):
        head = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
        url, body = f"{self.place}/api/{method}", None
        if post:
            head["Content-Type"], body = "application/json; charset=utf-8", json.dumps(given).encode()
        else:
            url += f"?{urlencode(given)}" if given else ""
        try:
            with fence.way(urlsplit(url).hostname), Call("POST" if post else "GET", url, head, body, 20) as call:
                if call.status == 429:
                    raise Wait(min(int(call.answer.getheader("Retry-After") or 30), 300))
                said = json.loads(call.check().read(5_000_000))
        except Failed as error:
            raise ValueError(str(error)) from None
        if not isinstance(said, dict) or said.get("ok") is not True:
            what = said.get("error") if isinstance(said, dict) else ""
            raise ValueError(WHY.get(what, f"Slack said no: {str(what)[:60].replace('_', ' ')}."))
        return said

    def send(self, key, channel, text):
        text = text.strip() or "I have nothing to say to that."
        for at in range(0, min(len(text), 4 * LONG), LONG):
            self.call(key, "chat.postMessage", {"channel": channel, "text": html.escape(text[at:at + LONG], quote=False), "mrkdwn": False, "unfurl_links": False, "unfurl_media": False}, True)

    def give(self, key, channel, paper):
        """A finished page, as a file in the conversation."""
        import base64
        data = base64.b64decode(paper["file"])
        to = self.call(key, "files.getUploadURLExternal", {"filename": paper["name"], "length": len(data)})
        host = urlsplit(to["upload_url"]).hostname or ""
        if not (host == urlsplit(self.place).hostname or host == "slack.com" or host.endswith(".slack.com")):
            raise ValueError("Slack named a place for the file that isn’t Slack. I sent nothing.")
        with fence.way(host), Call("POST", to["upload_url"], {"Content-Type": "application/octet-stream"}, data, 60) as call:
            call.check().read(100_000)
        self.call(key, "files.completeUploadExternal", {"files": [{"id": to["file_id"], "title": paper["name"]}], "channel_id": channel}, True)

    # What runs while Mello runs
    def keep(self):
        while not self.stop.wait(QUICK if self.code or time.monotonic() - self.last < IDLE else SLOW):
            try:
                self.look()
                self.trouble = ""
            except Wait as wait:
                self.stop.wait(wait.args[0])
            except (OSError, ValueError, KeyError, TypeError) as error:
                self.trouble = str(error)[:300]
                self.stop.wait(20)

    def look(self):
        """One look for new messages. Each is answered once, also if Mello is closed in the middle: what was seen is written down first."""
        held = self.load()
        if not held or self.desk.bounds.sealed() or self.desk.halted():
            return
        key = vault.get(held["key"])
        if not held.get("person"):
            return self.pair(held, key)
        for m in self.new(key, held["channel"], held["seen"]):
            held = {**held, "seen": m["ts"]}
            replace(self.file, held)
            if m.get("user") != held["person"] or m.get("bot_id") or m.get("subtype"):
                continue
            self.last, self.talk = time.monotonic(), self.talk or messenger.Talk(self.desk, files=True)
            out = self.talk.say(plain(m.get("text")))
            self.send(key, held["channel"], out["text"])
            if out.get("paper"):
                self.give(key, held["channel"], out["paper"])
        if time.time() - self.desk.seen > 60:  # Nobody has the page open, so what is due is told here.
            self.talk = self.talk or messenger.Talk(self.desk, files=True)
            self.waiting += self.talk.due()
            while self.waiting:  # What doesn't get through is sent with the next look.
                self.send(key, held["channel"], self.waiting[0])
                self.waiting.pop(0)

    def new(self, key, channel, since):
        said = self.call(key, "conversations.history", {"channel": channel, "oldest": since, "limit": 50})
        return sorted((m for m in said.get("messages") or [] if m.get("type") == "message" and float(m["ts"]) > float(since)), key=lambda m: float(m["ts"]))

    def pair(self, held, key):
        """Who writes the code is the one who sees Mello's page, and nobody else is ever answered."""
        if not self.code or time.monotonic() > self.code[1]:
            self.code = None
            return
        since = held["seen"]
        for im in (self.call(key, "conversations.list", {"types": "im", "limit": 200}).get("channels") or [])[:40]:
            for m in self.new(key, im["id"], since):
                if m.get("bot_id") or m.get("subtype") or not m.get("user"):
                    continue
                said = re.sub(r"[^A-Z0-9]", "", plain(m.get("text")).upper())
                if secrets.compare_digest(said.encode(), self.code[0].replace("-", "").encode()):
                    self.code, self.last = None, time.monotonic()
                    replace(self.file, {**held, "person": m["user"], "channel": im["id"], "seen": m["ts"]})
                    return self.send(key, im["id"], "Hello. From now on I’m here too. Ask me what you’d ask at your computer, such as “What needs me now?”")
                held = {**held, "seen": max(held["seen"], m["ts"], key=float)}
                replace(self.file, held)
                if len(said) == 8:
                    self.code[2] -= 1
                    if not self.code[2]:
                        self.code = None
                        return


class Wait(Exception):
    """Slack asks to wait for so many seconds."""


def plain(text):
    """What was written, without the marks that Slack puts around links and names."""
    return html.unescape(re.sub(r"<([^<>|]*)\|([^<>]*)>", r"\2", re.sub(r"<(?:mailto:|tel:)?([^<>|]*)>", r"\1", str(text or "")))).strip()


def asked(text):
    """"Connect Slack" opens the way in, and "Leave Slack" the way out."""
    line = " ".join(str(text).split()).rstrip("?!. ")
    what = "leave" if LEAVE.match(line) else ASKED.match(line) and True
    return {"say": "I can be in your Slack too.", "more": "", "rows": [], "how": "", "id": "slack", "drawer": None, "slack": what} if what else None
