"""Local passage search and literal citation checks for the document library."""

from collections import Counter, OrderedDict
import json
import math
import re
import sqlite3
import unicodedata

__all__ = ["SCHEMA", "index", "forget", "search", "passage", "check"]

# Never reuse a citation after a document is replaced.
SCHEMA = """
CREATE TABLE IF NOT EXISTS passages(
    id INTEGER PRIMARY KEY AUTOINCREMENT, document INTEGER NOT NULL, page INTEGER NOT NULL,
    start INTEGER NOT NULL, end INTEGER NOT NULL, heading TEXT NOT NULL, quality REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS passage_document ON passages(document);
CREATE VIRTUAL TABLE IF NOT EXISTS passage_words USING fts5(title, body);
CREATE VIRTUAL TABLE IF NOT EXISTS passage_places USING fts5vocab(passage_words, instance);
CREATE VIRTUAL TABLE IF NOT EXISTS passage_vocabulary USING fts5vocab(passage_words, row);
"""
_secure = sqlite3.sqlite_version_info >= (3, 42)
if _secure:
    SCHEMA += "INSERT INTO passage_words(passage_words,rank) VALUES('secure-delete',1);\n"


def forget(db, document):
    removed = db.execute("DELETE FROM passage_words WHERE rowid IN (SELECT id FROM passages WHERE document=?)",
                         (document,))
    db.execute("DELETE FROM passages WHERE document=?", (document,))
    # Older FTS5 keeps deleted terms in shadow tables until a rebuild.
    if removed.rowcount and not _secure:
        db.execute("INSERT INTO passage_words(passage_words) VALUES('rebuild')")


def _heading(line, first, before_table):
    if len(line) > 120 or len(line.split()) > 14 or line.endswith((".", "?", "!", ";")):
        return False
    if line.startswith("#") or line.endswith(":") or re.match(r"^\d+(?:\.\d+)*[.)]?\s+[A-Z]", line):
        return True
    return not before_table and (line.isupper() or line.istitle()
                                 or first and line[0].isupper() and len(line.split()) <= 7)


def _row(line):
    if re.search(r"\||\t|[^.!?\s] {2,}\S", line):
        return True
    # PDF extraction may leave only single spaces between measured values.
    return (not line.endswith((".", "?", "!")) and
            bool(re.search(r"(?<!\S)[+-]?\d\S*\s+.*?(?<!\S)[+-]?\d", line)))


def _blocks(text):
    """Prefer a paragraph break. A row with columns stays intact even if unusually long."""
    paragraph = []
    first = True
    lines = re.finditer(r"[^\r\n]*(?:\r\n?|\n|$)", text)
    line = next(lines)
    row = _row(line[0].strip())
    while line:
        raw = line[0]
        value = raw.strip()
        following = next(lines, None)
        next_row = bool(following and _row(following[0].strip()))
        # A title-cased column header belongs with the rows and the preceding context.
        title = value and not row and _heading(value, first, next_row and line.start() > 0)
        first = not value
        if (not value or row or title) and paragraph:
            yield paragraph[0], paragraph[-1], "", False
            paragraph.clear()
        if value:
            start = line.start() + len(raw) - len(raw.lstrip())
            end = start + len(value)
            if row or title:
                yield start, end, value if title else "", bool(row)
            else:
                paragraph.extend((start, end))
        line, row = following, next_row


def _passages(text, most=220):
    """Where to cut: at headings and paragraphs, with at most `most` words each. The other two lengths keep their share of it."""
    least, aim, back = most * 80 // 220, most * 180 // 220, most * 34 // 220
    heading = ""
    size = 0
    for left, right, title, row in _blocks(text):
        words = list(re.finditer(r"\S+", text[left:right]))
        if size and (title or (row or size >= least) and size + len(words) > most):
            yield start, end, heading
            size = 0
        if title:
            heading = title
        if not size:
            start = left
        offset = 0
        while not row and size + len(words) - offset > most:
            remaining = size + len(words) - offset
            cut = offset + min(aim, remaining // 2) - size
            for i in range(cut, max(offset, cut - back), -1):
                if words[i - 1][0].endswith((".", "?", "!")) and size + i - offset >= least:
                    cut = i
                    break
            yield start, left + words[cut - 1].end(), heading
            offset, start, size = cut, left + words[cut].start(), 0
        size += len(words) - offset
        end = right
    if size:
        yield start, end, heading


_stop = set("""a an the and or for on of in at with from this that there those about after before by
              to do does did is was are were be been can could may must should would how when where
              what which why who i we you me my our it its them they us please find show tell get
              have has had if into per as much many often long under any these their your then than
              up out off so just still now here got need want like also really""".split())
_dash = str.maketrans("‐‑‒–—−", "------")
_token = re.compile(r"[^\W_]+(?:\.\d+)?(?:-[^\W_]+(?:\.\d+)?)*")
_standard = re.compile(r"\b(ams|iso|astm|din|sae|ansi|en|jis)\s+(?=\d)", re.I)


def _stem(word):
    if len(word) > 4 and word.endswith(("ies", "ied")):
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "xes", "sses")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    if (len(word) > 5 and word.endswith("ing") or
            len(word) > 4 and word.endswith("ed") and not word.endswith("eed")):
        word = word[:-3] if word.endswith("ing") else word[:-2]
        if word[-1] == word[-2] and word[-1] in "bdgmnprt":
            word = word[:-1]
    if len(word) > 3 and word.endswith("e"):
        word = word[:-1]
    return word


def _terms(text):
    text = unicodedata.normalize("NFKC", text).translate(_dash).casefold()
    text = re.sub(r"(?<=[a-z])-[ \t]*[\r\n]+\s*(?=[a-z])", "", text)
    text = re.sub(r"['’](?:s|re|ve|ll|d|m|t)\b", "", text)
    for token in _token.findall(_standard.sub(r"\1", text)):
        if any(c.isdigit() for c in token):
            yield token.replace("-", "").replace(".", "decimal")
        else:
            for word in token.split("-"):
                if word not in _stop:
                    stem = _stem(word)
                    if stem not in _stop:
                        yield stem


# Query only. Keep the index, observed word frequencies and phrase matches literal.
_related = {}
for _group in (
    "late delay overdue", "penalty deduction deduct", "ship shipment delivery deliver",
    "price cost", "contract agreement", "warranty guarantee", "cancel terminate termination",
    "batch lot", "jig fixture", "inspect inspection check", "calibrate calibration",
    "reject rejection", "tight tighten torque", "vibrate vibration shake",
    "glue adhesive epoxy", "temperature temp hot", "wood wooden timber",
    "drawing print blueprint", "quality qa", "gauge gage indicator",
):
    _family = tuple(_terms(_group))
    for _word in _family:
        _related[_word] = tuple(t for t in _family if t != _word)


# A question often asks for a number, and the unit tells which: "how hot" is answered in degrees, "how long" in hours or days.
_measures = [(set(_terms(words)), re.compile(asks or r"(?!)", re.I), re.compile(r"(?<![\w.])" + has, re.I)) for words, asks, has in (
    ("temperature temp hot cold warm heat degree", "", r"-?\d[\d.,]* ?(?:°|degrees?\b)"),
    ("torque tight tighten", "", r"\d[\d.,]* ?(?:n ?[·⋅.-]? ?m|ft[·-]lbs?|lbf[·-]ft)\b"),
    ("pressure load strength", "", r"\d[\d.,]* ?(?:bar|psi|[kmg]?pa)\b"),
    ("weight weigh heavy", "", r"\d[\d.,]* ?(?:[km]?g|lbs?|ounces?|oz|tons?|tonnes?)\b"),
    ("speed", "", r"\d[\d.,]* ?(?:rpm|m/min|km/h|mph|m/s)\b"),
    ("size width length depth height thickness diameter gap distance wide deep thick tall", r"\bhow far (?!ahead)",
     r"\d[\d.,]* ?(?:[mcµk]?m|inch(?:es)?|in|feet|ft|miles?)\b"),
    ("price cost fee pay charge expensive", r"\bhow much\b", r"(?:[$€£¥] ?\d|\d[\d.,]* ?(?:dollars?|euros?|pounds?|cents?|usd|eur|gbp)\b)"),
    ("deadline duration", r"\bhow (?:long|soon|fast|quickly|often|old|late|far ahead)\b|\bwhen\b|\bwhat time\b",
     r"(?:\d[\d.,]*|one|two|three|four|five|six|seven|eight|nine|ten|twelve)[ -](?:seconds?|minutes?|min|hours?|hrs?|h|days?|weeks?|months?|years?)\b|\d?\d:\d\d\b"),
)]


def _code(term):
    return any(c.isdigit() for c in term) and not term.replace("decimal", "").isdigit()


def _quality(words):
    if len(words) < 6:
        return 1.0
    peak = max(Counter(words).values())
    pairs = set(zip(words, words[1:]))
    return min(1.0, (2 + len(words) * .12) / peak, 1.4 * len(pairs) / (len(words) - 1))


def index(db, document, most=220):
    forget(db, document)
    for page, text in db.execute("SELECT page,text FROM pages WHERE document=? ORDER BY page", (document,)):
        for start, end, heading in _passages(text, most):
            words = list(_terms(text[start:end]))
            ident = db.execute("INSERT INTO passages(document,page,start,end,heading,quality) VALUES(?,?,?,?,?,?)",
                               (document, page, start, end, heading, _quality(words))).lastrowid
            db.execute("INSERT INTO passage_words(rowid,title,body) VALUES(?,?,?)",
                       (ident, " ".join(_terms(heading)), " ".join(words)))


def passage(db, ident, documents):
    row = db.execute("""
        SELECT p.id,p.document,p.page,p.start,p.end,p.heading,
               substr(s.text,p.start+1,p.end-p.start) FROM passages p
        JOIN pages s ON s.document=p.document AND s.page=p.page
        WHERE p.id=? AND p.document IN (SELECT value FROM json_each(?))
    """, (ident, json.dumps(documents))).fetchone()
    if row:
        ident, document, page, start, end, heading, text = row
        # Return just the indexed window to Python. SQLite text functions stop
        # at a NUL, so retain Python slicing for affected imported pages.
        if len(text) != end - start:
            full = db.execute("SELECT text FROM pages WHERE document=? AND page=?", (document, page)).fetchone()[0]
            text = full[start:end]
        return dict(passage=ident, document=document, page=page, start=start, end=end,
                    heading=heading, text=text, score=0.0)


def _contender(db, terms, documents, method):
    """Exhaustive lexical baselines. Even corpus statistics must omit inaccessible documents."""
    if method not in ("bm25", "likelihood"):
        raise ValueError("Unknown search method.")
    wanted = set(terms)
    frequency, occurrences, rows = Counter(), Counter(), []
    total = count = 0
    for ident, document, body in db.execute("""
        SELECT p.id,p.document,w.body FROM passages p JOIN passage_words w ON w.rowid=p.id
        WHERE p.document IN (SELECT value FROM json_each(?))
    """, (json.dumps(documents),)):
        words = body.split()
        total += len(words)
        count += 1
        found = Counter(w for w in words if w in wanted)
        if found:
            rows.append((ident, document, len(words), found))
            frequency.update(found.keys())
            occurrences.update(found)
    for ident, document, length, hits in rows:
        if method == "bm25":
            norm = 1.2 * (.25 + .75 * length * count / total)
            score = sum(math.log((count + 1) / (frequency[t] + .5)) * 2.2 * n / (n + norm)
                        for t, n in hits.items())
        else:
            # Dirichlet smoothing, ignoring terms absent from the whole visible collection.
            score = sum(math.log((hits[t] + 1000 * occurrences[t] / total) / (length + 1000))
                        for t in terms if occurrences[t])
        yield score, ident, document


# What a word is worth in the whole document, where the document begins, beside its neighbour, in a heading, and as a related word.
# Settled on 250 questions, then tried once on 400 others: docs/SEARCH.md.
_document, _opening, _neighbour, _title, _alike = .7, .7, .3, .5, .6


def _rare(hits, many):
    return math.log(1 + (many - hits + .5) / (hits + .5))


def _often(times, length=1.0):
    """More of the same word adds less each time, and a long text has more of every word."""
    return times * 2.2 / (times + 1.2 * (.25 + .75 * length))


def search(db, query, documents, limit=6, method="current"):
    """The passages that fit best. A word counts by how rare it is among what this reader may see, or a hidden document would move
    the others. A passage alone is too short to tell what it is about, so its document counts too, above all how that begins."""
    if not documents or limit <= 0:
        return []
    terms = list(dict.fromkeys(_terms(query[:8192])))[:48]
    if not terms:
        return []
    if method != "current":
        return _results(db, _contender(db, terms, documents, method), limit)
    scope = json.dumps(documents)
    letters = {document: (many, long) for document, many, long in db.execute("""
        SELECT document,count(*),sum(end-start) FROM passages WHERE document IN (SELECT value FROM json_each(?)) GROUP BY document""", (scope,))}
    if not letters:
        return []
    passages, whole = (sum(column) for column in zip(*letters.values()))
    # Below some 40 words, a text isn't more to the point for being shorter.
    few = 250
    usual, long = max(few, whole / passages), max(few, whole / len(letters))

    def places(term):
        """Each visible passage with this word: its document, how often it has it, whether it opens the document, length, quality."""
        return {row[0]: row[1:] for row in db.execute("""
            SELECT v.doc,p.document,count(*)-?*sum(v.col='title'),p.page=1 AND p.start<600,p.end-p.start,p.quality
            FROM passage_places v JOIN passages p ON p.id=v.doc
            WHERE v.term=? AND p.document IN (SELECT value FROM json_each(?)) GROUP BY v.doc""", (1 - _title, term, scope))}

    def count(found, here, about, share=1.0):
        times, opening = Counter(), Counter()
        rare = share * _rare(len(found), passages)
        for ident, (document, n, opens, size, quality) in found.items():
            here[ident] += rare * _often(n, max(few, size) / usual) * quality
            times[document] += n
            if opens:
                opening[document] += n
        for part, value, length in ((times, _document, True), (opening, _opening, False)):
            rare = share * value * _rare(len(part), len(letters))
            for document, n in part.items():
                about[document] += rare * _often(n, max(few, letters[document][1]) / long if length else 0)

    here, about, hits, home, good = Counter(), Counter(), {}, {}, {}
    for term in terms:
        hits[term] = places(term)
        count(hits[term], here, about)
        home.update((ident, row[0]) for ident, row in hits[term].items())
        good.update((ident, row[4]) for ident, row in hits[term].items())
    extra = Counter()
    for term in terms:
        for other in _related.get(term, ()):
            if other not in hits:
                found = {ident: row for ident, row in places(other).items() if ident not in hits[term]}
                count(found, extra, about, _alike)
                home.update((ident, row[0]) for ident, row in found.items())
                good.update((ident, row[4]) for ident, row in found.items())
    here.update(extra)
    ranked = sorted(((value + about[home[ident]], ident) for ident, value in here.items()), key=lambda r: (-r[0], r[1]))

    codes = {term for term in terms if _code(term)}
    prefixes = {re.match(r"[a-z]+", t)[0] for t in codes if t[0].isalpha() and t.isascii()}
    # A generic instruction can help, but don't substitute SP-070 for SP-007.
    other = re.compile(r"\b(?:" + "|".join(sorted(prefixes)) + r")\d") if prefixes else None
    pairs = [" " + a + " " + b + " " for a, b in zip(terms, terms[1:])]
    first = ranked[:300]
    body = {}
    if pairs or other:
        body = {ident: f" {title} . {words} " for ident, title, words in db.execute(
            "SELECT rowid,title,body FROM passage_words WHERE rowid IN (SELECT value FROM json_each(?))", (json.dumps([ident for _, ident in (ranked if other else first)]),))}
    beside = Counter()
    for pair in pairs:
        have = [ident for _, ident in first if pair in body[ident]]
        for ident in have:
            beside[ident] += _neighbour * _rare(len(have), passages) * good[ident]
    asked = [(words.intersection(terms), has) for words, asks, has in _measures if words.intersection(terms) or asks.search(query)]
    if asked:
        text = dict(db.execute("""SELECT p.id,substr(s.text,p.start+1,p.end-p.start) FROM passages p JOIN pages s ON s.document=p.document AND s.page=p.page
            WHERE p.id IN (SELECT value FROM json_each(?))""", (json.dumps([ident for _, ident in first]),)))
        for words, has in asked:  # A place that has the word itself needs no unit to show that it is about it.
            have = [ident for _, ident in first if not any(ident in hits[w] for w in words) and has.search(text[ident])]
            for ident in have:
                beside[ident] += _alike * _rare(len(have), passages) * good[ident]
    exact = ranked[0][0] + sum(beside.values()) + 1 if ranked else 0
    out = []
    for value, ident in ranked:
        same = sum(ident in hits[code] for code in codes)
        if same or not other or not other.search(body[ident]):
            out.append((value + beside[ident] + same * exact, ident, home[ident]))
    return _results(db, out, limit)


def _results(db, ranked, limit):
    results, seen = [], set()
    for score, ident, document in sorted(ranked, key=lambda r: (-r[0], r[1])):
        # Scope each lookup to the visible document that produced this candidate.
        item = passage(db, ident, [document])
        if item:
            # Even identical token sets can swap two readings or differ in unit case.
            key = item["heading"], item["text"]
            if key in seen:
                continue
            seen.add(key)
            item["score"] = score
            results.append(item)
            if len(results) >= limit:
                break
    return results


_citation = re.compile(r"\[(\d{1,19})\]")
_item = re.compile(r"^\s*(?:\d+[.)]|\(\d+\))\s+(?=[^\s\[])")
_end = re.compile(r"""[.?!]+[”"’']?(?=\s|\[|$)(?:\s*\[\d+\][.,;]?)*""")
_quote = re.compile(r'''"([^"]+)"|“([^”]+)”|‘([^’]+)’|(?<!\w)'([^']+)'(?!\w)''')
_months = "january february march april may june july august september october november december".split()
_month = r"(?:" + "|".join(_months + [m[:3] for m in _months] + ["sept"]) + r")\.?"
_day = r"\d{1,2}(?:st|nd|rd|th)?"
_date = rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|(?:{_month} +{_day}|{_day} +{_month}),? +\d{{4}})\b"
_number = r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
_unit = (r"(?:N\s*[·⋅.-]?\s*m|k?N/mm[²2]|[cmkµμ]?m(?:/[sh]²?|[²³])?|[kMG]?Pa|bar|psi|PSI|rpm|RPM|"
         r"[kM]?Hz|dB|°\s*[CF]|°|%|ppm|[mkµμ]?g(?:/[cm]?m[²³23])?|[mk]?L(?:/min)?|VDC|VAC|[mk]?[WVA]|"
         r"kWh|k?N|ft[·-]lbs?|lbf[·-]ft|ft|lbs?|oz|inches|inch|ms|s|secs?|seconds?|min(?:ute)?s?|"
         r"h|hrs?|hours?|days?|weeks?|months?|years?|cycles?)(?!\w)")
_measure = (rf"(?P<first>{_number})(?:\s*(?P<unit>{_unit}))?"
            rf"(?:\s*(?:-|to\b)\s*(?P<last>{_number})(?:\s*(?P<final>{_unit}))?)?(?!\w|-+[A-Za-z])")
_part = (r"(?:(?i:ams|iso|astm|din|sae|ansi|en|jis) +\d+|(?:[A-Za-z]+-)*[A-Za-z]+-?\d+|\d+-?[A-Za-z]+)"
         r"(?:[A-Za-z0-9]|\.\d|[-/][A-Za-z0-9])*(?!\w)")
_literal = re.compile(rf"(?<!\w)(?:(?P<date>(?i:{_date}))|{_measure}|(?P<part>{_part})|{_unit})")


def _sentences(answer):
    for line in answer.splitlines():
        start = 0
        quotes = iter(_quote.finditer(line))
        quote = next(quotes, None)
        for end in _end.finditer(line):
            while quote and quote.end() <= end.start():
                quote = next(quotes, None)
            if quote and quote.start() < end.start() and end.end() < quote.end():
                continue
            text = line[start:end.end()].strip()
            if re.fullmatch(r"\d+\.", text) or re.search(rf"\b{_month}\.$", text, re.I):
                continue
            if text:
                yield text
            start = end.end()
        if line[start:].strip():
            yield line[start:].strip()


def _value(number):
    number = number.replace(",", "").lstrip("+")
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return re.sub(r"^(-?)\.", r"\g<1>0.", number) or "0"


def _units(unit):
    return re.sub(r"[ ·⋅.-]", "", unit or "")


def _phrase(text):
    text = " ".join(text.translate(_dash).split())
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"(?<![\w.])\.(?=\d)", "0.", text)
    return re.sub(r"N\s*[·⋅.-]?\s*m\b", "Nm", text)


def _facts(text):
    text = " ".join(_citation.sub(" ", text).translate(_dash).split())
    for quote in _quote.finditer(text):
        value = next(group for group in quote.groups() if group is not None)
        yield ("quote", _phrase(value)), quote[0]

    for match in _literal.finditer(text):
        literal = match[0]
        if match["date"]:
            numbers = re.findall(r"\d+", literal)
            if len(numbers) == 3:
                key = literal
            else:
                month = re.search(_month, literal, re.I)[0][:3].lower()
                n = [m[:3] for m in _months].index(month) + 1
                key = f"{numbers[1]}-{n:02}-{int(numbers[0]):02}"
            yield ("date", key), literal
        elif match["first"]:
            first, unit, last, final = match.group("first", "unit", "last", "final")
            if last:
                yield ("range", _value(first), _units(unit or final), _value(last), _units(final)), literal
            else:
                yield ("number", _value(first), _units(unit)), literal
        elif match["part"]:
            yield ("part", literal.replace(" ", "").upper()), literal
        elif len(literal) > 1:
            yield ("unit", _units(literal)), literal


def _evidence(item):
    text = item.get("heading", "") + "\n" + item["text"]
    keys = {key for key, _ in _facts(text)}
    for key in list(keys):
        if key[0] in ("number", "range"):
            for value, unit in zip(key[1::2], key[2::2]):
                keys.add(("number", value, ""))
                keys.add(("number", value, unit))
                keys.add(("unit", unit))
    return _phrase(text), keys


def check(answer, passages, strict=False):
    """Check literal evidence only. Cannot detect negation, a wrong subject or other changes of meaning."""
    evidence = {item["passage"]: _evidence(item) for item in passages}
    sentences, unknown = [], []
    for text in _sentences(answer):
        cited = list(dict.fromkeys(map(int, _citation.findall(text))))
        unknown.extend(i for i in cited if i not in evidence and i not in unknown)
        facts = list(_facts(_item.sub("", text)))
        sources = [evidence[i] for i in cited if i in evidence]
        state, why = "plain", ""
        if facts and not cited:
            state, why = "uncited", "No citation for " + facts[0][1]
        elif facts:
            state = "found"
            for key, literal in facts:
                if key[0] == "quote":
                    pattern = r"(?<!\w)" + re.escape(key[1]) + r"(?!\w)"
                    found = any(re.search(pattern, source) for source, _ in sources)
                else:
                    found = any(key in keys for _, keys in sources)
                if not found:
                    state, why = "missing", literal + " was not found in the cited passages."
                    break
        if strict and state not in ("missing", "uncited"):
            if not sources or any(i not in evidence for i in cited):
                state, why = "uncited", "A source for this sentence is missing."
            else:
                words = list(_terms(_citation.sub("", text)))
                source_words = set().union(*(set(_terms(source)) for source, _ in sources))
                names = re.findall(r"\b[A-Z][a-z]+(?:[ -][A-Z][a-z]+)+\b", text)
                for name in names:
                    if not any(name in source for source, _ in sources):
                        state, why = "missing", name + " was not found in the cited passages."
                        break
                if state == "plain":
                    if words and all(w in source_words for w in words):
                        state = "found"
                    else:
                        state, why = "missing", "Check the wording against the cited passages."
        sentences.append(dict(text=text, cited=cited, state=state, why=why))
    return dict(sentences=sentences, unknown=unknown)


def _apart(a, b, most):
    """How many letters have to change, go, come or swap places to make one word of the other, or None if more than `most`."""
    before, last = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        now = [i]
        for j, y in enumerate(b, 1):
            now.append(min(now[-1] + 1, last[j] + 1, last[j - 1] + (x != y)))
            if before and j > 1 and x == b[j - 2] and y == a[i - 2]:
                now[j] = min(now[j], before[j - 2] + 1)
        if min(now) > most:
            return None
        before, last = last, now
    return last[-1] if last[-1] <= most else None


def meant(db, query, documents):
    """For each word of a search that no visible document has, the word closest to it that one has, as (typed, found). Never for part
    numbers: there a different sign is a different part."""
    scope, out = json.dumps(list(documents)), []
    seen = lambda term: db.execute("SELECT p.document, p.page, p.start, p.end FROM passage_places v JOIN passages p ON p.id=v.doc WHERE v.term=? AND p.document IN (SELECT value FROM json_each(?)) LIMIT 1", (term, scope)).fetchone()  # noqa: E731
    for word in dict.fromkeys(re.findall(r"[^\W\d_]{5,}", query)):
        for term in list(_terms(word))[:1]:
            if len(term) < 3 or any(seen(t) for t in (term, *_related.get(term, ()))):
                continue
            most, near_, best = 1 if len(word) < 8 else 2, [], []
            for other, times in db.execute("SELECT term, doc FROM passage_vocabulary WHERE length(term) BETWEEN ? AND ?", (len(term) - most, len(term) + most)):
                if other.isalpha() and (other[0] == term[0] or other[:2] in (term[1:3], term[1::-1]) or other[1:3] in (term[:2], term[1:3])):
                    far = _apart(term, other, most)
                    if far:
                        near_.append((far, -times, other))
            for _, times, other in sorted(near_)[:12]:
                if place := seen(other):  # As it is written there, since the index holds only the stems.
                    text = db.execute("SELECT substr(text, ?, ?) FROM pages WHERE document=? AND page=?", (place[2] + 1, place[3] - place[2], place[0], place[1])).fetchone()[0]
                    written = next((w for w in re.findall(r"[^\W\d_]+", text) if other in _terms(w)), None)
                    if written:
                        best.append((_apart(word.lower(), written.lower(), 9) or 9, times, written if written.isupper() and word.isupper() else written.lower()))
            if best:
                out.append((word, min(best)[2]))
    return out


def near(db, query, names):
    """The places in the documents that come closest to a question, word for word, and which of its words they don't have.

    Nothing here claims that a place answers the question: that takes a reader. What is measured is how much of the question it has,
    where a word that few passages have counts more. A place with less than a third of it isn't shown. Names must be limited to visible documents."""
    asked = OrderedDict()
    for word in re.findall(r"[^\W_][^\s?!,;:()\"“”]*", query):
        for term in _terms(word):
            asked.setdefault(term, word.strip(".'’"))
    # "M4s" are several M4.
    asked = OrderedDict((t[:-1] if re.fullmatch(r"[a-z]+\d+s", t) else t, w) for t, w in asked.items())
    if not asked:
        return []
    marks = json.dumps(list(names))
    many = db.execute("SELECT count(*) FROM passages WHERE document IN (SELECT value FROM json_each(?))", (marks,)).fetchone()[0]
    weight = {}
    for term in asked:
        have = db.execute("SELECT count(*) FROM passage_words w JOIN passages p ON p.id=w.rowid WHERE passage_words MATCH ? AND p.document IN (SELECT value FROM json_each(?))", ('"' + term + '"', marks)).fetchone()[0]
        weight[term] = 1 + math.log((1 + many) / (1 + have))
    whole = sum(weight.values())
    has = lambda words: {t for t in asked if t in words or any(r in words for r in _related.get(t, ()))}  # noqa: E731
    found = []
    for hit in search(db, " ".join(asked), list(names), limit=4):
        about = has(set(_terms(names[hit["document"]].rsplit(".", 1)[0] + " " + hit["heading"])))
        parts = [s for s in _sentences(hit["text"]) if s.strip() and s.strip() != hit["heading"]]
        words = [has(set(_terms(s))) for s in parts]
        best = None
        for i in range(len(parts)):  # The fewest sentences, side by side, that have the most of the question.
            for j in range(i + 1, min(len(parts), i + 3) + 1):
                got = set().union(*words[i:j])
                worth = sum(weight[t] for t in got) - .3 * (j - i) - .001 * sum(map(len, parts[i:j]))
                if got and (best is None or worth > best[0]):
                    best = worth, i, j, got
        if not best:
            continue
        got = best[3] | about
        share = sum(weight[t] for t in got) / whole
        if share < 1 / 3:
            continue
        quote = " ".join(s.strip() for s in parts[best[1]:best[2]])
        at = hit["start"] + max(0, hit["text"].find(parts[best[1]].strip()))
        found.append(dict(document=hit["document"], name=names[hit["document"]], page=hit["page"], passage=hit["passage"], heading=hit["heading"], quote=quote[:600], share=round(share, 3), missing=[w for t, w in asked.items() if t not in got], of=len(asked), start=at, end=at + len(quote)))
    found.sort(key=lambda f: -f["share"])
    return [f for f in found if f["share"] >= .75 * found[0]["share"]][:2]


def answer(db, query, names):
    """Show distinct matching sentences without choosing between competing claims. Names must be limited to visible documents."""
    terms = set(_terms(query))
    found = {}
    for hit in search(db, query, list(names), limit=12):
        for sentence in _sentences(hit["text"]):
            if not terms or not terms <= set(_terms(sentence)) or _citation.search(sentence):
                continue
            if len(sentence) > 1200 or sentence.strip() == hit["heading"]:
                continue
            cited = sentence.rstrip(".") + f' [{hit["passage"]}].'
            checked = check(cited, [hit], strict=True)
            if checked["unknown"] or not checked["sentences"] or any(s["state"] != "found" for s in checked["sentences"]):
                continue
            at = hit["start"] + max(0, hit["text"].find(sentence))
            found.setdefault(sentence, dict(passage=hit["passage"], document=hit["document"],
                                            name=names[hit["document"]], page=hit["page"], quote=sentence, start=at, end=at + len(sentence)))
            if len(found) == 3:
                break
        if len(found) == 3:
            break
    if not found:
        return {"text": "The documents don’t say.", "sources": []}
    return {"text": next(iter(found)) if len(found) == 1 else "Compare the matching passages.",
            "sources": list(found.values())}
