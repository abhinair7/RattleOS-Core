"""An open model that does one thing better than Mello does alone, for an owner who wants it.

Nothing is downloaded before the owner says so, each file has to be the one that was tested, and the model runs in a cell without a
network. If it is slow or stops, Mello goes on without it. What the specialists need to run is kept once for all of them.
"""

import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request

from infra import cell, fence, install

PACKAGES = 205_000_000  # PyTorch and what else runs them, and uv, which brings them.
IDLE = 600
SHARED = threading.Lock()  # One at a time installs what they share, or takes it away.


class Stopped(Exception):
    pass


class Specialist:
    KEY = NAME = LICENCE = FROM = PROGRAM = ""
    FILES, MEMORY, ROOM = {}, 8 * 2**30, 2 * 10**9
    ALSO = {}  # Systems beside a Mac with Apple silicon that it was tried on, and the memory it needs there.

    def __init__(self, tools):
        self.tools, self.place = Path(tools), Path(tools) / "specialists" / self.KEY
        self.lock, self.turn = threading.Lock(), threading.Lock()  # The state, and one question at a time.
        self.state, self.why, self.done, self.halt = None, "", 0, False
        self.child = self.room = self.clock = None
        self.ready = self.starting = False

    # Getting it
    def here(self):
        mark = self.place / "tested"
        return mark.is_file() and mark.read_text() == self.sum() and install.installed(self.tools, "models")

    @classmethod
    def sum(cls):
        return hashlib.sha256(json.dumps(cls.FILES).encode()).hexdigest()

    @classmethod
    def fits(cls):
        """Why this computer can't run it, or nothing."""
        system = install.system()
        need = cls.MEMORY if system == "darwin_arm64" else cls.ALSO.get(system)
        if not need:
            return "This needs a Mac with Apple silicon."
        if cell.kind() is None:  # Without a cell the model could reach the network.
            return "This needs bubblewrap, which keeps the model away from the network. Install it, then try again."
        if os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") < need:
            return f"This needs a computer with {need // 2**30} GB of memory or more."
        return ""

    def view(self):
        with self.lock:
            state = self.state or ("here" if self.here() else "none")
            return {"state": state, "why": self.why or ("" if state == "here" else self.fits()), "can": not self.fits(), "name": self.NAME, "licence": self.LICENCE, "done": self.done,
                    "size": sum(size for size, _ in self.FILES.values()) + (0 if install.installed(self.tools, "models") else PACKAGES)}

    def do(self, body):
        what = body.get("do")
        if what == "get":
            self.get()
        elif what == "stop":
            self.halt = True
        elif what == "remove":
            self.remove()
        elif what != "view":
            raise ValueError("That isn't something to do here.")
        return self.view()

    def get(self):
        if why := self.fits():
            raise ValueError(why)
        self.place.mkdir(mode=0o700, parents=True, exist_ok=True)
        if shutil.disk_usage(self.place).free < self.ROOM:
            raise ValueError(f"This needs {self.ROOM // 10**9} GB of free space on the disk. Free some, then try again.")
        with self.lock:
            if self.state == "getting" or self.here():
                return
            self.state, self.why, self.done, self.halt = "getting", "", 0, False
        threading.Thread(target=self.bring, daemon=True).start()

    def bring(self):
        state, why = None, ""
        try:
            for name, (size, digest) in self.FILES.items():
                self.fetch(name, size, digest)
            with SHARED:
                install.install(self.tools, "models")
            if self.halt:
                raise Stopped
            (self.place / "tested").write_text(self.sum())
        except Stopped:
            pass
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            state, why = "failed", str(error) if isinstance(error, RuntimeError) else "The download stopped. Try again, and it goes on where it was."
        with self.lock:
            self.state, self.why = state, why
        if state is None and self.here():
            self.warm()

    def fetch(self, name, size, digest):
        whole, part = self.place / name, self.place / f"{name}.part"
        if whole.is_file() and whole.stat().st_size == size:  # Checked when it came.
            self.done += size
            return
        have = part.stat().st_size if part.is_file() else 0
        if have > size:
            part.unlink()
            have = 0
        if have < size:
            ask = urllib.request.Request(self.FROM + name, headers={"Range": f"bytes={have}-"} if have else {})
            with fence.way("huggingface.co", "hf.co"), urllib.request.urlopen(ask, timeout=60) as answer:  # hf.co is where it keeps large files.
                have = have if answer.status == 206 else 0
                self.done += have
                with open(part, "ab" if have else "wb") as file:
                    while block := answer.read(1 << 20):
                        if self.halt:
                            raise Stopped
                        have += len(block)
                        if have > size:
                            break
                        file.write(block)
                        self.done += len(block)
        else:
            self.done += have
        with open(part, "rb") as file:
            told = hashlib.sha256()
            while block := file.read(1 << 22):
                told.update(block)
        if part.stat().st_size < size:
            raise OSError("It ended early.")
        if told.hexdigest() != digest:
            part.unlink()
            raise RuntimeError(f"The download of {self.NAME} isn’t the file that was tested, so I threw it away.")
        part.rename(whole)

    def remove(self):
        with self.lock:
            if self.state == "getting":
                raise ValueError("Stop the download first.")
            self.state, self.why = None, ""
        self.close()
        with SHARED:
            shutil.rmtree(self.place, ignore_errors=True)
            if not any(self.place.parent.glob("*")):  # The last one takes along what they shared.
                shutil.rmtree(self.tools / "models", ignore_errors=True)

    # Using it
    def warm(self):
        """It will be needed in a moment, and takes some seconds to wake up. It gives its memory back when nobody has asked for ten minutes."""
        with self.lock:
            if self.clock:
                self.clock.cancel()
            self.clock = threading.Timer(IDLE, self.rest)
            self.clock.daemon = True
            self.clock.start()
            if self.starting or self.child and self.child.poll() is None or self.state or not self.here():
                return
            self.starting, self.ready = True, False
        threading.Thread(target=self.wake, daemon=True).start()

    def wake(self):
        child = None
        try:
            self.room = tempfile.mkdtemp(prefix="rattleos-model-")
            held = {"net": False, "read": [str(self.place), str(self.tools / "models"), str(Path(self.PROGRAM).parent)], "write": []}
            words = cell.wrap(held, [str(install.program(self.tools, "models")), "-I", str(self.PROGRAM), str(self.place)], self.room)
            child = self.child = subprocess.Popen(words, cwd=self.room, env={"PATH": "/usr/bin:/bin", "HOME": self.room, "TMPDIR": self.room, "LANG": "en_US.UTF-8", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"},
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.starter = threading.current_thread()
            self.ready = self.line(60).get("ready") is True
        except (OSError, ValueError):
            self.end()
        finally:
            self.starting = False
        if child:
            child.wait()  # On Linux the cell ends when the thread that started it does, so this one stays as long as the model.

    def wait(self, seconds):
        """Waits while it wakes up, and says whether it did."""
        until = time.monotonic() + seconds
        while self.starting and time.monotonic() < until:
            time.sleep(.05)
        return self.ready

    def line(self, seconds):
        child, until, said = self.child, time.monotonic() + seconds, bytearray()
        while not said.endswith(b"\n"):
            left = until - time.monotonic()
            if left <= 0 or not select.select([child.stdout], [], [], left)[0]:
                raise ValueError("It took too long.")
            more = os.read(child.stdout.fileno(), 1 << 20)
            if not more or len(said) > 50_000_000:
                raise ValueError("It stopped.")
            said += more
        return json.loads(said)

    def ask(self, head, body, seconds):
        """What it answers, or None. `head` is a small JSON object, and `body` the bytes that it is about."""
        if not self.ready or not self.turn.acquire(timeout=1):
            return None
        try:
            self.child.stdin.write(json.dumps({**head, "size": len(body)}).encode() + b"\n" + bytes(body))
            self.child.stdin.flush()
            said = self.line(seconds)
            return said if isinstance(said, dict) else None
        except (OSError, ValueError, AttributeError):
            self.end()
            return None
        finally:
            self.turn.release()

    def end(self):
        self.ready = False
        child, self.child, room, self.room = self.child, None, self.room, None
        if child:
            child.kill()
            child.wait()
            child.stdin.close()
            child.stdout.close()
        if room:
            shutil.rmtree(room, ignore_errors=True)

    def rest(self):
        with self.turn:
            self.end()

    def close(self):
        self.halt = True
        if self.clock:
            self.clock.cancel()
        self.rest()
