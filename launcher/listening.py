"""Speech into text, on this computer. Sound comes from the page in small pieces and is never written to disk or sent on.

macOS's own model writes along while someone speaks. If the larger Whisper model is here, it reads the whole sentence once
more at the end, knowing the company's names, and its answer is the one that counts.
"""

import base64
import binascii
import http.client
import json
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time

from launch import PLATFORM, PREBUILT
from .policy import PROJECT
from .voice import tidy, understand

EARS = PREBUILT / PLATFORM / "hear"
WHISPER = next((p for p in (PREBUILT / PLATFORM / "whisper-server", PROJECT / ".build/whisper/bin/whisper-server") if p.is_file()), None)
MODELS = PROJECT / ".local/voice"
RATE, LONGEST, IDLE = 16000, 120, 600  # Samples a second, seconds in one go, and seconds until Whisper gives its memory back.


def names(state, most=120):
    """The company's own words, which a speech model wouldn't guess."""
    found = [m["name"] for m in state.get("machines", [])] + [p["name"] for p in state.get("products", [])] + [c["name"] for c in state.get("customers", [])]
    return list(dict.fromkeys(n for n in found if n))[:most]


def wave(sound):
    return b"RIFF" + struct.pack("<I", 36 + len(sound)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16) + b"data" + struct.pack("<I", len(sound)) + sound


class Whisper:
    """The larger model, kept in memory while people talk. Only this computer can reach it."""

    def __init__(self):
        self.lock, self.child, self.port, self.used = threading.Lock(), None, 0, 0

    @staticmethod
    def there():
        return bool(WHISPER) and (MODELS / "turbo.bin").is_file()

    def warm(self):
        """Start it, so that it is ready by the time a sentence ends."""
        with self.lock:
            self.used = time.monotonic()
            if self.child and self.child.poll() is None or not self.there():
                return
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                self.port = probe.getsockname()[1]
            self.child = subprocess.Popen(
                [str(WHISPER), "-m", str(MODELS / "turbo.bin"), "--host", "127.0.0.1", "--port", str(self.port), "-t", "4", "-l", "en", "-nt", "-sns"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            threading.Thread(target=self.rest, args=(self.child,), daemon=True).start()

    def rest(self, child):
        while child.poll() is None and time.monotonic() - self.used < IDLE:
            time.sleep(5)
        child.terminate()
        child.wait()

    def read(self, sound, words, seconds=6):
        """The text, or None if it can't answer in time. The first reading then stands."""
        self.warm()
        mark = secrets.token_hex(12)
        fields = {"response_format": "json", "temperature": "0.0", "prompt": ", ".join(words)[:800] + "."}
        body = b"".join(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
        body += f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + wave(sound) + f"\r\n--{mark}--\r\n".encode()
        until = time.monotonic() + seconds
        while time.monotonic() < until and self.child:
            line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=max(.2, until - time.monotonic()))
            try:
                line.request("POST", "/inference", body, {"Content-Type": f"multipart/form-data; boundary={mark}"})
                answer = line.getresponse()
                return " ".join(json.loads(answer.read(200_000))["text"].split()) if answer.status == 200 else None
            except ConnectionRefusedError:
                time.sleep(.1)  # Still loading.
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                return None
            finally:
                line.close()
        return None

    def close(self):
        if self.child and self.child.poll() is None:
            self.child.terminate()


class Turn:
    """One person speaking, from the first sound to the last."""

    def __init__(self, locale, words):
        self.words, self.sound, self.text, self.error, self.began = words, bytearray(), "", None, time.monotonic()
        self.child = subprocess.Popen([str(EARS)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.child.stdin.write(json.dumps({"locale": locale, "names": words}).encode() + b"\n")
        self.reader = threading.Thread(target=self.follow, daemon=True)
        self.reader.start()

    def follow(self):
        for line in self.child.stdout:
            said = json.loads(line)
            self.error, self.text = said.get("error", self.error), said.get("text", self.text)

    def add(self, sound):
        self.sound += sound
        try:
            self.child.stdin.write(sound)
            self.child.stdin.flush()
        except (OSError, ValueError):
            pass  # It said why, or `end` will.

    def end(self):
        try:
            self.child.stdin.close()
        except OSError:
            pass
        self.reader.join(8)
        if self.reader.is_alive():
            self.child.kill()
        self.child.wait()
        self.child.stdout.close()
        return self.text


class Listening:
    def __init__(self, state):
        self.state, self.lock, self.turns, self.whisper, self.kept = state, threading.Lock(), {}, Whisper(), None

    def ready(self):
        """Whether this computer can listen, and if not, why."""
        if self.kept is None:
            why = locales = None
            if sys.platform != "darwin":
                why = "Voice works on a Mac with macOS 26 or later for now."
            elif not EARS.is_file():
                why = "The listening program is missing. Run make prebuilt."
            else:
                try:
                    said = json.loads(subprocess.run([str(EARS), "--check"], capture_output=True, text=True, timeout=10).stdout or "{}")
                    locales, why = said.get("locales") or [], said.get("error")
                    if not locales and not why:
                        why = "macOS has no speech model yet. Turn on Dictation under Keyboard in System Settings, then try again."
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    why = "The listening program doesn't run on this computer."
            if why:
                return {"ready": False, "why": why}
            self.kept = locales
        return {"ready": True, "locales": self.kept, "accurate": self.whisper.there()}

    def hear(self, body):
        """Start a turn, add sound to it or end it. The answer always has the words so far."""
        if body.get("start") is True:
            can = self.ready()
            if not can["ready"]:
                raise ValueError(can["why"])
            wanted = str(body.get("locale") or "en-US")
            locale = wanted if wanted in can["locales"] else next((l for l in can["locales"] if l[:2] == wanted[:2]), can["locales"][0])
            self.whisper.warm()
            with self.lock:
                for ident, turn in list(self.turns.items()):
                    if time.monotonic() - turn.began > LONGEST + 30 or len(self.turns) > 3:
                        self.turns.pop(ident).child.kill()
                ident = secrets.token_hex(8)
                self.turns[ident] = Turn(locale, names(self.state()))
            return {"id": ident, "locale": locale}
        turn = self.turns.get(body.get("id"))
        if not turn:
            raise ValueError("That recording has ended. Start again.")
        if body.get("sound"):
            try:
                sound = base64.b64decode(body["sound"], validate=True)
            except (binascii.Error, ValueError, TypeError):
                raise ValueError("That isn't sound.") from None
            if len(sound) % 2 or len(turn.sound) + len(sound) > LONGEST * RATE * 2:
                raise ValueError("That is longer than two minutes. Pause, then go on.")
            turn.add(sound)
        if body.get("cancel") is True:
            self.turns.pop(body["id"], None)
            turn.child.kill()
            return {"text": "", "final": True}
        if body.get("end") is not True:
            return {"text": turn.text, "error": turn.error}
        self.turns.pop(body["id"], None)
        began, first = time.monotonic(), turn.end()
        if turn.error:
            raise ValueError(turn.error)
        # Whisper writes something even for silence, so it is only asked about speech that the first model heard too.
        second = self.whisper.read(bytes(turn.sound), turn.words) if first and self.whisper.there() else None
        text = second or first
        return {"text": tidy(text, turn.words) if body.get("dictate") is True else text, "first": first, "final": True, "ms": round((time.monotonic() - began) * 1000)}

    def meaning(self, body):
        text = body.get("text")
        if not isinstance(text, str) or len(text) > 4000:
            raise ValueError("Say something shorter.")
        context = body.get("context") if isinstance(body.get("context"), dict) else {}
        words = re.sub(r"[^a-z ]", "", text.lower()).strip()
        if re.fullmatch(r"(please )?(stop|halt|pause) (all|every|the) (the )?(ai|a i|ais|assistants?|agents?)( now| please)?", words):
            return {"kind": "halt", "say": "All AI is stopped.", "heard": text}  # Never waits for a question.
        return understand(text, self.state(), {"app": context.get("app"), "waiting": context.get("waiting") is True, "options": context.get("options")})

    def close(self):
        self.whisper.close()
        for turn in self.turns.values():
            turn.child.kill()
