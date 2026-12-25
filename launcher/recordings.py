"""Recordings: what was said in a sound or video file, and what the video showed, each with its second.

macOS hears them on this computer, many times faster than they play (infra/documents/listen.swift), so nothing leaves it. A
recording becomes parts like the pages of a document. `places` says when each word was said, so whatever is found, quoted or
summed up leads back to the moment. Captions that came with a video are read the same way, on any computer.
"""

import html
import json
from pathlib import Path
import re
import secrets
import sys
import threading
import time

import launch
from .folders import opened
from .voice import compact, sound

LISTENER = launch.PREBUILT / launch.PLATFORM / "listen"
SOUND = {".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".aiff": "audio/aiff", ".aif": "audio/aiff", ".caf": "audio/x-caf", ".flac": "audio/flac"}
FILM = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime"}
MEDIA, CAPTIONS = {**SOUND, **FILM}, {".vtt", ".srt"}
LONGEST = 8 * 3600  # A working day in one file.
PART, PAUSE = 2500, 1.2  # Letters in a part. Seconds of silence that begin a new paragraph.


def heard(place, program, language, names=(), tell=lambda what, share: None):
    """The parts of a recording as (text, places), how many of them were spoken, what the file is, and what can't be had here.
    `tell` hears how far it is."""
    facts = program(LISTENER, "about", place)[0]
    limit, both = 600 + facts["seconds"], 0.5 if facts["wide"] and facts["sound"] else 0.97
    if not facts["seconds"] > 0:
        raise ValueError("Nothing can be played in this file. It may be damaged.")
    if facts["seconds"] > LONGEST:
        raise ValueError("A recording can be at most 8 hours long. Split it first.")
    spoken, missing = [], ""
    if facts["sound"]:
        if facts["languages"]:
            tell("Listening", 0)
            spoken = parts(mended(program(LISTENER, "speech", place, language, limit=limit, each=lambda line: tell("Listening", both * line.get("to", 0) / facts["seconds"])), names))
        else:
            missing = "What is said can't be read here. That needs macOS 26 with Dictation turned on, or a file with captions."
    shown = pictures(program(LISTENER, "screen", place, limit=limit, each=lambda line: tell("Looking", 0.97 - both + both * line.get("at", 0) / facts["seconds"])), facts["seconds"]) if facts["wide"] else []
    if not spoken and not shown:
        raise ValueError(missing or "Nothing is said in this recording.")
    return spoken + shown, len(spoken), facts, missing


def real(word, words):
    """Whether a dictionary has a word, also with one of the usual endings, which most dictionaries leave out."""
    stems = {word} | {word[:-len(end)] + more for end, more in (("s", ""), ("es", ""), ("ies", "y"), ("ed", ""), ("d", ""), ("ing", ""), ("ing", "e"), ("er", ""), ("r", ""), ("est", ""), ("ly", ""), ("ness", ""))
                      if word.endswith(end) and len(word) > len(end) + 2}
    return bool((stems | {s[:-1] for s in stems if s[-2:-1] == s[-1:]}) & words)


def mended(phrases, names, dictionary=Path("/usr/share/dict/words")):
    """The company's own names, spelled right. A word was meant as one if no dictionary has it and it sounds like it: "Norholm" is Norrholm.
    What was heard stays with the word's place."""
    known = {}
    for name in names:
        for word in re.findall(r"[^\W\d_]{5,}", name):
            known.setdefault(sound(compact(word)), {})[word.casefold()] = word
    known = {key: list(all_.values())[0] for key, all_ in known.items() if len(all_) == 1 and len(key) >= 4}
    found = []
    for phrase in phrases:
        for place in phrase.get("words", ()):
            word = re.search(r"[^\W\d_]{5,}", phrase["text"][place[0]:place[1]])
            name = known.get(sound(compact(word[0]))) if word else None
            if name and name.casefold() not in (word[0].casefold(), word[0].casefold() + "s", word[0].casefold().rstrip("s")):
                found.append((phrase, place, word, name))
    if not found or not dictionary.is_file():
        return phrases
    words = set(dictionary.read_text(errors="ignore").lower().split())
    for phrase, place, word, name in reversed(found):  # From the back, so that the places before stay as they are.
        if real(word[0].casefold(), words):
            continue
        start, more = place[0] + word.start(), len(name) - len(word[0])
        phrase["text"] = phrase["text"][:start] + name + phrase["text"][start + len(word[0]):]
        for other in phrase["words"]:
            if other[0] > place[0]:
                other[0] += more
                other[1] += more
        place[1] += more
        place.append(word[0])
    return phrases


def parts(phrases):
    """Phrases joined to paragraphs, and paragraphs to parts of a few minutes. A place is [start, end, from, to]: letters, then seconds.
    A name that was spelled right has what was heard as a fifth."""
    out, text, places, last = [], "", [], None
    for phrase in phrases:
        words = phrase["text"].strip()
        if not words:
            continue
        cut = len(phrase["text"]) - len(phrase["text"].lstrip())
        if text and len(text) >= PART and text.endswith((".", "?", "!")) or len(text) >= 2 * PART:
            out.append((text, places))
            text, places = "", []
        if text:
            text += "\n\n" if last is not None and phrase["from"] - last >= PAUSE and text.endswith((".", "?", "!")) else " "
        at = len(text)
        text += words
        for start, end, *rest in phrase.get("words") or [[0, len(phrase["text"]), phrase["from"], phrase["to"]]]:
            start, end = max(0, start - cut), min(len(words), end - cut)
            if end > start:
                places.append([at + start, at + end, *rest])
        last = phrase["to"]
    return [*out, (text, places)] if text else out


def pictures(seen, seconds):
    """Each new picture of a video, with the words in it and what macOS says it shows, until the next one comes."""
    out = []
    for this, after in zip(seen, [*seen[1:], {"at": seconds}]):
        text = "\n\n".join(filter(None, (this["text"], shows([name for name, _ in this["looks"]]))))
        if text:
            out.append((text, [[0, len(text), this["at"], max(after["at"], this["at"])]]))
    return out


def shows(names):
    return f"Shows {', '.join(names)}." if names else ""


def seconds(clock):
    """1:02:03.5 or 02:03,5"""
    total = 0.0
    for piece in clock.replace(",", ".").split(":"):
        total = total * 60 + float(piece)
    return total


def captions(text):
    """The phrases of a WebVTT or SubRip file. Captions that roll repeat each line, which counts once."""
    out, last = [], []
    for block in re.split(r"\n[ \t]*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        found = re.search(r"((?:\d+:)?\d+:\d\d[.,]\d+)[ \t]*-->[ \t]*((?:\d+:)?\d+:\d\d[.,]\d+)[^\n]*\n?(.*)", block, re.S)
        if not found:
            continue
        lines = [line for line in (" ".join(html.unescape(re.sub(r"<[^>]*>", "", raw)).split()) for raw in found[3].split("\n")) if line]
        new = [line for line in lines if line not in last]
        last = lines or last
        if new:
            out.append({"from": round(seconds(found[1]), 2), "to": round(seconds(found[2]), 2), "text": " ".join(new)})
    if not out:
        raise ValueError("There are no captions with times in this file.")
    return out


STAMP = re.compile(r"[\[(]?((?:\d{1,2}:)?\d{1,2}:[0-5]\d)[\])]?(?=\s|$)\s*[-–:]?\s*(.*)")


def pasted(text):
    """The phrases of a transcript that was copied from a page, where each line or the line before it is a time ("4:07"). Nothing for any
    other text."""
    out, now = [], None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines:
        found = STAMP.fullmatch(line)
        if found:
            at = seconds(found[1])
            if out and at < out[-1]["from"]:
                return []  # Times of a day or a table, not of a recording.
            now = {"from": at, "to": at, "text": found[2]}
            out.append(now)
        elif now:
            now["text"] = f"{now['text']} {line}".strip()
    if len(out) < 4 or len(out) < 0.2 * len(lines) or out[0]["from"] > 60:
        return []
    for this, after in zip(out, [*out[1:], None]):
        # The last one lasts as long as saying it takes.
        this["to"] = after["from"] if after else this["from"] + max(2, len(this["text"].split()) / 2.5)
    return [phrase for phrase in out if phrase["text"]]


def when(places, start, end=None):
    """The second at which the text from `start` on was said, and the one at which it ended."""
    here = [p for p in places if p[1] > start and (end is None or p[0] < end)]
    return (here[0][2], here[-1][3]) if here else (None, None)


class Player:
    """Lets the page play a recording. A player in a page can't show the desktop's key, so it gets an address that nobody can guess,
    for one file and for as long as it is used."""

    KEPT, LAST = 3600, 6 * 3600  # Seconds without use, and in all.

    def __init__(self):
        self.lock, self.open = threading.Lock(), {}

    def address(self, file, kind, away=False):
        """`away` is a file in somebody's own folder, where others may be able to write as well."""
        with self.lock:
            now = time.monotonic()
            self.open = {k: v for k, v in self.open.items() if min(v[2:4]) > now}
            name, last = next(((k, v[3]) for k, v in self.open.items() if v[0] == file and v[3] - now > self.LAST / 2), (secrets.token_urlsafe(24), now + self.LAST))
            self.open[name] = (file, MEDIA[kind], now + self.KEPT, last, away)
        return "/play/" + name

    def file(self, path):
        with self.lock:
            name, now = path.rpartition("/")[2], time.monotonic()
            found = self.open.get(name)
            if not found or min(found[2:4]) < now:
                return None
            self.open[name] = (*found[:2], now + self.KEPT, *found[3:])
        return found[:2]

    def take(self, path):
        """The recording itself, opened, and its kind. What has become a link to something else since isn't played."""
        found = self.file(path)
        if not found:
            return None
        with self.lock:
            away = self.open.get(path.rpartition("/")[2], (True,))[-1]
        try:
            return opened(found[0]) if away else open(found[0], "rb"), found[1]
        except (OSError, ValueError):
            self.forget(found[0])
            return None

    def clear(self):
        """Whoever was signed out plays nothing any more. A page that is still signed in gets a new address when it asks."""
        with self.lock:
            self.open = {}

    def forget(self, file):
        with self.lock:
            self.open = {k: v for k, v in self.open.items() if v[0] != file}
