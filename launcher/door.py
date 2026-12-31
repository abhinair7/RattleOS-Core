"""The front door for colleagues: a small server of its own, so that their browser can reach their Mellobell and nothing else.

The owner's page talks to another server at another address. Here there are seven requests and five files. A colleague comes in with a link that
works once, for fifteen minutes. The browser then holds a key, which is sent in a header and never as a cookie, since a cookie goes to every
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
from .people import People

HERE, PAGE = Path(__file__).parent, Path(__file__).parent / "page"
SCRIPT = "text/javascript"
FILES = {"/": (HERE / "person/person.html", "text/html; charset=utf-8"), "/person.js": (HERE / "person/person.js", SCRIPT), "/light.js": (PAGE / "light.js", SCRIPT), "/pace.js": (PAGE / "pace.js", SCRIPT), "/ears.js": (HERE / "ears.js", SCRIPT)}
ASKS = ("/in", "/start", "/settle", "/ask", "/do", "/voice", "/out")
SOON, DAYS, MOST, SMALL, SOUND = 900, 30 * 86400, 1000, 20_000, 1_000_000
HEADS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
         "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",
         "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}


def sign(key):
    return hashlib.sha256(str(key).encode()).hexdigest()


class Door:
    def __init__(self, desk):
        self.people, self.file, self.lock = People(desk), desk.profile / "passes.json", threading.RLock()
        self.links, self.server, self.port = {}, None, None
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
                raise PermissionError("This link was used before, or it is too old. Ask for a new one.")
            key = secrets.token_urlsafe(32)
            self.keep({**self.passes(), sign(key): {"person": ident, "seen": time.time()}})
            return key

    def who(self, key):
        """The person who holds this key, as long as the owner lets them in."""
        with self.lock:
            held = self.passes()
            one = held.get(sign(key)) if key else None
            if not one or not self.people.one(one["person"]):
                raise PermissionError("Please come in with your link.")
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
        if what == "open":
            return {"link": self.link(body.get("id"))}
        if what == "take":
            self.people.take(body.get("id"))
            self.out(lambda _, v: v["person"] == body.get("id"))
        elif what != "view":
            raise ValueError("I don’t know how to do that.")
        return {"people": self.people.view()}

    def answer(self, path, body, key):
        if path == "/in":
            return {"key": self.enter(body.get("code"))}
        ident = self.who(key)
        if path == "/start":
            return self.people.start(ident)
        if path == "/settle":
            return self.people.settle(ident)
        if path == "/ask":
            return self.people.ask(ident, body.get("text"))
        if path == "/do":
            return self.people.do(ident, body)
        if path == "/voice":
            return self.ears.hear(body)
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
        protocol_version, server_version, sys_version, timeout = "HTTP/1.1", "Mellobell", "", 30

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
                if self.path != "/in":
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
