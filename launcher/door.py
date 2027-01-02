"""The front door for colleagues: a small server of its own, so that their browser can reach their Mello and nothing else.

The owner's page talks to another server at another address. Here there are eight requests and six files. A colleague says their name, and the
owner lets them in if both see the same number. Or the owner gives them a link that works once, for fifteen minutes. The browser then holds a key, which is sent in a header and never as a cookie, since a cookie goes to every
program on the same computer. Only a digest of the key is kept here. It listens on this computer only.
"""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import threading
import time

from .listening import Listening
from .people import People, offer, usual

HERE, PAGE = Path(__file__).parent, Path(__file__).parent / "page"
SCRIPT = "text/javascript"
FILES = {"/": (HERE / "person/person.html", "text/html; charset=utf-8"), "/person.js": (HERE / "person/person.js", SCRIPT), "/light.js": (PAGE / "light.js", SCRIPT), "/reply.js": (PAGE / "reply.js", SCRIPT), "/pace.js": (PAGE / "pace.js", SCRIPT), "/ears.js": (HERE / "ears.js", SCRIPT), "/call.js": (PAGE / "call.js", SCRIPT)}
ASKS = ("/in", "/knock", "/start", "/settle", "/ask", "/do", "/voice", "/call", "/out")
SOON, DAYS, MOST, SMALL, SOUND = 900, 30 * 86400, 1000, 20_000, 1_000_000
KNOCKS = 5  # Who may stand at the door at the same time.
HEADS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
         "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",
         "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}


def sign(key):
    return hashlib.sha256(str(key).encode()).hexdigest()


class Door:
    def __init__(self, desk):
        self.people, self.file, self.lock = People(desk), desk.profile / "passes.json", threading.RLock()
        self.links, self.knocks, self.server, self.port = {}, {}, None, None
        self.ears = Listening(lambda: {})  # It isn't told the company's names, since what it writes down goes to whoever spoke.

    def passes(self):
        try:
            return {k: v for k, v in json.loads(self.file.read_text()).items() if time.time() - v["seen"] < DAYS}
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return {}  # Without the file nobody is in, which is the safe side.

    def keep(self, held):
        self.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps(dict(sorted(held.items(), key=lambda x: -x[1]["seen"])[:MOST])))
        new.chmod(0o600)
        new.replace(self.file)

    def link(self, ident):
        """An address that lets this person in once. The part that counts stands after the #, which a browser never sends."""
        if not self.people.one(ident):
            raise ValueError("I don’t know this person yet.")
        self.open()
        code = secrets.token_urlsafe(24)
        with self.lock:
            self.links = {k: v for k, v in self.links.items() if v[1] > time.time() and v[0] != ident}
            self.links[sign(code)] = ident, time.time() + SOON
        return f"http://127.0.0.1:{self.port}/#{code}"

    def enter(self, code):
        with self.lock:
            ident, until = self.links.pop(sign(code), (None, 0))
            if not ident or until < time.time() or not self.people.one(ident):
                raise PermissionError("This link was used before, or it is too old.")
            return self.key(ident)

    def key(self, ident):
        key = secrets.token_urlsafe(32)
        self.keep({**self.passes(), sign(key): {"person": ident, "seen": time.time()}})
        return key

    def outside(self):
        """Who stands at the door now."""
        with self.lock:
            self.knocks = {k: v for k, v in self.knocks.items() if v["until"] > time.time()}
            return [v for v in self.knocks.values() if v["said"] is None]

    def knock(self, body):
        """Somebody without a link says their name, and waits for the owner's word. They learn nothing here, not even whether the name is known."""
        with self.lock:
            if not self.people.desk.file.is_file():
                raise ValueError("Nobody has set me up here yet.")
            waiting = self.outside()
            if ticket := body.get("wait"):
                one = self.knocks.get(sign(ticket))
                if one and one["said"] is None:
                    return {"waiting": True}
                self.knocks.pop(sign(ticket), None)
                if not one or not one["said"] or not self.people.one(one["said"]):
                    raise PermissionError("They didn’t let you in. Talk to them, then ask once more." if one else "Nobody answered. Ask once more when they are at their computer.")
                return {"key": self.key(one["said"])}
            name = " ".join(str(body.get("name") or "").split())[:80]
            if not re.search(r"[^\W\d_]", name):
                raise ValueError("What is your name?")
            if len(waiting) >= KNOCKS:
                raise ValueError("Several people are at the door already. Ask again in a few minutes.")
            ticket, taken = secrets.token_urlsafe(24), {v["number"] for v in waiting}
            number = next(n for n in iter(lambda: str(1000 + secrets.randbelow(9000)), None) if n not in taken)
            self.knocks[sign(ticket)] = {"id": secrets.token_hex(8), "name": name, "number": number, "until": time.time() + SOON, "said": None}
            return {"wait": ticket, "number": number}

    def let(self, body):
        """The owner's word to somebody at the door. Without `yes` it only says what they would see."""
        with self.lock:
            one = next((v for v in self.outside() if v["id"] == body.get("id")), None)
            if not one:
                raise ValueError("They aren’t at the door any more.")
            if body.get("yes") is False:
                one["said"] = ""
                return {}
            known, staff = self.people.called(one["name"])
            role = str(body.get("role") or (known or staff or {}).get("role") or "")
            if body.get("yes") is not True:
                said = {"say": f"{one['name']} has their own Mello already.", "more": "They see what they saw before."} if known and not body.get("role") else offer(one["name"], role, staff)
                return {"name": one["name"], "number": one["number"], "role": role, "say": said["say"], "more": said["more"], "ready": "act" in said or bool(known)}
            if str(body.get("number")).strip() != str(one["number"]):  # A yes alone could have been meant for something else.
                raise ValueError("That isn’t the number on their screen. Nobody was let in.")
            if not known or body.get("role"):
                if not usual(role):
                    raise ValueError(f"What does {one['name'].split()[0]} do here?")
                known = self.people.give({"name": one["name"], "role": role, "staff": staff and staff["id"]})
            one["said"] = known["id"]
            return {"name": known["name"]}

    def who(self, key):
        """The person who holds this key, as long as the owner lets them in."""
        with self.lock:
            held = self.passes()
            one = held.get(sign(key)) if key else None
            if not one or not self.people.one(one["person"]):
                raise PermissionError("I don’t know this browser yet.")
            if time.time() - one["seen"] > 86400:
                one["seen"] = time.time()
                self.keep(held)
            return one["person"]

    def out(self, gone):
        """End every key for which `gone` says so."""
        with self.lock:
            self.keep({k: v for k, v in self.passes().items() if not gone(k, v)})
        return {}

    def do(self, body):
        """What the owner does, from their own page."""
        what = body.get("do", "view")
        if what == "give":
            one = self.people.give(body)
            return {"id": one["id"], "name": one["name"], "link": self.link(one["id"])}
        if what == "rights":
            return self.people.rights.change(body)
        if what == "open":
            return {"link": self.link(body.get("id"))}
        if what == "take":
            self.people.take(body.get("id"))
            self.out(lambda _, v: v["person"] == body.get("id"))
        elif what == "let":
            return self.let(body)
        elif what != "view":
            raise ValueError("I don’t know how to do that.")
        return {"people": self.people.view()}

    def answer(self, path, body, key):
        if path == "/in":
            return {"key": self.enter(body.get("code"))}
        if path == "/knock":
            return self.knock(body)
        ident = self.who(key)
        if path == "/start":
            return self.people.start(ident)
        if path == "/settle":
            return self.people.settle(ident)
        if path == "/ask":
            return self.people.ask(ident, body.get("text"), tile=body.get("tile") is True)
        if path == "/do":
            return self.people.do(ident, body)
        if path == "/voice":
            return self.ears.hear(body)
        if path == "/call":
            return self.people.call(ident, body.get("text"))
        return self.out(lambda k, _: k == sign(key))

    def open(self, port=4181):
        with self.lock:
            if not self.server:
                try:
                    self.server = ThreadingHTTPServer(("127.0.0.1", port), handler(self))
                except OSError:
                    self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self))
                self.server.daemon_threads, self.port = True, self.server.server_address[1]
                threading.Thread(target=self.server.serve_forever, daemon=True).start()
            return self.port

    def close(self):
        self.ears.close()
        with self.lock:
            if self.server:
                self.server.shutdown()
                self.server.server_close()
                self.server = None


def handler(door):
    class Handler(BaseHTTPRequestHandler):
        protocol_version, server_version, sys_version, timeout = "HTTP/1.1", "Mello", "", 30

        def log_message(self, *_):
            pass  # Nobody's questions end up in a log.

        def reply(self, code, data, kind="application/json"):
            data = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(code)
            for name, value in {"Content-Type": kind, "Content-Length": str(len(data)), **HEADS}.items():
                self.send_header(name, value)
            if code >= 400:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(data)

        def ours(self):
            """The address has to be this one, so that no other page can lead a browser here under a name of its own."""
            return self.headers.get_all("Host") == [f"127.0.0.1:{door.port}"]

        def do_GET(self):
            if not self.ours() or self.path not in FILES:
                return self.reply(404, {"error": "Not found."})
            file, kind = FILES[self.path]
            self.reply(200, file.read_bytes(), kind)

        def do_POST(self):
            size, here = self.headers.get("Content-Length") or "", f"http://127.0.0.1:{door.port}"
            if not self.ours() or self.headers.get("Origin") != here or self.headers.get("Content-Type") != "application/json" or self.headers.get("Transfer-Encoding"):
                return self.reply(403, {"error": "Not allowed."})
            if self.path not in ASKS:
                return self.reply(404, {"error": "Not found."})
            if not re.fullmatch(r"\d{1,7}", size) or int(size) > (SOUND if self.path == "/voice" else SMALL):
                return self.reply(413, {"error": "That is too long."})
            key = self.headers.get("X-Key", "")
            try:
                if self.path not in ("/in", "/knock"):
                    door.who(key)  # Before anything that was sent is read.
                body = json.loads(self.rfile.read(int(size)))
                self.reply(200, door.answer(self.path, body if isinstance(body, dict) else {}, key))
            except PermissionError as error:
                self.reply(401, {"error": str(error)})
            except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
                self.reply(400, {"error": "That can’t be read."})
            except ValueError as error:
                self.reply(400, {"error": str(error)})
            except Exception:  # What went wrong may name what this person may not see.
                self.reply(500, {"error": "That didn’t work. Ask me again, or in other words."})
    return Handler
