"""Better hearing, for an owner who wants it: an open speech model that runs on this Mac and nowhere else.

Apple's words show while somebody speaks. When they have finished, this model writes the final text, and the company's own names are
put right. On 96 recordings of computer voices it got 3 words of 100 wrong in a quiet room and 5 in a loud office, where Apple's got
7 and 18. Nothing is downloaded before the owner says so, each file has to be the one that was tested, and the model runs in a cell
without a network. If it is slow or stops, Apple's words stand.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from infra import cell, fence, install

NAME, LICENCE = "Cohere Transcribe 2 Nano", "Apache 2.0"
FROM = "https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/resolve/d99838e261282b5198596c33d7a106ca66230ff0/"
FILES = {  # Its size, and what its bytes have to add up to.
    "config.json": (1936, "257e3681520efc671c34dc065cb04efdb93cb0688ace7654ea2662e5ee506d95"),
    "generation_config.json": (250, "66f1c7bee7c16a0ec29b660a9c178693aa3aebc527b5b49491eae5485f947bf4"),
    "processor_config.json": (1187, "c6b8badb39b4621af0348edf9c2fca088ff178d8b6e664933c5023ced493b773"),
    "special_tokens_map.json": (4086, "d385b32b139031cd70ae6d5010b6ad47803e4e5e672418a8e2a10353eddb09bf"),
    "tokenizer.json": (1816684, "e1d0e811976d86979b8d4320d26b52c626b45588b1d9bb39846613bdb054fee5"),
    "tokenizer_config.json": (4238, "9acb489676f6933e83f121cb0974d1f055b283dca5b7bf7c99cc647c7942abc3"),
    "chat_template.jinja": (1921, "54a355aeca36937a3152140f93316847497717c68bdcbd534ec0db154812746c"),
    "model.safetensors": (912147414, "4b59b6cec716eb988ac7e2e519293d42c5ddd6c615f58914849508f6d2bedc14"),
}
SIZE = sum(size for size, _ in FILES.values())
PACKAGES = 190_000_000  # PyTorch and what else runs it, and uv, which brings them.
SPEAKS = {"ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"}
MEMORY, ROOM, IDLE = 16 * 2**30, 4 * 10**9, 600
FINAL = Path(__file__).resolve().parents[1] / "infra/voice/final.py"
TOLD = {"id": "hearing", "drawer": None, "rows": [], "how": "", "asks": []}
ASKED = re.compile(r"(?i)(?:please )?(?:(?:can|could|would) you )?(?:hear(?: me)? better|listen better|improve (?:your|the) (?:hearing|listening|speech recognition)|(?:use|get|install|download|switch to|turn on) (?:a |the )?(?:better|best) (?:hearing|listening|ears|speech (?:model|recognition)|voice (?:model|recognition)))(?: please)?[.!?]*"
                   r"|(?:why )?(?:do(?:n.t| not)|did(?:n.t| not)|can(?:.t|not)|never) you (?:hear|understand) me(?: (?:well|right|properly|correctly))?[.!?]*|you (?:do(?:n.t| not)|did(?:n.t| not)|can(?:.t|not)|never|keep) (?:hear|mishear|mishearing)(?:ing)?(?: me)?(?: (?:well|right|properly|correctly))?[.!?]*|you misheard(?: me)?(?: again)?[.!?]*"
                   r"|(?:please )?(?:can you |could you )?(?:use|get|install|download|switch to) (?:open ?ai.s )?whisper(?: (?:for|to) .{1,30})?[.!?]*|(?:turn off|remove|delete) (?:the )?better (?:hearing|ears)[.!?]*")


def asked(text):
    return {**TOLD, "say": "I’ll show you.", "more": "", "hearing": "view"} if ASKED.fullmatch(" ".join(str(text).split())) else None


class Stopped(Exception):
    pass


class Better:
    def __init__(self, tools):
        self.tools, self.place = Path(tools), Path(tools) / "ears"
        self.model = self.place / "model"
        self.lock, self.turn = threading.Lock(), threading.Lock()  # The state, and the one recording at a time.
        self.state, self.why, self.done, self.halt = None, "", 0, False
        self.child = self.room = self.clock = None
        self.ready = self.starting = False

    # Getting it
    def here(self):
        mark = self.model / "tested"
        return install.installed(self.tools, "ears") and mark.is_file() and mark.read_text() == self.sum()

    @staticmethod
    def sum():
        return hashlib.sha256(json.dumps(FILES).encode()).hexdigest()

    @staticmethod
    def fits():
        """Why this computer can't run it, or nothing."""
        if install.system() != "darwin_arm64":
            return "This needs a Mac with Apple silicon."
        if os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") < MEMORY:
            return "This needs a Mac with 16 GB of memory or more."
        return ""

    def view(self):
        with self.lock:
            state = self.state or ("here" if self.here() else "none")
            return {"state": state, "why": self.why or ("" if state == "here" else self.fits()), "can": not self.fits(), "name": NAME, "licence": LICENCE,
                    "done": self.done, "size": SIZE + PACKAGES}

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
        self.tools.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.tools).free < ROOM:
            raise ValueError("This needs 4 GB of free space on the disk. Free some, then try again.")
        with self.lock:
            if self.state == "getting" or self.here():
                return
            self.state, self.why, self.done, self.halt = "getting", "", 0, False
        threading.Thread(target=self.bring, daemon=True).start()

    def bring(self):
        try:
            kept = self.tools / "ears-model"  # Beside it, since installing the packages empties the folder.
            kept.mkdir(mode=0o700, exist_ok=True)
            for name, (size, digest) in FILES.items():
                self.fetch(kept, name, size, digest)
            if not install.installed(self.tools, "ears"):
                shutil.rmtree(self.model, ignore_errors=True)
                install.install(self.tools, "ears")
            if self.halt:
                raise Stopped
            shutil.rmtree(self.model, ignore_errors=True)
            kept.rename(self.model)
            (self.model / "tested").write_text(self.sum())
            state, why = None, ""
        except Stopped:
            state, why = None, ""
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            state, why = "failed", str(error) if isinstance(error, RuntimeError) else "The download stopped. Try again, and it goes on where it was."
        with self.lock:
            self.state, self.why = state, why
        if state is None and self.here():
            self.warm()

    def fetch(self, folder, name, size, digest):
        whole, part = folder / name, folder / f"{name}.part"
        if whole.is_file() and whole.stat().st_size == size:  # Checked when it came.
            self.done += size
            return
        have = part.stat().st_size if part.is_file() else 0
        if have > size:
            part.unlink()
            have = 0
        if have < size:
            ask = urllib.request.Request(FROM + name, headers={"Range": f"bytes={have}-"} if have else {})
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
            raise RuntimeError(f"The download of {NAME} isn’t the file that was tested, so I threw it away.")
        part.rename(whole)

    def remove(self):
        with self.lock:
            if self.state == "getting":
                raise ValueError("Stop the download first.")
            self.state, self.why = None, ""
        self.close()
        shutil.rmtree(self.place, ignore_errors=True)
        shutil.rmtree(self.tools / "ears-model", ignore_errors=True)

    # Using it
    def warm(self):
        """Somebody begins to speak. It takes two seconds to wake up, which is less than most sentences."""
        with self.lock:
            if self.clock:
                self.clock.cancel()
            self.clock = threading.Timer(IDLE, self.rest)  # It gives its memory back when nobody has spoken for ten minutes.
            self.clock.daemon = True
            self.clock.start()
            if self.starting or self.child and self.child.poll() is None or self.state or not self.here():
                return
            self.starting, self.ready = True, False
        threading.Thread(target=self.wake, daemon=True).start()

    def wake(self):
        try:
            self.room = tempfile.mkdtemp(prefix="rattleos-ears-")
            python = install.program(self.tools, "ears")
            held = {"net": False, "read": [str(self.place), str(FINAL.parent)], "write": []}
            words = cell.wrap(held, [str(python), "-I", str(FINAL), str(self.model)], self.room)
            self.child = subprocess.Popen(words, cwd=self.room, env={"PATH": "/usr/bin:/bin", "HOME": self.room, "TMPDIR": self.room, "LANG": "en_US.UTF-8"},
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.ready = self.line(60).get("ready") is True
        except (OSError, ValueError):
            self.end()
        finally:
            self.starting = False

    def line(self, seconds):
        child, until, said = self.child, time.monotonic() + seconds, b""
        while not said.endswith(b"\n"):
            left = until - time.monotonic()
            if left <= 0 or not select.select([child.stdout], [], [], left)[0]:
                raise ValueError("It took too long.")
            more = os.read(child.stdout.fileno(), 65536)
            if not more or len(said) > 200_000:
                raise ValueError("It stopped.")
            said += more
        return json.loads(said)

    def final(self, sound, language):
        """The words of a whole recording, or None if Apple's have to do."""
        language = str(language)[:2].lower()
        if not self.ready or language not in SPEAKS or len(sound) < 3200 or not self.turn.acquire(timeout=1):
            return None
        try:
            self.child.stdin.write(json.dumps({"size": len(sound), "language": language}).encode() + b"\n" + bytes(sound))
            self.child.stdin.flush()
            text = self.line(1.5 + len(sound) / 32000 * 0.1).get("text")
            return text.strip() if isinstance(text, str) and text.strip() else None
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
