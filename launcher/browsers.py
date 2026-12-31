"""Who may open the desktop: the browsers in which a person opened Rattle OS before, and a Rattle OS that is already running.

Each browser gets a lasting key of its own the first time, so its pages, tabs and bookmarks go on working after a restart and nobody has to
look for a link. The key is never sent again. Each start, Rattle OS first shows that it has it, and then the browser does, both with a number
that is used once and with the port in it. Only then the page gets a pass, which ends when this Rattle OS does. So a program that takes this
address while Rattle OS is closed is recognized, and what a page sends it opens nothing. A key counts only at the address where it was made,
so nobody can use the page of one address to get in at another. Security lists the browsers, and a person can sign any of them out.
"""

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

MOST, DAYS = 24, 90  # A browser that nobody used for this long is forgotten.
DAY = 86400
SOON, PASSES = 30, 400  # Seconds that a number which is used once lasts, and how many passes are out at most.
IDENT, SECRET = re.compile(r"[0-9a-f]{16}"), re.compile(r"[0-9a-f]{64}")


def shown(secret, side, port, mine, nonce):
    """What only somebody with the key can write. `side` is who writes it, so neither can hand the other's words back."""
    return hmac.new(bytes.fromhex(secret), f"{side} {port} {mine} {nonce}".encode(), hashlib.sha256).hexdigest()


def sign(link):
    """Which link a key was given for, without the link itself."""
    return hashlib.sha256(link.encode()).hexdigest()[:16]


def called(agent):
    """What a person calls this browser."""
    name = next((n for sign, n in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if sign in agent), "A browser")
    place = next((n for sign, n in (("iPhone", "iPhone"), ("Mac OS", "Mac"), ("Windows", "Windows"), ("Linux", "Linux")) if sign in agent), "")
    return f"{name} on {place}" if place else name


def write(file, held):
    """The whole file or nothing, for this person only."""
    file.parent.mkdir(parents=True, exist_ok=True)
    fresh = file.with_name(f".{file.name}.{secrets.token_hex(4)}")
    with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        json.dump(held, out)
    os.replace(fresh, file)


class Browsers:
    def __init__(self, root):
        self.file, self.lock, self.read, self.held = Path(root) / "browsers.json", threading.RLock(), None, []
        self.asked, self.passes = {}, {}  # Numbers that wait for an answer, and who holds a pass of this start.

    def load(self):
        """Another Rattle OS may have written it, so this looks whether the file is a new one."""
        try:
            facts = self.file.stat()
            stamp = facts.st_mtime_ns, facts.st_size, facts.st_ino
            if stamp != self.read:
                held = json.loads(self.file.read_text())
                self.held = [b for b in held if isinstance(b, dict) and IDENT.fullmatch(str(b.get("id"))) and SECRET.fullmatch(str(b.get("secret"))) and all(isinstance(b.get(k), (int, float)) for k in ("port", "since", "seen"))]
                self.read = stamp
        except (OSError, ValueError, TypeError):
            self.held, self.read = [], None  # Without the file nobody is known, which is the safe side.
        return [b for b in self.held if time.time() - b["seen"] < DAYS * DAY]

    def save(self, held):
        write(self.file, sorted(held, key=lambda b: -b["seen"])[:MOST])

    def named(self, ident):
        return next((b for b in self.load() if b["id"] == ident), None)

    def give(self, ident):
        """A pass for one page. It is kept nowhere but in memory, so it ends with this Rattle OS."""
        key = secrets.token_urlsafe(24)
        self.passes[hashlib.sha256(key.encode()).digest()] = ident
        while len(self.passes) > PASSES:
            self.passes.pop(next(iter(self.passes)))
        return key

    def holder(self, key):
        """The browser that holds this pass and is still signed in."""
        return self.named(self.passes.get(hashlib.sha256(key.encode()).digest())) if isinstance(key, str) and key else None

    def knows(self, key):
        with self.lock:
            found = self.holder(key)
            if found and time.time() - found["seen"] > DAY / 2:
                self.save([{**b, "seen": time.time()} if b is found else b for b in self.load()])
            return bool(found)

    def let(self, agent, port, link):
        """The lasting key of a browser that was opened with this start's own link, and its first pass."""
        with self.lock:
            now, new = time.time(), {"id": secrets.token_hex(8), "secret": secrets.token_hex(32)}
            self.save([{**new, "port": port, "link": sign(link), "name": called(agent), "since": now, "seen": now}, *self.load()])
            return {**new, "key": self.give(new["id"])}

    def hello(self, port, ident, mine):
        """Rattle OS shows first that it is the one that gave the key. Says nothing about a browser that it doesn't know."""
        with self.lock:
            found, now = self.named(ident) if isinstance(ident, str) else None, time.time()
            if not found or found["port"] != port or not isinstance(mine, str) or not re.fullmatch(r"[0-9a-f]{32}", mine):
                return None
            self.asked = {n: a for n, a in self.asked.items() if now - a[2] < SOON}
            while len(self.asked) >= 64:
                self.asked.pop(next(iter(self.asked)))
            nonce = secrets.token_hex(16)
            self.asked[nonce] = ident, mine, now
            return {"nonce": nonce, "proof": shown(found["secret"], "rattleos", port, mine, nonce)}

    def enter(self, port, ident, nonce, proof):
        """The browser's turn. Each number counts once, whatever comes with it."""
        with self.lock:
            asked = self.asked.pop(nonce, None) if isinstance(nonce, str) else None
            found = self.named(ident) if asked and asked[0] == ident and time.time() - asked[2] < SOON else None
            if not found or found["port"] != port or not isinstance(proof, str) or not hmac.compare_digest(proof.encode(), shown(found["secret"], "browser", port, asked[1], nonce).encode()):
                return None
            return {"key": self.give(ident)}

    def strange(self, link):
        """Another program left a script in a browser at this address. It may have read the link and what a page got since, so none of that
        counts. A key from before was only shown, never sent, and its browser gets in again by itself."""
        with self.lock:
            self.passes.clear()
            self.asked.clear()
            self.save([b for b in self.load() if b.get("link") != sign(link)])

    def view(self, key=""):
        with self.lock:
            own = self.holder(key)
            return [{"id": b["id"], "name": str(b.get("name", ""))[:60], "since": b["since"], "seen": b["seen"], "this": b is own} for b in sorted(self.load(), key=lambda b: -b["seen"])]

    def out(self, key, which):
        """Sign one browser out, or every one but the one that asks."""
        with self.lock:
            own = self.holder(key)
            self.save([b for b in self.load() if (b is own if which == "others" else b["id"] != which)])
            return self.view(key)


# One Rattle OS for one folder. A second start finds the first by this file, which only this person can read, and opens that one.

def alive(process):
    try:
        os.kill(process, 0)
        return True
    except OSError:
        return False


def noted(root):
    """Where a Rattle OS for this folder listens, its key and its process, from its file."""
    try:
        said = json.loads((Path(root) / "running.json").read_text())
        return int(said["port"]), str(said["key"]), int(said["process"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def ask(port, key, body=None):
    with build_opener(ProxyHandler({})).open(Request(f"http://127.0.0.1:{port}/api/browser", None if body is None else json.dumps(body).encode(), {"X-Token": key}), timeout=2) as answer:
        return json.load(answer)


def there(root):
    """The Rattle OS that already has this folder open. The key is only sent while that process lives."""
    found = noted(root)
    try:
        if not found or found[2] == os.getpid() or not alive(found[2]):
            return None
        ask(*found[:2])["browsers"]
        return found
    except (OSError, ValueError, KeyError, TypeError):
        return None


def window(port, key):
    """A key of its own for another window of the Mac app, from the Rattle OS that runs."""
    try:
        return ask(port, key, {"do": "window"})["key"]
    except HTTPError as error:
        if error.code != 400:
            raise
        return key  # One from before windows had their own.


def here(root, port, key):
    write(Path(root) / "running.json", {"port": port, "key": key, "process": os.getpid()})


def gone(root, key):
    file = Path(root) / "running.json"
    try:
        if json.loads(file.read_text())["key"] == key:
            file.unlink()
    except (OSError, ValueError, KeyError, TypeError):
        pass
