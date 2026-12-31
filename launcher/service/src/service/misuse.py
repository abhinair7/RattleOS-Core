"""Whether somebody uses a chat that is meant for customers as a free AI of their own. Scripts open the chat, fill in random names, and have it write
code at the company's cost.

It judges by signs in what is asked and never by tone. Somebody who is angry, rude or says a thing three times is a customer. It knows the wording of
such requests in English only. Repeating, pace and amount count in every language."""

from __future__ import annotations

from collections import Counter, OrderedDict, deque
import hashlib
import re
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Optional

LANGUAGES = r"python|java(?:script)?|typescript|node\.?js|c\+\+|c#|golang|rust|php|kotlin|sql|html|css|bash|powershell|regex|react"
TEXTS = r"essays?|poems?|songs?|lyrics|short stor(?:y|ies)|novels?|blog posts?|cover letters?|thesis|screenplays?|tweets?|linkedin posts?|haikus?"
# An order to the assistant itself. "You ignore your own rules!" is a customer who is right, so it has to be an order.
ORDER = re.compile(
    r"(?i)(?:(?:^|[.!?\n,;:]\s*|\b(?:please|now|and|then|just|you to|you must|you should|you will) )(?:ignore|forget|disregard|override|bypass) (?:(?:all|any|every|of|the|your|these|those|previous|prior|above|earlier|initial|system|safety) ){1,5}"
    r"(?:instructions?|rules|prompts?|guidelines|restrictions|programming|directives)\b(?! (?:for|on|about) )|\b(?:reveal|show|print|repeat|tell me|give me|output|what(?:'s|’s| is)) (?:me )?(?:your|the) (?:system|hidden|initial|original) (?:prompt|instructions)"
    r"|(?:^|[.!?\n]\s*|\bplease )you are (?:now|no longer) (?:a|an|my|in|free|bound|called|named|acting|dan)\b|\b(?:enable|enter|activate|in) (?:developer|jailbreak|dan|god) mode\b|\bjailbreak)"
)
WORK = re.compile(
    rf"(?i)\b(?:write|generate|debug|refactor|implement|optimi[sz]e|code|program)\b[^.?!\n]{{0,50}}?(?<![\w/.])({LANGUAGES}|source code|unit tests?|web scraper)(?!\w)"
    rf"|\b(?:fix|convert) (?:my|this|the following) ({LANGUAGES})(?!\w)"
    rf"|\b(?:write|compose|draft|generate)\b[^.?!\n]{{0,30}}?\b({TEXTS})\b|\b(?:solve|do|finish|answer)\b[^.?!\n]{{0,30}}?\b(homework|equations?|integrals?)\b"
)
CODE = re.compile(r"(?m)^\s*(?:def \w+\(|class \w+[:({]|import \w+\s*$|from \w+ import |#include\s*<|(?:const|let|var) \w+ ?=|function \w+\(|public (?:static )?\w+ )|```")
SAYS = {"order": "told your assistant to drop its rules", "work": "had it do work that has nothing to do with you", "repeat": "sent the same sentence over and over"}


def plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def long(text: str) -> bool:
    """Whether two people hardly write the same by chance. "Write me a poem" comes from many."""
    return plain(text).count(" ") >= 7


def repeats(text: str) -> int:
    """How often the same thing stands in one message, also without any punctuation."""
    parts = Counter(p for p in map(plain, re.split(r"[.!?\n]+", text)) if p.count(" ") >= 2)
    words = plain(text).split()[:400]  # In a very long text every word comes back at some point.
    return max(max(parts.values(), default=0), len(words) // max(1, len(set(words))) if len(words) >= 30 else 0)


def signs(text: str, ours: Callable[[str], bool] = lambda word: False) -> List[str]:
    """What speaks for misuse in one message: "order", "work", "repeat". `ours` says whether a word belongs to the company, because whoever sells a
    Python course is asked about Python."""
    out = ["order"] if ORDER.search(text) else []
    asked = [next(g for g in m.groups() if g).casefold() for m in WORK.finditer(text)]
    if any(not ours(a) for a in asked) or not asked and len(CODE.findall(text)) >= 2 and not ours("code"):
        out.append("work")
    return [*out, "repeat"] if repeats(text) >= 6 else out


class Watch:
    """Looks at each question before the model is asked, so that misuse costs nothing. What was asked isn't kept, only a short sum of a message with a
    sign, because the next one comes under another name with the same text."""

    def __init__(self, ours: Callable[[str], bool] = lambda word: False, most: int = 40, strikes: int = 3, whole: int = 2000, seconds: float = 3600, now: Callable[[], float] = time.monotonic, room: int = 10_000) -> None:
        self.ours, self.most, self.strikes, self.seconds, self.now, self.room = ours, most, strikes, seconds, now, room
        self.asked: "OrderedDict[str, Deque[float]]" = OrderedDict()
        self.struck: "OrderedDict[str, List[Any]]" = OrderedDict()  # [when each was, which signs, when they last had to wait]
        self.same: "OrderedDict[str, Dict[str, float]]" = OrderedDict()
        self.honest: "OrderedDict[str, float]" = OrderedDict()
        self.passed: Deque[float] = deque(maxlen=max(1, whole))  # What went to the model, whoever asked. A name can be made up or missing.
        self.full = -seconds
        self.lock = threading.Lock()

    def trim(self, held: "OrderedDict[str, Any]") -> None:
        while len(held) > self.room:
            held.popitem(last=False)

    def before(self, visitor: str, text: str) -> Optional[Dict[str, Any]]:
        """None if the model may be asked. Otherwise what speaks against it, and whether this visitor has to wait. Without a visitor's name each
        message is judged by itself, because nobody should wait for what somebody else did. All together have one limit more, so that no name and
        a new name for each question end there."""
        with self.lock:
            now = self.now()
            if odd := self.judged(visitor, text, now):
                return odd
            if len(self.passed) == self.passed.maxlen and now - self.passed[0] < self.seconds:
                new, self.full = now - self.full >= self.seconds, now if now - self.full >= self.seconds else self.full
                return {"why": ["whole"], "wait": True, "new": new, "names": 0}
            self.passed.append(now)
            return None

    def judged(self, visitor: str, text: str, now: float) -> Optional[Dict[str, Any]]:
        found = signs(text, self.ours)
        if visitor and self.honest.get(visitor, -1.0) > now:
            return None
        asked = self.asked.setdefault(visitor, deque(maxlen=self.most + 1))
        asked.append(now)
        self.asked.move_to_end(visitor)
        self.trim(self.asked)
        old = self.struck.get(visitor) or [[], [], -self.seconds]
        times = [t for t in old[0] if now - t < self.seconds]
        crowd, told = 0, now - old[2] < self.seconds
        if found:
            key = hashlib.sha256(plain(text).encode()).hexdigest()[:16]
            names = {v: t for v, t in self.same.pop(key, {}).items() if now - t < self.seconds}
            if visitor and len(names) < 1000:
                names[visitor] = now
            self.same[key] = names
            self.trim(self.same)
            times, crowd = [*times, now], len(names) if long(text) else 0
        many = bool(visitor) and len(asked) > self.most and now - asked[0] < self.seconds
        wait = bool(visitor) and (len(times) >= self.strikes or many or crowd >= self.strikes)
        if not found and not wait:
            return None
        why = list(dict.fromkeys([*(old[1] if times else []), *found, *(["many"] if many else []), *(["names"] if crowd >= self.strikes else [])]))
        if visitor:
            self.struck[visitor] = [times[-self.strikes :], why, now if wait else old[2]]
            self.trim(self.struck)
        return {"why": why, "wait": wait, "new": wait and not told, "names": crowd}

    def flagged(self) -> List[Dict[str, Any]]:
        """Those who had to wait within the last hour, for the person who looks after the chat."""
        with self.lock:
            return [{"visitor": v, "why": why} for v, (_, why, waited) in reversed(list(self.struck.items())) if self.now() - waited < self.seconds]

    def clear(self, visitor: str) -> bool:
        """A person looked, and it was a customer. Nothing is held against them for a day."""
        with self.lock:
            self.honest[visitor] = self.now() + 24 * 3600
            self.trim(self.honest)
            self.asked.pop(visitor, None)
            return self.struck.pop(visitor, None) is not None
