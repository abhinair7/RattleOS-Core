"""Who may open the desktop: the browsers in which a person opened RattleOS before, and a RattleOS that is already running.

Each browser gets a lasting key of its own the first time, so its pages, tabs and bookmarks go on working after a restart and nobody has to
look for a link. Only a fingerprint of each key is kept here. Security lists the browsers, and a person can sign any of them out.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.request import ProxyHandler, Request, build_opener

MOST, DAYS = 24, 90  # A browser that nobody used for this long is forgotten.
DAY = 86400


def fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()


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

    def load(self):
        """Another RattleOS may have written it, so this looks whether the file is a new one."""
        try:
            facts = self.file.stat()
            stamp = facts.st_mtime_ns, facts.st_size, facts.st_ino
            if stamp != self.read:
                held = json.loads(self.file.read_text())
                self.held = [b for b in held if isinstance(b, dict) and re.fullmatch(r"[0-9a-f]{64}", str(b.get("mark"))) and all(isinstance(b.get(k), (int, float)) for k in ("since", "seen"))]
                self.read = stamp
        except (OSError, ValueError, TypeError):
            self.held, self.read = [], None  # Without the file nobody is known, which is the safe side.
        return [b for b in self.held if time.time() - b["seen"] < DAYS * DAY]

    def save(self, held):
        write(self.file, sorted(held, key=lambda b: -b["seen"])[:MOST])

    def find(self, key):
        if not isinstance(key, str) or not key:
            return None
        mark = fingerprint(key)
        return next((b for b in self.load() if secrets.compare_digest(b["mark"], mark)), None)

    def knows(self, key):
        with self.lock:
            found = self.find(key)
            if found and time.time() - found["seen"] > DAY / 2:
                self.save([{**b, "seen": time.time()} if b is found else b for b in self.load()])
            return bool(found)

    def let(self, agent, had=""):
        """The lasting key of a browser that was opened with this start's own link. One that has a key keeps it."""
        with self.lock:
            if isinstance(had, str) and self.find(had):
                return had
            key, now = secrets.token_urlsafe(24), time.time()
            self.save([{"mark": fingerprint(key), "name": called(agent), "since": now, "seen": now}, *self.load()])
            return key

    def view(self, key=""):
        with self.lock:
            own = self.find(key)
            return [{"id": b["mark"][:16], "name": str(b.get("name", ""))[:60], "since": b["since"], "seen": b["seen"], "this": b is own} for b in sorted(self.load(), key=lambda b: -b["seen"])]

    def out(self, key, which):
        """Sign one browser out, or every one but the one that asks."""
        with self.lock:
            own = self.find(key)
            self.save([b for b in self.load() if (b is own if which == "others" else b["mark"][:16] != which)])
            return self.view(key)


# One RattleOS for one folder. A second start finds the first by this file, which only this person can read, and opens that one.

def alive(process):
    try:
        os.kill(process, 0)
        return True
    except OSError:
        return False


def there(root):
    """The RattleOS that already has this folder open: where it listens, its key and its process. The key is only sent while that process lives."""
    try:
        said = json.loads((Path(root) / "running.json").read_text())
        port, key, process = int(said["port"]), str(said["key"]), int(said["process"])
        if process == os.getpid() or not alive(process):
            return None
        with build_opener(ProxyHandler({})).open(Request(f"http://127.0.0.1:{port}/api/browser", headers={"X-Token": key}), timeout=2) as answer:
            json.load(answer)["browsers"]
        return port, key, process
    except (OSError, ValueError, KeyError, TypeError):
        return None


def here(root, port, key):
    write(Path(root) / "running.json", {"port": port, "key": key, "process": os.getpid()})


def gone(root, key):
    file = Path(root) / "running.json"
    try:
        if json.loads(file.read_text())["key"] == key:
            file.unlink()
    except (OSError, ValueError, KeyError, TypeError):
        pass
