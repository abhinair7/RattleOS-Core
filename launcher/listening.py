"""On-device streaming speech. Only the local helper receives the PCM, through a pipe."""

import base64
import binascii
import json
import os
import re
import secrets
import select
import subprocess
import sys
import threading
import time

from launch import PLATFORM, PREBUILT
from .named import named
from .polish import polish
from .voice import NUM, compact, interpret, near, sound, tidy, understand

EARS = PREBUILT / PLATFORM / "hear"
RATE, LONGEST = 16000, 120
TIMEOUT = 2.0
WAKE = 60  # Seconds that a speech model may take to wake up, where nothing else can hear.
FAILED = "The listening program stopped. Please try again."
LATE = "The listening program took too long. Please try again."


SAY, saying = "/usr/bin/say", []


def aloud(body):
    """Says one sentence with the voice of this computer, before anybody has touched the page. No text stops what is being said."""
    while saying:
        saying.pop().terminate()
    text = " ".join(re.sub(r"\[\[|\]\]", " ", str(body.get("text") or "")).split())[:300]  # The voice takes what stands in [[ ]] as an order.
    if not text or sys.platform != "darwin" or not os.access(SAY, os.X_OK):
        return {"said": False}
    one = subprocess.Popen([SAY, "-f", "-"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    saying.append(one)
    try:
        one.communicate(text.encode(), timeout=30)
    except subprocess.TimeoutExpired:
        one.kill()
    return {"said": one.returncode == 0}


def names(state, most=120):
    """The company's own words, which a speech model wouldn't guess."""
    found = [m["name"] for m in state.get("machines", [])] + [p["name"] for p in state.get("products", [])] + [c["name"] for c in state.get("customers", [])] + \
        [r["name"] for kind in ("materials", "suppliers") for r in state.get(kind, [])]
    return list(dict.fromkeys(n for n in found if n))[:most]


# Keep action words, quantities and approvals out of name comparisons.
PROTECTED = re.compile(
    r"\b(?:no|yes|ok|okay|yeah|yep|confirm|reject|never|not|unless|except|without|or|but|and|if|"
    r"cancel|stop|start|restart|resume|ship|send|approve|delete|set|change|add|new|order|"
    r"hundred|thousand|dozen|wait|actually|instead|sorry|then|also|" + "|".join(NUM) + r")\b|n['’]t\b|\d", re.I)


def similar(old, new):
    """Compare full names. A shared last word alone is never enough."""
    a, b = sound(compact(old)), sound(compact(new))
    if len(b) < 5:
        return False
    if a == b or near(a, b):
        return True
    # Two consonants may differ in a longer name with an exact second word.
    x, y = old.casefold().split(), new.casefold().split()
    return (len(x) == len(y) >= 2 and x[1:] == y[1:] and len(y[1]) >= 4
            and 6 <= len(x[0]) <= 10 and 6 <= len(y[0]) <= 10 and x[0][:3] == y[0][:3]
            and x[0][-3:] == y[0][-3:])


def rescore(segment, vocabulary):
    best = segment[0]
    text = best["text"]
    if len(segment) < 2 or float(best.get("confidence", 0)) >= .95 or len(text) > 500:
        return text
    # Only replace an interior name, never the first word. Include unchanged
    # words of a multiword name in its phonetic comparison.
    options = {}
    for alt in segment[1:]:
        other = alt["text"]
        if len(other) > 500 or float(alt.get("confidence", 1)) + .2 < float(best.get("confidence", 0)):
            continue
        for match in vocabulary.finditer(other):
            start, end = match.span()
            prefix, suffix = other[:start], other[end:]
            if not re.search(r"\w", prefix) or start + len(suffix) >= len(text):
                continue
            if not text.lower().startswith(prefix.lower()) or not text.lower().endswith(suffix.lower()):
                continue
            old, new = text[start:len(text)-len(suffix)], match[0]
            if (not re.fullmatch(r"[a-zA-Z -]+", old) or PROTECTED.search(old) or PROTECTED.search(new)
                    or vocabulary.fullmatch(old)):
                continue
            if similar(old, new):
                options[new.casefold()] = text[:start] + new + text[len(text)-len(suffix):]
    return next(iter(options.values())) if len(options) == 1 else text


def corrected(text, segments, words):
    known = [re.escape(w) for w in words if re.fullmatch(r"[a-zA-Z -]{5,120}", w)]
    if not segments or not known or "".join(s[0]["text"] for s in segments).strip() != text:
        return text
    vocabulary = re.compile(r"\b(?:" + "|".join(sorted(known, key=len, reverse=True)) + r")s?\b", re.I)
    return "".join(rescore(s, vocabulary) for s in segments).strip()


def spelling(text, state):
    """Restore a resolved record's spelling only if the complete suggestion stays identical."""
    if len(text) > 500 or not re.match(r"(we have|there are|show|find|open|stop|ship|record|log|\d+ good)\b", text, re.I):
        return text
    action = interpret(text, state, {})
    candidate = text
    if action.get("name") == "stop_machine":
        # Don't rewrite machine identifiers such as "Mill 2 hot".
        machine = action["arguments"]["machine"]
        start = re.match(r"stop (?:the )?(?:machine )?" + re.escape(machine) + r"\b", text, re.I)
        if start:
            candidate = text[:start.end()] + re.sub(r"\b2 (?=(?:hot|cold|high|low|loud|slow|fast)\b)",
                                                    "too ", text[start.end():], flags=re.I)
    elif action.get("name") in ("ship_order", "report_output"):
        candidate = re.sub(r"\bor the (?=\d+[.!]?$)", "order ", text, flags=re.I)
    else:
        name = action.get("arguments", {}).get("product") or action.get("find")
        if not name or not re.fullmatch(r"[A-Za-z -]{5,120}", name) or PROTECTED.search(name):
            return text
        # An entire name before the inventory suffix or at the end of a lookup.
        match = re.search(r"(?= (?:left|in stock|on hand)[.!?]*$|[.!?]*$)", text, re.I)
        end = match.start()
        for word in re.finditer(r"(?<=\s)[A-Za-z]+", text[:end]):
            phrase = text[word.start():end]
            if not re.fullmatch(r"[A-Za-z -]{5,120}", phrase) or PROTECTED.search(phrase):
                continue
            ending = "es" if name.lower().endswith(("ss", "sh", "ch", "x")) else "s"
            if phrase.lower() in (name.lower(), name.lower() + ending):
                return text
            plural = phrase.lower().endswith("s") and not name.lower().endswith("s")
            value = name + ending if plural else name
            a, b = sound(compact(phrase)), sound(compact(value))
            if len(b) >= 6 and (a == b or near(a, b)):
                candidate = text[:word.start()] + value + text[end:]
                break
    return candidate if candidate != text and interpret(candidate, state, {}) == action else text


YES = re.compile(r"(?i)(?:(?:yes|yeah|yep|ok|okay|sure|confirm|confirmed|approve|approved|please|do|it|go|ahead)\b[\s,.!]*)+")
NO = re.compile(r"(?i)(?:(?:no|nope|stop|cancel|don.t|do not|that|it|undo|please|wait|never mind)\b[\s,.!]*)+")


def agreed(first, second):
    """Which of two that heard the same is believed. A yes has to be heard by the first, and a no from either is enough."""
    if YES.fullmatch(first) or NO.fullmatch(first):
        return first
    if NO.fullmatch(second):
        return second
    return second if first and not YES.fullmatch(second) else first  # Where the first heard nothing, nobody spoke.


def remembered(state):
    return {k: state.get(k, []) for k in ("machines", "products", "customers", "orders", "work_orders", "materials", "suppliers", "purchases")}


class Turn:
    """One helper per turn. A partial transcript can never become a final by timeout."""

    def __init__(self, locale, state, better=None):
        self.lock, self.locale = threading.Lock(), locale
        self.better, self.sound = better, bytearray() if better else None
        self.began = time.monotonic()
        self.state = remembered(state)
        self.words, self.size, self.text, self.error = names(state), 0, "", None
        self.english = locale.startswith("en")
        self.final, self.segments = False, []
        self.child = subprocess.Popen([str(EARS)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL)
        self.reader = threading.Thread(target=self.follow, daemon=True)
        self.reader.start()
        try:
            # Even the vocabulary can fill a pipe if the helper hangs before reading it.
            os.set_blocking(self.child.stdin.fileno(), False)
            self.write(json.dumps({"locale": locale, "names": self.words}).encode() + b"\n")
        except Exception:
            self.close()
            raise

    def failed(self):
        return self.error or (FAILED if self.child.poll() is not None else None)

    def follow(self):
        try:
            with self.child.stdout as lines:
                for line in lines:
                    row = json.loads(line)
                    if isinstance(row.get("error"), str):
                        self.error = row["error"] or FAILED
                        return
                    if not isinstance(row.get("text"), str) or self.final:
                        raise ValueError
                    self.text = row["text"]
                    self.final = row.get("final") is True
                    if self.final:
                        self.segments = row.get("segments", [])
            if not self.final:
                self.error = FAILED
        except (OSError, ValueError, AttributeError, RecursionError):
            self.error = FAILED

    def write(self, data):
        until = time.monotonic() + TIMEOUT
        pending = memoryview(data)
        while pending:
            if self.error or self.child.poll() is not None:
                raise ValueError(self.error or FAILED)
            left = until - time.monotonic()
            if left <= 0 or not select.select([], [self.child.stdin], [], left)[1]:
                raise ValueError(LATE)
            try:
                sent = os.write(self.child.stdin.fileno(), pending)
                pending = pending[sent:]
            except BlockingIOError:
                continue
            except OSError:
                raise ValueError(self.error or FAILED) from None

    def end(self):
        self.child.stdin.close()
        until = time.monotonic() + TIMEOUT
        self.reader.join(TIMEOUT)
        if self.error:
            raise ValueError(self.error)
        try:
            code = self.child.wait(timeout=max(0, until - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise ValueError(LATE) from None
        if self.reader.is_alive() or code or not self.final:
            raise ValueError(FAILED)
        try:
            return corrected(self.text, self.segments, self.words) if self.english else self.text
        except (KeyError, IndexError, ValueError, TypeError, AttributeError):
            raise ValueError(FAILED) from None

    def whole(self):
        """The final text. Where the better listener is there, both write at the same time, and nobody waits for one after the other."""
        said, other = [], None
        if self.better and self.better.ready:
            other = threading.Thread(target=lambda: said.append(self.better.final(self.sound, self.locale)), daemon=True)
            other.start()
        text = self.end()
        if other:
            other.join()
        return named(agreed(text, said[0]), self.words) if said and said[0] else text

    def close(self):
        with self.lock:
            if self.child.poll() is None:
                self.child.kill()
            self.child.stdin.close()
            try:
                self.child.wait(timeout=.25)
            except subprocess.TimeoutExpired:
                pass
            self.reader.join(.25)


class Whole:
    """One turn that the speech model hears alone. It keeps the sound until they have finished, writes it down once, and lets it go."""

    def __init__(self, locale, state, better):
        self.lock, self.locale, self.better = threading.Lock(), locale, better
        self.began, self.sound, self.size, self.text, self.error = time.monotonic(), bytearray(), 0, "", None
        self.state, self.words, self.english = remembered(state), names(state), locale.startswith("en")
        better.warm()

    def failed(self):
        return None

    def write(self, data):
        pass  # The sound is only kept, as it is beside Apple's.

    def whole(self):
        if not self.better.wait(WAKE):
            raise ValueError("My hearing didn’t start. Type it instead.")
        said = self.better.final(self.sound, self.locale, 15 + len(self.sound) / (RATE * 2))
        if said is None and not self.better.ready:  # It took too long and was stopped. Silence leaves it ready.
            raise ValueError("That took me too long. Say it again, or type it.")
        return named(said, self.words) if said else ""

    def close(self):
        self.sound = bytearray()


class Listening:
    def __init__(self, state, better=None):
        """`better` writes the final text, if the owner has turned it on. See better.py."""
        self.state, self.better, self.lock, self.turns, self.kept = state, better, threading.Lock(), {}, None

    def ready(self):
        if self.kept is None:
            apple = self.apple()
            if not apple["ready"]:
                return self.alone(apple)
            self.kept = apple["locales"]
        return {"ready": True, "locales": self.kept, "accurate": False}

    @staticmethod
    def apple():
        """The languages that Apple's recognizer writes while somebody speaks, or why it can't."""
        if sys.platform != "darwin":
            return {"ready": False, "why": "Voice works on a Mac with macOS 26 or later for now."}
        if not EARS.is_file():
            return {"ready": False, "why": "The listening program is missing. Run make prebuilt."}
        try:
            check = subprocess.run([str(EARS), "--check"], capture_output=True, timeout=TIMEOUT, check=True)
            said = json.loads(check.stdout)
            locales = said.get("locales")
            if not locales:
                return {"ready": False, "why": said.get("error") or "Turn on Dictation in System Settings under Keyboard, then try again."}
            if not isinstance(locales, list) or not all(isinstance(l, str) and l for l in locales):
                raise ValueError
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            return {"ready": False, "why": FAILED}
        return {"ready": True, "locales": locales}

    def alone(self, apple):
        """Where Apple's recognizer isn't there, the speech model does all of it: no words while somebody speaks, and the text when they stop."""
        if self.better and self.better.here():
            return {"ready": True, "locales": sorted(self.better.SPEAKS), "accurate": False, "live": False}
        if self.better and sys.platform != "darwin":
            return {"ready": False, "why": self.better.fits() or "To hear you here I need my speech model. Type “hear me better” and I’ll get it."}
        return apple

    def hear(self, body):
        """Start a turn, add sound to it or end it. The answer always has the words so far."""
        if body.get("start") is True:
            can = self.ready()
            if not can["ready"]:
                raise ValueError(can["why"])
            wanted = str(body.get("locale") or "en-US")
            locale = wanted if wanted in can["locales"] else next((l for l in can["locales"] if l[:2] == wanted[:2]), "en" if "en" in can["locales"] else can["locales"][0])
            live = can.get("live", True)
            state = self.state()
            if self.better:
                self.better.warm()
            with self.lock:
                for ident, turn in list(self.turns.items()):
                    if time.monotonic() - turn.began > LONGEST + 30 or len(self.turns) >= 4:
                        self.turns.pop(ident).close()
                ident = secrets.token_hex(8)
                try:
                    self.turns[ident] = (Turn if live else Whole)(locale, state, self.better)
                except OSError:
                    raise ValueError(FAILED) from None
            return {"id": ident, "locale": locale, **({} if live else {"live": False})}

        ident = body.get("id")
        ending = body.get("end") is True or body.get("cancel") is True
        with self.lock:
            turn = self.turns.get(ident) if isinstance(ident, str) else None
            if not turn:
                raise ValueError("That recording has ended. Start again.")
            if ending:
                del self.turns[ident]
        try:
            with turn.lock:
                return self._piece(turn, body)
        except Exception:
            with self.lock:
                self.turns.pop(ident, None)
            ending = True
            raise
        finally:
            if ending:
                turn.close()

    @staticmethod
    def _piece(turn, body):
        began = time.monotonic()
        if body.get("cancel") is True:
            return {"text": "", "final": True}
        if why := turn.failed():
            raise ValueError(why)
        if body.get("sound"):
            try:
                pcm = base64.b64decode(body["sound"], validate=True)
            except (binascii.Error, ValueError, TypeError):
                raise ValueError("That isn't sound.") from None
            if len(pcm) % 2:
                raise ValueError("That isn't sound.")
            turn.size += len(pcm)
            if turn.size > LONGEST * RATE * 2:
                raise ValueError("That is longer than two minutes. Pause, then go on.")
            turn.write(pcm)
            if turn.better:
                turn.sound += pcm
        if body.get("end") is not True:
            return {"text": turn.text, "error": turn.error}
        text = turn.whole()
        if body.get("dictate") is True:
            text = tidy(text, turn.words)
            if turn.english and text not in turn.words:
                text = polish(text, turn.words)
        elif turn.english:
            text = spelling(text, turn.state)
        return {"text": text,
                "first": turn.text, "final": True, "ms": round((time.monotonic() - began) * 1000)}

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
        with self.lock:
            active, self.turns = self.turns, {}
        for turn in active.values():
            turn.close()
