"""From what somebody said to what they meant to write. For dictation only: a command is understood by voice.py and is never changed here.

It takes out "um" and doubled words, follows a correction ("Tuesday, no wait, Wednesday"), sets lines and lists, and writes the company's names
the way the company does. A correction is only followed if what comes after it is of the same kind as what came before, such as a day for a day.
Otherwise every word stays, since a wrong guess is worse than an untidy sentence. It is all rules, so it takes no time and sends nothing away.
"""

from difflib import SequenceMatcher
import re

from .voice import compact, sound

DAY = r"(?:next |this |last )?(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day(?: (?:morning|afternoon|evening|night))?|today|tomorrow|tonight|yesterday"
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}(?:st|nd|rd|th)?(?:, \d{4})?"
TIME = r"(?:\d{1,2}(?::\d{2})? ?(?:[ap]\.?m\.?)|\d{1,2}:\d{2}|noon|midnight)"
MONEY = r"[$€£]\d[\d,]*(?:\.\d+)?(?: (?:thousand|million|billion))?"
WORDS = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred"
NUMBER = rf"\d[\d,]*(?:\.\d+)?%?|(?:{WORDS})\b(?:[- ](?:{WORDS})\b)*"
NAME = r"(?-i:[A-Z][\w’'&]*(?: [A-Z][\w’'&]*)*)"
KINDS = [re.compile(k, re.I) for k in (MONTH, DAY, TIME, MONEY, NUMBER)] + [re.compile(NAME)]
MARK = re.compile(r"(?i)[\s,.;:–—-]*\b(?:no[,.]? (?:wait|sorry|actually|make (?:that|it|the))|(?:oh |oops |uh )?sorry|scratch that|correction|make that|or rather|I mean|wait,? no|actually,? (?:make (?:that|it)|no))\b[\s,.:–—-]*")
FILLER = re.compile(r"(?i)(?<![\w-])(?:u+m+|u+h+|e+r+m*|h+m+|a+h+m*)(?![\w-])[,.]?\s*")
ASIDE = re.compile(r"(?i),\s*(?:you know|like|I mean|sort of|kind of|basically)\s*,\s*")


def places(kind, before):
    """Where something of this kind stands. The capital that only begins a sentence is no name, and after a full stop nothing is corrected."""
    if kind is not KINDS[-1]:
        return [x.span() for x in kind.finditer(before)]
    if before.rstrip().endswith((".", "?", "!")):
        return []
    out = []
    for x in kind.finditer(before):
        first = x.start() == 0 or before[:x.start()].rstrip()[-1:] in (".", "?", "!", "")
        if not first:
            out.append(x.span())
        elif " " in x[0]:
            out.append((x.start() + x[0].index(" ") + 1, x.end()))
    return out


def correct(text):
    """Follows each correction from left to right. "Scratch that" takes back the sentence before it."""
    at = 0
    while m := MARK.search(text, at):
        before, after = text[:m.start()], text[m.end():]
        lead = re.match(r"(?i)(?:(?:on|at|by|to|for|with|in|the|it's|it’s|it is|from) )*", after)[0]
        kind = next((k for k in KINDS if k.match(after, len(lead))), None)
        new = kind and kind.match(after, len(lead))
        old = places(kind, before) if kind else []
        if re.search(r"(?i)scratch that", m[0]) and not (old and kind is not KINDS[-1]) and (not after or re.search(r"(?i)scratch that\s*[.]", m[0]) or after[0].isupper()):
            cut = max(before.rfind(". "), before.rfind("? "), before.rfind("! "), before.rfind("\n"))
            text = (before[:cut + 2] if cut >= 0 else "") + after
            at = 0
            continue
        if not new or not old or len(before) - old[-1][1] > 40 or re.search(r"[.?!]\s", before[old[-1][1]:]):
            at = m.end()
            continue
        start, end = old[-1]
        rest, tail = before[end:], after[new.end():]
        if rest.strip(" ,.") and tail.strip(" ,.").casefold().startswith(rest.strip(" ,.").casefold()):
            rest = ""  # "Monday at 9, no, Tuesday at 9" says the hour twice.
        text = before[:start] + new[0] + rest + ("" if not tail or tail[0] in ",.;:?!" else " ") + tail.lstrip()
        at = start + len(new[0])
    return text


def lay(text):
    """Lines, paragraphs and lists that were asked for in words."""
    text = re.sub(r"(?i)[,.]?\s*\bnew paragraph\b[,.:]?\s*", "\n\n", text)
    text = re.sub(r"(?i)[,.]?\s*\bnew line\b[,.:]?\s*", "\n", text)
    text = re.sub(r"(?i)[,.;]?\s*\b(?:next )?bullet(?: point)?\b[,.:]?\s+", "\n- ", text)
    if len(re.findall(r"(?i)\bnumber (?:one|two|three|four|five|1|2|3|4|5)\b[,.:]", text)) >= 2:
        count = iter(range(1, 10))
        text = re.sub(r"(?i)[,.;]?\s*(?:and )?\bnumber (?:one|two|three|four|five|1|2|3|4|5)\b[,.:]\s*", lambda m: f"\n{next(count)}. ", text)
    return text


def by_sound(text, names):
    """A name that was heard as other words that sound like it. One of its words has to be there exactly, so ordinary sentences stay."""
    for name in names:
        want = name.split()
        if len(want) < 2 or len(name) < 9:
            continue
        said, best = list(re.finditer(r"[\w’']+", text)), None
        for size in (len(want), len(want) + 1):
            for i in range(len(said) - size + 1):
                part = said[i:i + size]
                words = [w[0].casefold() for w in part]
                same = [w for w in want if w.casefold() in words and len(w) >= 4]
                if not same or words == [w.casefold() for w in want] or re.search(r"[.?!]", text[part[0].start():part[-1].end()]):
                    continue
                rest = lambda ws: "".join(w for w in ws if w.casefold() not in [s.casefold() for s in same])  # noqa: B023, E731
                a, b = rest(words), rest(want).casefold()
                missing = {w.casefold() for w in want} - {w.casefold() for w in same}
                if not a or not b or a[0] != b[0] or any(w in missing or w.rstrip("s") in missing for w in words):
                    continue
                close = max(SequenceMatcher(None, a, b).ratio(), SequenceMatcher(None, sound(compact(a)), sound(compact(b))).ratio())
                if close >= .66 and (best is None or close > best[0]):
                    best = close, part[0].start(), part[-1].end()
        if best:
            written = name if all(w[0].isupper() for w in want) else name.lower()
            text = text[:best[1]] + written + text[best[2]:]
    return text


def spell(text, names):
    """Addresses, and the company's own names in its own spelling."""
    text = re.sub(r"(?i)\b([\w.+-]+) at ([\w-]+(?: dot [\w-]+)*) dot (com|org|net|edu|gov|io|ai|co)\b", lambda m: f"{m[1]}@{m[2]}.{m[3]}".replace(" dot ", ".").lower(), text)
    text = re.sub(r"(?i)\b(?:www dot )?([\w-]+) dot (com|org|net|edu|gov|io|ai)\b", lambda m: f"{m[1]}.{m[2]}".lower(), text)
    text = by_sound(text, names)
    for name in sorted((n for n in names if len(n) >= 5 and all(w[0].isupper() or w[0].isdigit() for w in n.split())), key=len, reverse=True):
        if name.casefold() in text.casefold():
            text = re.sub(rf"(?i)(?<!\w){re.escape(name)}(?!\w)", lambda m: name if " " in name or m[0][0].isupper() else m[0], text)  # noqa: B023
    return text


def polish(text, names=()):
    was = " ".join(str(text).split())
    text = re.sub(r",\s*" + FILLER.pattern[4:], " ", was, flags=re.I)  # Between two commas, both go with it.
    text = FILLER.sub("", text)
    text = correct(text)
    text = ASIDE.sub(" ", text)
    text = re.sub(r"(?i)\b(\w+)(?:,? \1\b)+", lambda m: m[0] if m[1].lower() in ("had", "that", "very", "really", "no", "yes", "bye") or m[1].isdigit() or m[1].lower() in WORDS.split("|") else m[1], text)
    text = spell(lay(text), names)
    text = re.sub(r"[ \t]+([,.;:?!])", r"\1", re.sub(r"[ \t]{2,}", " ", text))
    text = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", re.sub(r",\s*([.?!])", r"\1", text)).strip(" ,;")
    text = re.sub(r"(^|[.?!]\s+|\n(?:- |\d\. )?)([a-z])(?![\w.-]*@)", lambda m: m[1] + m[2].upper(), text)
    if len(text.split()) >= 4 and "\n" not in text and text[-1:].isalnum():
        text += "."
    return text or was
