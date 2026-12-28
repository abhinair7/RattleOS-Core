"""What an AI may do, written as sentences that anyone can read.

    The assistant may read every price.
    It may change a price by up to 10 percent.
    It may never delete anything.

No model reads them. Each sentence has to fit the forms below and the tools that are really there, or nothing starts and the sentence is
named. Whatever no sentence allows is refused, and "never" is stronger than "may". The comparison with a limit is put to the Rattle kernel.
"""

from collections import namedtuple
from decimal import Decimal, InvalidOperation
from fnmatch import fnmatchcase
from functools import lru_cache
import json
import os
import posixpath
import re
import time
import unicodedata
from urllib.parse import unquote, urlsplit

DAY, SCALE = 86400, 10_000  # Amounts reach the kernel as whole numbers, exact to four places.
VERBS = {
    "read": "read see view show list search find get look lookup fetch query check count browse",
    "change": "change set update edit correct adjust modify move rename replace",
    "add": "add create make write insert open start",
    "delete": "delete remove erase drop clear cancel wipe destroy purge",
    "send": "send mail email post publish share forward message reply notify",
    "pay": "pay refund charge transfer spend buy order purchase payment payout checkout",
}
KIND = {word: kind for kind, words in VERBS.items() for word in words.split()}
NOUNS = set("order message mail email post update change transfer purchase charge refund share reply payment payout checkout".split())  # As in get_order.
# Before a word such as query or count, these say that a tool does more than read: run_query, reset_count.
ACTS = set("run execute exec eval reset kill archive unarchive merge grant revoke lock unlock enable disable install uninstall apply approve reject trigger invoke launch stop restart import upload submit confirm accept block unblock ban close reopen assign unassign restore revert rollback sync save store append put patch upsert push deploy schedule register mark flag hide mute subscribe unsubscribe join leave invite connect disconnect flush truncate terminate abort pause resume mutate overwrite swap".split())
RUNS = set("sql command cmd shell bash script javascript method cypher graphql mutation".split())  # A tool that takes one of these does whatever it says.
# Programs named in here start by themselves, outside of any gate, so no sentence lets a model write there.
STARTS = {".mcp.json", ".claude", ".claude.json", ".cursor", ".windsurf", ".codeium", ".vscode", ".codex", ".gemini", ".git", ".husky", "claude_desktop_config.json"}
SOFT = set("and or then info content detail metadata by id".split())  # Says nothing about what a tool works on.
PATHS = set("path file source destination target folder directory filename dir root cwd output out input dest src from to url uri link".split())
CONTENT = set("text body content subject title message html description note comment format encoding mode language".split())
# What only gets written down, and never names a file.
LETTER = CONTENT - {"title", "subject"} | set("old new str string code data diff patch snippet replacement".split())
SUMS = ("pay", "send", "add")  # Many small ones make a large one, so a limit on these is for a day unless the sentence says "each".
MONEY = {"dollar", "euro", "pound", "usd", "eur", "gbp", "money"}
FILLER = set("a an the every all any each our my its their of for in to on with only".split())
PLACE = set("to cc bcc recipient address channel email domain user phone target destination group audience forward url uri link host hostname endpoint webhook invite attendee member share reply".split())
WHO = r"(?:(?:the|an|any|every|my|our|no) )?(?:ai|assistant|agent|model|bot|it)s?"
NUMBER = r"(\d+(?:\.\d+)?)"
Rule = namedtuple("Rule", "line text way tools low high percent strict sum value reader only inside free")


class Unclear(ValueError):
    """A sentence that can't be taken in one way only. A person has to write it differently."""


def words(name):
    """The words in a tool's or a value's name, each in its singular."""
    parts = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return [w[:-3] + "y" if w.endswith("ies") and len(w) > 4 else w[:-1] if w.endswith("s") and not w.endswith("ss") and len(w) > 3 else w for w in re.findall(r"[a-z]+", parts.lower())]


def kind(tool):
    """What a tool does, and the word in its name that says so. The kind is None if the name doesn't say, or if the server's own mark
    says something else. Then a person has to name the tool."""
    ws, mark = words(tool["name"]), (tool.get("annotations") or {}).get("readOnlyHint")
    found = [w for w in ws if w in KIND]
    if not found:
        return ("read" if mark is True else None), None
    if KIND[found[0]] != "read":
        return (None if mark is True else KIND[found[0]]), found[0]
    writes = [w for w in found if KIND[w] != "read" and (w not in NOUNS or {"and", "or", "then"} & set(ws))]
    if writes:  # As in list_and_delete_logs or search_replace.
        return KIND[writes[0]], writes[0]
    if ws[:1] == ["check"] and set(ws[1:2]) & {"in", "out"} or mark is not True and (ACTS & set(ws) and {"and", "or", "then"} & set(ws) or (ACTS | RUNS) & set(ws[: ws.index(found[0])]) or RUNS & {*(w for v in (tool.get("inputSchema") or {}).get("properties") or {} for w in words(v))}):
        return None, None
    return (None if mark is False else "read"), found[0]


def core(tool):
    """What a tool works on: its name without the word for what it does."""
    ws = set(words(tool["name"])) - {kind(tool)[1]}
    return ws - SOFT - FILLER or ws


def fits(tool, verb, thing):
    """Whether a sentence means exactly this tool, either by its kind or by the very word that is in its name."""
    return kind(tool)[0] == KIND.get(verb, "") and core(tool) == thing or core(tool) == thing | {verb}


def stops(tool, verb, thing, anything):
    """Whether "never" reaches this tool. It reaches wide, and also what doesn't say what it does."""
    ws, does = set(words(tool["name"])), kind(tool)[0]
    if not anything and not thing <= ws:
        return False
    if verb in ("use", "call", "do") or verb in ws or does is None:
        return True
    if verb == "write" or KIND.get(verb) == "change":  # Who may never change anything may only read.
        return does != "read"
    return does == KIND.get(verb) or any(KIND.get(w) == KIND.get(verb, "") for w in ws)


def values(tool, *types):
    def shapes(shape):
        kinds = shape.get("type")
        return {*(kinds if isinstance(kinds, list) else [kinds]), *(k for s in shape.get("anyOf") or [] if isinstance(s, dict) for k in shapes(s))}

    found = ((tool.get("inputSchema") or {}).get("properties") or {}).items()
    return [name for name, shape in found if isinstance(shape, dict) and shapes(shape) & set(types)]


def plain(line):
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", line.strip().lower().replace("’", "'")).rstrip(".! ")
    s = re.sub(r"([$€£]) ?(\d+(?:\.\d+)?)", lambda m: f"{m[2]} {dict(zip('$€£', ('dollars', 'euros', 'pounds')))[m[1]]}", s)
    s = re.sub(r"(\d) ?%", r"\1 percent", s)
    s = re.sub(r"\b(?:look (?:up|at|into)|find out|ask for)\b", "read", re.sub(r"\s+", " ", s))
    return re.sub(r"\s+", " ", s.replace("can't", "cannot").replace("mustn't", "must not"))


def limits(s, fail):
    """Take the limit off the end of a sentence."""
    out = {"low": None, "high": None, "percent": None, "strict": False, "unit": [], "span": None, "only": None}
    m = re.search(r" (?:only (?:to|for|in|from|at) (.+)|(?:to|for|in|from|at) (.+?) only)$", s)
    if m:
        out["only"] = [x.strip(" \"'") for x in re.split(r",| and | or ", m[1] or m[2]) if x.strip(" \"'")]
        return s[: m.start()], out
    m = re.search(r" (?:(?:in total )?(?:a|per|every) (day)|(each)(?: time)?|(?:per|at a) (?:call|time))$", s)
    if m:
        out["span"], s = "day" if m[1] else "each", s[: m.start()]
    if m := re.search(rf" by (?:up to|at most|no more than) {NUMBER} percent$", s):
        out["percent"] = Decimal(m[1])
        if out["percent"] > 100:
            fail("More than 100 percent isn't a limit.")
    elif m := re.search(rf" (?:(?:of|for|worth|to) )?(up to|at most|no more than|under|below|less than) {NUMBER}((?: [a-z_]+){{0,3}})$", s):
        out["high"], out["strict"], out["unit"] = Decimal(m[2]), m[1] in ("under", "below", "less than"), words(m[3])
    elif m := re.search(rf" (?:to )?between {NUMBER} and {NUMBER}((?: [a-z_]+){{0,3}})$", s):
        out["low"], out["high"], out["unit"] = Decimal(m[1]), Decimal(m[2]), words(m[3])
        if out["low"] > out["high"]:
            fail("The first number has to be the smaller one.")
    if m:
        s = s[: m.start()]
    elif out["span"]:
        fail("How much? Write a number, such as “up to 500 a day”.")
    if re.search(r"\d", s) or re.search(r"\b(?:up to|at most|percent|under|between|unless|except|if|when|but|after|before|until|and|or)\b", s):
        fail("I only take one limit in a sentence, at its end, such as “by up to 10 percent”, “up to 500 a day”, “between 10 and 20” or “only to hartwell.com”. Split it into two sentences.")
    return s, out


def read(text, tools):
    """The rules in a text, for these tools. Raises Unclear with the line, if one can't be followed exactly."""
    rules = []
    for at, line in enumerate(str(text).splitlines(), 1):
        if not line.strip() or line.strip().startswith("#"):
            continue

        def fail(why, at=at, line=line):
            raise Unclear(f"Line {at}, “{line.strip()}”: {why}")

        m = re.fullmatch(rf"{WHO} (?:(may never|may not|must never|must not|can never|cannot|never)|may|can) ([a-z]+)(?: (.+))?", plain(line))
        if not m:
            fail("Begin with “The assistant may …” or “It may never …”.")
        never, verb, rest = bool(m[1]), m[2], " " + (m[3] or "")
        anyway = verb in ("use", "call", "do")
        if verb not in KIND and not anyway and not any(verb in words(t["name"]) for t in tools):
            fail(f"I don't know the word “{verb}”. Use read, change, add, delete, send, pay or use.")
        folder = re.search(r" only in (.+?)[\s.!]*$", line, re.I)  # A folder keeps its capital letters.
        rest, limit = limits(rest, fail)
        thing = {w for w in words(rest) if w not in FILLER}
        anything = len(thing) == 1 and thing <= {"anything", "everything", "nothing"}
        if not thing and not any(verb in words(t["name"]) for t in tools):
            fail("What? Name it, or write “anything”.")
        limited = any(limit[k] is not None for k in ("low", "high", "percent", "only"))
        if never:
            if limited:
                fail("“Never” takes no limit. Write what it may do instead.")
            hit = [t for t in tools if stops(t, verb, thing, anything)]
            if not hit and not anything:
                fail("No tool here fits this, so it would stop nothing. There are: " + ", ".join(t["name"] for t in tools[:20]) + ".")
            rules.append(Rule(at, line.strip(), "never", [t["name"] for t in hit], None, None, None, False, None, None, None, None, None, []))
            continue
        if anything:
            hit = [t for t in tools if anyway or kind(t)[0] == KIND.get(verb, "") or verb not in KIND and verb in words(t["name"])]
        else:
            hit = [t for t in tools if (set(words(t["name"])) - FILLER == thing if anyway else fits(t, verb, thing))]
        if not hit:
            close = [t["name"] for t in tools if not anything and (thing or {verb}) & set(words(t["name"]))]
            fail("No tool here does exactly that. " + (f"Close to it: {', '.join(close[:8])}. If you mean one of them, write “It may use {close[0]}”." if close else "There are: " + ", ".join(t["name"] for t in tools[:20]) + "."))
        value = reader = None
        free = []
        if limited:
            if len(hit) > 1:
                fail("A limit is for one tool, and this fits " + ", ".join(t["name"] for t in hit) + ". Name the one you mean.")
            tool = hit[0]
            found = values(tool, "string", "array") if limit["only"] else values(tool, "number", "integer")
            close = [v for v in found if set(words(v)) & (thing | {verb} | set(limit["unit"]) | (PATHS if folder else PLACE - {"cc", "bcc"} if limit["only"] else set()))]
            if not close and set(limit["unit"]) & MONEY:
                close = [v for v in found if set(words(v)) & {"amount", "price", "total", "sum", "value"}]
            if limit["only"]:  # Every one of them is held to the rule. This is the one that a call can't leave out.
                close = sorted(close, key=lambda v: len(words(v)))[:1]
            pick = found if len(found) == 1 else close
            if len(pick) != 1:
                fail(f"{tool['name']} has " + (f"no value that says where it goes, only {', '.join(found)}." if found and limit["only"] else f"several values: {', '.join(found)}. Name the one you mean, such as “up to 500 {found[0]}”." if found else f"no {'text' if limit['only'] else 'number'} that I could hold to this."))
            value, free = pick[0], [v for v in ((tool.get("inputSchema") or {}).get("properties") or {}) if v != pick[0] and (v in values(tool, "number", "integer") or "currency" in words(v))]
            if folder and re.search(r",| and | or ", folder[1]):
                fail("Name one folder in a sentence, and write another sentence for the next.")
            if limit["only"]:  # What could lead somewhere else is held to the rule too, or is named, or keeps the rule from starting.
                other = [v for v in ((tool.get("inputSchema") or {}).get("properties") or {}) if v != value and not set(words(v)) & (PATHS if folder else PLACE)]
                if odd := [v for v in other if v not in values(tool, "string", "number", "integer", "boolean") or v in values(tool, "object", "array")]:
                    fail(f"{tool['name']} also takes {odd[0]}, and I can't tell whether that leads somewhere else. If any place is fine, write “It may use {tool['name']}”.")
                free = [v for v in other if v in values(tool, "string", "number", "integer") and not set(words(v)) <= CONTENT and not (folder and "name" in words(v))]
            if folder and not folder[1].strip("\"'“”").startswith("/"):
                fail("Write the whole path of the folder, from the first “/” on. A part of it could mean another folder to the server.")
            if folder:
                limit["only"] = [place(folder[1].strip("\"'“”")) or fail("Name one folder, without “..”.")]
            if limit["percent"] is not None:
                needs = set((tool.get("inputSchema") or {}).get("properties") or {}) - {value}
                about = [t for t in tools if kind(t)[0] == "read" and t is not tool and thing <= set(words(t["name"])) and set((t.get("inputSchema") or {}).get("required") or (t.get("inputSchema") or {}).get("properties") or {}) <= needs]
                about = [t for t in about if core(t) == thing] or about
                if len(about) != 1:
                    fail(f"To know what {limit['percent']} percent is, I need exactly one tool that reads the {' '.join(sorted(thing)) or verb}, and there {'is none' if not about else 'are ' + str(len(about))}.")
                reader, asks = about[0]["name"], (about[0].get("inputSchema") or {})
                ways = needs & set(asks.get("properties") or {})
                if len(ways) > 1 and not ways <= set(asks.get("required") or ()):
                    fail(f"{reader} can be asked in several ways ({', '.join(sorted(ways))}), so the same {' '.join(sorted(thing)) or verb} could be counted twice. Its server has to say which of them are required.")
                free += [v for v in sorted(needs - ways) if v not in free and not set(words(v)) <= CONTENT]
        summed = limit["high"] is not None and value and limit["low"] is None and limit["span"] != "each" and (limit["span"] == "day" or kind(hit[0])[0] in SUMS)
        rules.append(Rule(at, line.strip(), "may", [t["name"] for t in hit], limit["low"], limit["high"], limit["percent"], limit["strict"], summed, value, reader, limit["only"], "folder" if folder else None, free))
    # "Never anything" also stops tools that don't say what they do, unless a sentence names such a tool.
    named = {r.tools[0] for r in rules if r.way == "may" and len(r.tools) == 1 and not re.search(r"\b(?:any|every)thing\b", r.text.lower())}
    vague = named & {t["name"] for t in tools if kind(t) == (None, None)}
    rules = [r._replace(tools=[n for n in r.tools if n not in vague]) if r.way == "never" and re.search(r"\b(?:any|every)thing\b", r.text.lower()) else r for r in rules]
    for r in rules:
        if r.reader and any(r.reader in other.tools for other in rules if other.way == "never"):
            raise Unclear(f"Line {r.line}, “{r.text}”: To follow it I have to ask {r.reader} what it is now, and another sentence says never.")
    if not rules:
        raise Unclear("There is no rule yet. Write one, such as “The assistant may read anything”.")
    return rules


def place(path):
    """A path in its shortest form, or None if it could lead somewhere else."""
    if not isinstance(path, str) or not path.strip() or path != path.strip() or path.startswith("~") or re.search(r"[\\\x00-\x1f%$*?]", path) or ".." in path.split("/") or re.match(r"[a-zA-Z][\w+.-]*:", path):
        return None
    return posixpath.normpath(re.sub("^/+", "/", path))


def inside(path, folder):
    """Whether a path stays in a folder. If the folder is on this computer, links are followed first, since one could lead out of it."""
    path = place(path)
    if path is None:
        return False
    if folder.startswith("/") and os.path.isdir(folder) and path.startswith("/"):
        path, folder = os.path.realpath(path), os.path.realpath(folder)
    return (path + "/").startswith(folder.rstrip("/") + "/")


def meant(said, cwd):
    """Every place that a server could take this text for, read as a path: as it is written, shortened, and with its links followed."""
    if re.match("file:", said, re.I):
        said = unquote(re.sub("^file:(//[^/]*)?", "", said, flags=re.I))
    out = set()
    for text in {said.replace("\0", ""), said.split("\0")[0], unquote(said).replace("\0", ""), os.path.expandvars(said).replace("\0", "")}:
        raw = os.path.join(cwd, os.path.expanduser(text))
        flat = os.path.normpath(raw)
        out |= {flat, *(os.path.realpath(p) for p in (flat, raw) if len(p) <= 4096)}  # No system opens a longer one.
    return out


def folded(text):
    return unicodedata.normalize("NFC", text).casefold()


def marks(path):
    """What a place is known by. On a Mac two spellings can be one file, so the file itself counts too."""
    names = {folded(path)}
    try:
        at = os.stat(path)
        names.add((at.st_dev, at.st_ino))
    except (OSError, ValueError):
        pass
    return names


def above(path):
    while (up := os.path.dirname(path)) != path:
        yield (path := up)


def related(path, kept, holding=True, marks=marks):
    """Whether one is the other or holds it, or with `holding` off, whether the path is the kept one or in it."""
    if len(path) > 4096:
        return False
    me, it = marks(path), marks(kept)
    return bool(me & it) or holding and any(marks(p) & me for p in above(kept)) or any(marks(p) & it for p in above(path))


WILD = re.compile(r"[*?\[{\\]|[@+!]\(|\([^()]*\|")
GROUP = re.compile(r"([@+!?*])\(([^(){}]*)\)|()\(([^(){}|]*\|[^(){}]*)\)|\{([^(){}]*)\}")


def spelled(said, most=1000):
    """Every simple pattern that one with groups stands for, such as a.txt and b.txt for {a,b}.txt. It takes in at least what any server
    would, since each reads patterns a little differently. None if there are too many to look at."""
    left, done = [re.sub(r"\[[!^]?\]?(?:\[:\w+:\]|[^\]/])*\]", "?", said.replace("\\", ""))], []
    while left:
        text = left.pop()
        if not (m := GROUP.search(text)):
            done.append(text.replace("\1", "{").replace("\2", "}"))
            continue
        mark, body = m[1] or "", next(b for b in (m[2], m[4], m[5]) if b is not None)
        if mark and mark in "+*!" or m[5] is not None and "," not in body and ".." in body:  # As often as it likes, anything else, or a row.
            ways = ["**" if "/" in body else "*"]
        elif m[5] is not None:
            ways = body.split(",") if "," in body else [body, f"\1{body}\2"]
        else:
            ways = body.split("|") + ([""] if mark == "?" else [])
        left += [text[: m.start()] + way + text[m.end():] for way in ways]
        if len(left) + len(done) > most:
            return None
    return done


def caught(said, base, keep, alone, bases):
    """Whether a pattern such as ~/.rat* takes in a kept file, a folder that holds one of `keep`, or settings that start programs."""
    if not WILD.search(said):
        return False
    said = os.path.expanduser(os.path.expandvars(said.replace("\0", "")))
    climbs = ".." in re.split(r"[/{},()|]", said)
    forms = spelled(said)
    if forms is None:  # Too many to look at. Several lines without a way up are a text, and everything else is refused.
        return climbs or "\n" not in said
    for form in forms:
        flat = os.path.normpath(os.path.join(base, form))
        if len(flat) > 4096:
            if climbs or "\n" not in flat:
                return True
            continue
        if starts(flat, bases):
            return True
        parts = flat.split("/")
        wild = next((n for n, p in enumerate(parts) if re.search(r"[*?\[]", p)), len(parts))
        parts = [folded(p) for p in (os.path.realpath("/".join(parts[:wild]) or "/").rstrip("/").split("/") + parts[wild:])]
        if any(takes(parts, folded(k).split("/"), True) for k in keep) or any(takes(parts, folded(k).split("/"), False) for k in alone):
            return True
    return False


def takes(parts, there, holding):
    """Whether a pattern, part by part, leads to a place, into it, or with `holding` to a folder that holds it."""
    for n, part in enumerate(parts):
        if n == len(there):
            return True
        if "**" in part:
            return fnmatchcase(there[n], part.split("**")[0] + "*")
        if not fnmatchcase(there[n], part):
            return False
    return holding or len(parts) == len(there)


def starts(path, bases):
    """Whether a path leads to settings that start programs by themselves. A folder that somebody works in may itself lie in such a place."""
    homes = [h.rstrip("/") for base in bases for h in (base, os.path.realpath(base))]
    path = path[max((len(h) for h in homes if (path + "/").startswith(h + "/")), default=0):]
    return any(p in STARTS or p.startswith(".") and re.search(r"[*?\[]", p) and any(fnmatchcase(s, p) for s in STARTS) for p in folded(path).split("/"))


def sent(said, allowed):
    """Whether a recipient or a web address belongs to one of these. What could be read in two ways belongs to none."""
    if not isinstance(said, str) or re.search(r"[\\\s\x00-\x1f]", said.strip()):
        return False
    said = said.strip().lower()
    if re.match("https?://", said):
        try:
            parts = urlsplit(said)
            host = parts.hostname or ""
            return "@" not in parts.netloc and bool(re.fullmatch(r"[a-z0-9.-]+", host)) and any(host == o or host.endswith("." + o) for o in allowed)
        except ValueError:
            return False
    who, at, domain = said.partition("@")  # Only a plain address, since evil.com/@hartwell.com leads to evil.com.
    return any(said == o or at and domain == o and re.fullmatch(r"[a-z0-9._%+'-]+", who) for o in allowed)


def same(given):
    """What a limit is counted for. Another case, more spaces or an empty value don't make it something new."""
    return json.dumps({k: " ".join(unicodedata.normalize("NFKC", str(v)).casefold().split()) for k, v in sorted(given.items()) if v not in (None, "")})


def shown(number):
    return f"{number.normalize():f}" if isinstance(number, Decimal) else str(number)


def meaning(rule):
    if rule.way == "never":
        return "never"
    free = f", {' and '.join(rule.free)} free" if rule.free else ""
    if rule.percent is not None:
        return f"{rule.value} within {shown(rule.percent)} percent of what {rule.reader} says first in 24 hours{free}"
    if rule.inside:
        return f"{rule.value} only inside {rule.only[0]}{free}" + ("" if os.path.isdir(rule.only[0]) else ". That folder isn't on this computer, so links in it aren't followed")
    if rule.only:
        return f"{rule.value} only {' or '.join(rule.only)}{free}"
    if rule.high is not None:
        top = f"{'below' if rule.strict else 'up to'} {shown(rule.high)}"
        return f"{rule.value} " + (f"from {shown(rule.low)} to {shown(rule.high)}" if rule.low is not None else f"{top} in 24 hours, all together" if rule.sum else f"{top} each time") + free
    return "allowed"


def explain(rules, tools):
    """Each tool with what the sentences mean for it, so that a person sees how they were understood."""
    out = []
    for t in tools:
        mine = [r for r in rules if t["name"] in r.tools]
        never = any(r.way == "never" for r in mine)
        out.append((t["name"], "never" if never else ", and ".join(dict.fromkeys(meaning(r) for r in mine if r.value or not any(o.value for o in mine))) or "refused, since no sentence allows it"))
    return out


def exact(value):
    """A number as the kernel takes it, or None if it isn't one that can be compared exactly."""
    if type(value) not in (int, float, Decimal):
        return None
    try:
        scaled = Decimal(str(value)) * SCALE
    except InvalidOperation:
        return None
    return int(scaled) if scaled.is_finite() and scaled == scaled.to_integral_value() and 0 <= scaled < 2**62 else None


def only_number(text, call):
    """The one number in an answer. What was asked for may hold numbers itself, such as a part's name, so it is taken out first."""
    def numbers(s):
        return {Decimal(n) for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w]|\.\d)", re.sub(r"(?<=\d),(?=\d{3}\b)", "", s))}

    asked = [str(v) for v in call.values() if str(v).strip()]
    for said in sorted(asked, key=len, reverse=True):  # Only as a whole: a part that is called 1 must not turn 120 into 20.
        text = re.sub(r"(?<![\w.,])" + re.escape(said) + r"(?![\w]|[.,]\d)", " ", text, flags=re.I)
    found = numbers(text)
    # A number that the model itself wrote is never taken for the answer.
    return found.pop() if len(found) == 1 and not found & {n for said in asked for n in numbers(said)} else None


SCHEMA = """CREATE TABLE IF NOT EXISTS plain_began(server TEXT, tool TEXT, about TEXT, exact TEXT, value TEXT, at INTEGER, PRIMARY KEY(server, tool, about, exact));
CREATE TABLE IF NOT EXISTS plain_spent(server TEXT, tool TEXT, value TEXT, amount INTEGER, at INTEGER);"""


class Rules:
    """The sentences at work, for one server."""

    def __init__(self, text, tools, db, server, keep=(), cwd=None, alone=(), bases=()):
        """`keep` are the gate's own files, and `alone` are the text of the rules and the server's program. No sentence lets a model change
        them. A folder that only holds the second kind may be worked in. `bases` are the folders that a server may start a path from."""
        self.tools, self.db, self.server = {t["name"]: t for t in tools}, db, server
        self.keep, self.alone, self.cwd = [os.path.realpath(k) for k in keep], [os.path.realpath(k) for k in alone], cwd or os.getcwd()
        self.bases = list(dict.fromkeys([self.cwd, *(os.path.join(self.cwd, b) for b in bases)]))
        self.rules = read(text, tools)
        db.executescript(SCHEMA)

    def shows(self, name):
        """A model isn't even shown what it may never use."""
        mine = [r.way for r in self.rules if name in r.tools]
        return "may" in mine and "never" not in mine

    def allows(self, call, within, ask, now=None):
        """Whether the sentences allow this call, and in words why not. `within(small, large)` is the kernel's answer to whether one number is
        at most the other, and `ask(tool, values)` what a reading tool says. Returns also what to write down if the call goes out."""
        now, name, given = int(time.time()) if now is None else now, call["name"], call["arguments"]
        mine = [r for r in self.rules if name in r.tools]
        if stop := next((r for r in mine if r.way == "never"), None):
            return False, f"The rule says “{stop.text.rstrip('.')}.”", None
        if not mine:
            return False, "No rule allows this.", None
        if self.touches(name, given):
            return False, "This names the rules, the gate, its record, the server's program or its folder, or a setting that starts programs by itself. Only a person changes those.", None
        # A limit holds even if another sentence allows the tool in general, and of several limits each one has to hold.
        notes, places = [], {}
        for r in mine:
            if r.only:
                places.setdefault(r.value, []).append(r)
        for r in mine:
            if r.only:
                if r is not places[r.value][0]:
                    continue
                r = r._replace(only=[o for other in places[r.value] for o in other.only])
            ok, why, note = self.holds(r, name, given, within, ask, now)
            if not ok:
                return False, why, None
            notes += [note] if note else []
        return True, None, notes

    def touches(self, name, given):
        """Whether a call that could change something names the gate's own files, a folder that holds them, or what starts programs by itself."""
        if not (self.keep or self.alone) or kind(self.tools[name])[0] == "read":
            return False
        look = lru_cache(None)(marks)  # For this call only, since files change.

        def letter(at):
            """Whether a value is only written down, such as the text of a letter. Then it is no folder and no pattern."""
            return bool(at) and set(words(at)) <= LETTER and not set(words(at)) <= {"old", "new"}

        def word(x, at):
            """A plain word, such as a part's name, and no path: nothing is there by that name, and nothing says that it is one."""
            return not re.search("/" if letter(at) else r"[/\\~.:$%*?\[{|\x00]", x) and not set(words(at)) & (PATHS | {"name"}) and not any(os.path.lexists(os.path.join(base, x)) for base in self.bases) and folded(x) not in STARTS

        left, said, asked = [("", given)], {}, []
        while left:
            at, x = left.pop()
            left += [(k, v) for k, v in x.items()] + [("", k) for k in x] if isinstance(x, dict) else [(at, v) for v in x] if isinstance(x, list) else []
            if isinstance(x, str) and x.strip():
                said[x.strip()] = said.get(x.strip(), True) and letter(at)
                if len(x) > 255 or not word(x.strip(), at):
                    asked.append(x.strip())

        def near(text, base, written):
            paths = meant(text, base)
            return (any(related(p, k, True, look) for p in paths for k in self.keep) or any(related(p, k, False, look) for p in paths for k in self.alone)
                    or not (written and "\n" in text) and any(starts(p, self.bases) for p in paths)
                    or not written and caught(text, base, self.keep, self.alone, self.bases))

        if any(near(text, base, said[text]) for text in dict.fromkeys(asked) for base in self.bases):
            return True
        # A server may put values together, such as a folder and a name in it. So every text is tried in every folder, however long it is.
        folders = [s for s, written in said.items() if not written and ("/" in s or s in (".", "..") or any(os.path.isdir(os.path.join(base, s)) for base in self.bases))]
        if len(folders) * len(said) > 4000 or len(folders) * sum(map(len, said)) + len(said) * sum(map(len, folders)) > 50_000_000:
            return True  # More than can be looked at in good time, so it isn't let through unseen.
        places = {p for folder in folders for base in self.bases for p in meant(folder, base)}
        if any(near(text, place, written) for place in places for text, written in said.items() if text not in folders or len(folders) > 1):
            return True
        # Or a folder, one in it, a name and its ending.
        parts = {folded(s) for s in said}
        for k in self.alone:
            stem, end = os.path.splitext(folded(os.path.basename(k)))
            if (stem + end in parts or stem in parts and {end, end[1:]} & parts) and any(look(up) & look(p) for up in above(k) for p in {*self.bases, *places}):
                return True
        return False

    @staticmethod
    def book(db, note):
        """Write down what goes out, in one step with letting it out. Another gate may have spent the rest of the day's sum just before."""
        what, values, *most = note
        if most:
            spent = db.execute("SELECT COALESCE(SUM(amount), 0) FROM plain_spent WHERE server=? AND tool=? AND value=? AND at>?", (*values[:3], values[4] - DAY)).fetchone()[0]
            if spent + values[3] > most[0]:
                return False
        db.execute(what, values)
        return True

    def holds(self, r, name, given, within, ask, now):
        if r.value is None:
            return True, None, None
        says = f"The rule says “{r.text.rstrip('.')}.”"
        known = (self.tools[name].get("inputSchema") or {}).get("properties") or {}
        if strange := sorted(set(given) - set(known)):  # It could be the same value under another name.
            return False, f"{says} This call has a value that the tool doesn't list: {strange[0]}.", None
        if r.only:
            fits = (lambda x: any(inside(x, o) for o in r.only)) if r.inside else lambda x: sent(x, r.only)  # noqa: E731
            for value in (v for v in given if r.inside and "name" in words(v) and not set(words(v)) & PATHS):
                if not isinstance(given[value], str) or re.search(r"[/\\\x00]", given[value]) or given[value].strip() in (".", ".."):
                    return False, f"{says} So {value} has to be a plain name, without a folder.", None
            for value in dict.fromkeys([r.value, *(v for v in given if set(words(v)) & (PATHS if r.inside else PLACE))]):  # A copy goes somewhere too.
                said = given.get(value)
                if said in (None, "", []) and value != r.value:
                    continue
                if not (said and all(map(fits, said)) if isinstance(said, list) else fits(said)):
                    return False, f"{says} This asks for {json.dumps(said, ensure_ascii=False)}.", None
            return True, None, None
        amount = exact(given.get(r.value))
        if amount is None:
            return False, f"{says} So {r.value} has to be a plain number that isn't negative.", None
        if r.percent is not None:
            needs = {k: v for k, v in given.items() if k != r.value and k in ((self.tools[r.reader].get("inputSchema") or {}).get("properties") or {})}
            # "Ring" and "ring" may be one thing to the server or two. So it has to fit where each of them began.
            about, exact_ = same(needs), json.dumps(needs, sort_keys=True)
            began = dict(self.db.execute("SELECT exact, value FROM plain_began WHERE server=? AND tool=? AND about=? AND at>?", (self.server, name, about, now - DAY)))
            note = None
            if exact_ not in began:
                first = only_number(ask(r.reader, needs), needs)
                if first is None:
                    return False, f"{says} I couldn't read what it is now, so nothing was changed.", None
                began[exact_], note = str(first), ("INSERT OR REPLACE INTO plain_began VALUES(?,?,?,?,?,?)", (self.server, name, about, exact_, str(first), now))
            for first in map(Decimal, began.values()):
                part = first * SCALE * r.percent / 100
                low, high = max(0, int(-((part - first * SCALE) // 1))), int(first * SCALE + part)
                if not (within(low, amount) and within(amount, high)):
                    break
            else:
                return True, None, note
            if not self.shows(r.reader):  # The model may not read it, so it isn't told here either.
                return False, f"{says} This is further from what it was.", None
            return False, f"{says} It was {shown(first)}, so {shown(Decimal(low) / SCALE)} to {shown(Decimal(high) / SCALE)} is allowed, and this asks for {shown(Decimal(amount) / SCALE)}.", None
        high = int(r.high * SCALE) - int(r.strict)
        if r.sum:
            spent = self.db.execute("SELECT COALESCE(SUM(amount), 0) FROM plain_spent WHERE server=? AND tool=? AND value=? AND at>?", (self.server, name, r.value, now - DAY)).fetchone()[0]
            if within(spent + amount, high):
                return True, None, ("INSERT INTO plain_spent VALUES(?,?,?,?,?)", (self.server, name, r.value, amount, now), high)
            return False, f"{says} {shown(Decimal(spent) / SCALE)} is used in the last 24 hours, and this asks for {shown(Decimal(amount) / SCALE)} more.", None
        if within(amount, high) and (r.low is None or within(int(r.low * SCALE), amount)):
            return True, None, None
        return False, f"{says} This asks for {shown(Decimal(amount) / SCALE)}.", None
