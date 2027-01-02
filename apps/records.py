"""What every part of the company's records shares: reading a value that someone typed, and finding the record that they mean."""

import csv
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import functools
import io
import json
from pathlib import Path
import re
import unicodedata

MOST = 10**9  # The largest price in whole units and the largest quantity.
MONEY = 10**13  # The largest order, in cents. The sum of 900,000 of them still fits into the 64 bits that SQLite adds with.


class Refused(ValueError):
    """Something the person or the assistant can put right. The text says how."""


def rows(db, sql, *values):
    return [dict(row) for row in db.execute(sql, values)]


def text(value, what, most=120, needed=True):
    value = "" if value is None else value
    if not isinstance(value, str):
        raise Refused(f"{what} has to be text.")
    value = " ".join(value.split())
    if needed and not value:
        raise Refused(f"{what} is missing.")
    if len(value) > most:
        raise Refused(f"{what} is longer than {most} characters.")
    return value


def whole(value, what, least=0):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,12}", value.strip()):
        value = int(value)
    if type(value) is not int or not least <= value <= MOST:
        raise Refused(f"{what} has to be a whole number, {least} or more.")
    return value


def plain(values):
    """Numbers as people and programs write them, 1,234.50 or 1.234,50 or 1 234,50, all written as 1234.50.

    Together they show which mark stands before the decimals. If nothing settles that, nobody guesses. What isn't a number stays as it is.
    """
    known, found, open_ = [], set(), None
    for value in values:
        said = re.sub(r"(?<=\d)[\s\u00a0\u202f'\u2019](?=\d{3}(?!\d))", "", value.strip())
        whole_, marks = re.fullmatch(r"-?\d+(?:[.,]\d+)*", said), re.findall(r"[.,]", said)
        known.append(said if whole_ else None)
        if not whole_ or not marks:
            continue
        last, groups = marks[-1], re.split(r"[.,]", said.lstrip("-"))
        if len(set(marks)) == 2 or len(marks) == 1 and (len(groups[1]) != 3 or len(groups[0]) > 3 or groups[0].startswith("0")):
            found.add(last)  # 1.234,5 and 12,5 and 0,125: the last mark stands before the decimals.
        elif len(marks) > 1:
            found.add({".": ",", ",": "."}[last])  # 1.234.567: this one only makes groups.
        else:
            open_ = open_ or value.strip()
    if len(found) > 1:
        raise Refused("Some numbers have a comma before the decimals and some a point. Write them all like 1234.50.")
    if open_ and not found:
        raise Refused(f"{open_} can be read in two ways. Write it without a mark for the thousands, like 1234 or 1.23.")
    point = found.pop() if found else "."
    group = {".": ",", ",": "."}[point]
    out = []
    for value, said in zip(values, known):
        if said and not re.fullmatch(rf"-?(?:\d+|\d{{1,3}}(?:{re.escape(group)}\d{{3}})+)(?:{re.escape(point)}\d+)?", said):
            raise Refused(f"{value.strip()} isn't a number. Write it like 1234.50.")
        out.append(said.replace(group, "").replace(point, ".") if said else value)
    return out


def cents(value, what):
    try:
        amount = Decimal(plain([value])[0].strip() if isinstance(value, str) else str(value))
    except Refused as error:
        raise Refused(f"{what}: {error}") from None
    except InvalidOperation:
        raise Refused(f"{what} has to be an amount, such as 12.50.") from None
    if isinstance(value, bool) or not amount.is_finite() or not 0 <= amount <= MOST or amount != round(amount, 2):
        raise Refused(f"{what} has to be an amount from 0 up, with at most two decimals.")
    return int(amount * 100)


def stems(words):
    """The words of a name as people write them in the plural or in another order: "star trackers" is a star tracker, "harnesses" are a harness."""
    return [re.sub(r"(?<=[a-z]{3})(ies|(?<=ss)es|(?<=[sc]h)es|(?<=x)es|(?<!s)s)$", "", w) for w in re.findall(r"[^\s,/()_-]+", words.lower())]


DIGITS = {word: str(n) for n, word in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}


def find(db, table, wanted, what):
    """A record from its number, its exact name, or a part of the name that only one has. "Mill two" is Mill 2."""
    if type(wanted) is int:
        return numbered(db, table, wanted, what)
    code = {"products": "sku", "materials": "code"}.get(table)
    also = f" OR {code}=:w" if code else ""
    found = rows(db, f"SELECT * FROM {table} WHERE name=:w{also} LIMIT 1".replace(":w", "?"), *[wanted] * (2 if also else 1))
    if not found and str(wanted).isdigit():
        found = rows(db, f"SELECT * FROM {table} WHERE id=?", int(str(wanted)[:15]))
    if not found:
        part = text(wanted, what)
        found = rows(db, f"SELECT * FROM {table} WHERE instr(lower(name), lower(?)) ORDER BY name LIMIT 6", part)
        parts = stems(part)
        for words in (parts, [DIGITS.get(p, p) for p in parts]):
            if not found and words:
                found = rows(db, f"SELECT * FROM {table} WHERE {' AND '.join(['instr(lower(name), ?)'] * len(words))} ORDER BY name LIMIT 6", *words)
        if len(found) > 1:
            raise Refused(f"More than one {what.lower()} matches: {', '.join(row['name'] for row in found)}.")
    if not found:
        raise Refused(f"There is no {what.lower()} called {wanted}.")
    return found[0]


def numbered(db, table, ident, what):
    found = rows(db, f"SELECT * FROM {table} WHERE id=?", whole(ident, f"{what} number", 1))
    if not found:
        raise Refused(f"There is no {what.lower()} {ident}.")
    return found[0]


def moment():
    return datetime.now().isoformat(timespec="minutes")


def day(value):
    try:
        if len(value) != 10:
            raise ValueError
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise Refused("The date has to look like 2027-03-31.") from None


def dated(values):
    """Dates of one column, all in one form. Where 03/04 could be read both ways and nothing else settles it, nobody guesses."""
    parts = [re.fullmatch(r"(\d{1,4})[-/.](\d{1,2})[-/.](\d{1,4})(?:[ T].*)?", v.strip()) for v in values]
    for v, m in zip(values, parts):
        if not m:
            raise Refused(f"{v} isn't a date. Write dates like 2027-03-31.")
    first = [m for m in parts if len(m[1]) != 4]
    days_first, months_first = any(int(m[1]) > 12 for m in first), any(int(m[2]) > 12 for m in first)
    if first and days_first == months_first:
        raise Refused("The dates can be read as day and month or as month and day. Write them like 2027-03-31.")
    out = []
    for v, m in zip(values, parts):
        y, mo, d = (m[1], m[2], m[3]) if len(m[1]) == 4 else (m[3], m[2], m[1]) if days_first else (m[3], m[1], m[2])
        try:
            out.append(date(int(y) + (2000 if len(y) == 2 else 0), int(mo), int(d)).isoformat())
        except ValueError:
            raise Refused(f"{v} isn't a date. Write dates like 2027-03-31.") from None
    return out


def sheet(content, names, needed, called=None):
    """The rows of a CSV file as (line, values), under the names that `names` knows its headings by. A date column has one form, and all
    numbers of a file are written in one way, since one program wrote them."""
    if not isinstance(content, str) or not content.strip():
        raise Refused("The file is empty.")
    content = content.lstrip("\ufeff")
    first = content.split("\n", 1)[0]
    table = csv.reader(io.StringIO(content), delimiter=max(",;\t", key=first.count))
    head = [re.sub(r"[^a-z]+", "_", cell.lower()).strip("_") for cell in next(table, [])]
    places, taken = {}, set()
    for exact in (True, False):  # A heading that is one of the names goes before one that only starts with it.
        for key, words in names.items():
            for i, cell in enumerate(head):
                if key not in places and i not in taken and (cell in words.split() if exact else cell.split("_")[0] in words.split()):
                    places[key] = i
                    taken.add(i)
    missing = [(called or {}).get(key, key) for key in needed if key not in places]
    if missing:
        raise Refused(f"The first row needs a column called {' and one called '.join(missing)}.")
    found = [(n, {key: cells[i].strip() for key, i in places.items() if i < len(cells) and cells[i].strip()}) for n, cells in enumerate(table, 2) if any(c.strip() for c in cells)]
    if not found:
        raise Refused("The file has headings and no rows.")
    for key in sorted(DATES & set(places)):
        held = [v for _, v in found if key in v]
        for v, when in zip(held, dated([v[key] for v in held])):
            v[key] = when
    held = [(v, key) for _, v in found for key in sorted(AMOUNTS | COUNTS) if key in v]
    for (v, key), said in zip(held, plain([v[key] for v, key in held])):
        v[key] = re.sub(r"\.0+$", "", said) if key in COUNTS else said
    return found


DATES, AMOUNTS, COUNTS = {"ordered", "due", "came", "day"}, {"price", "cost"}, {"stock", "reorder_at", "quantity", "good", "bad"}


def field(kind, about, **more):
    return dict(type=kind, description=about, **more)


def simple(text):
    """The same letters however they are written, without accents and those that nobody sees, and with one kind of dash."""
    text = "".join("-" if unicodedata.category(c) == "Pd" else c for c in unicodedata.normalize("NFKD", str(text)) if unicodedata.category(c) not in ("Cf", "Mn"))
    return " ".join(text.casefold().split())


def bare(text):
    """"Kestrel Drones", "kestrel_drones" and "KestrelDrones" are one name."""
    return re.sub(r"[\W_]", "", text)


class Names:
    """What to look for in a text, worked out once for all records. Then thousands of them cost a text little more than one."""

    def __init__(self, records):
        self.records, self.long, self.short, self.phones, self.numbers = records, {}, [], {}, {}
        for n, (kind, ident, *words, phone) in enumerate(records):
            for word in {simple(w) for w in words if w.strip()}:
                solid = bare(word)
                if len(solid) > 4:
                    self.long.setdefault(solid, []).append(n)
                else:  # A short one has to stand by itself, or it would be found inside of other words.
                    self.short.append((word, n))
            digits = re.sub(r"\D", "", phone)
            if len(digits) > 5:  # However it is written, with or without the code of its country.
                self.phones.setdefault(digits[-7:], []).append(n)
            self.numbers.setdefault((kind, str(ident)), []).append(n)
        self.sizes, self.kinds = sorted({len(w) for w in self.long}), "|".join(sorted({re.escape(r[0]) for r in records}))

    def find(self, text):
        text = simple(text)
        solid, found = bare(text), set()
        if len(self.long) < 100:
            found.update(n for word, all_ in self.long.items() if word in solid for n in all_)
        else:  # Each piece of the text is looked up, instead of each name in the text.
            found.update(n for size in self.sizes for at in range(len(solid) - size + 1) for n in self.long.get(solid[at:at + size], ()))
        found.update(n for word, n in self.short if word in text and re.search(rf"(?<![^\W_]){re.escape(word)}(?:'?s)?(?![^\W_])", text))
        if self.kinds:
            for said in re.finditer(rf"({self.kinds})s?[\W_]*(?:(?:no|nr|number|id)[\W_]+|no|nr|id)?(\d+)", text):
                found.update(self.numbers.get((said[1], said[2]), ()))
        if self.phones:
            for run in re.finditer(r"[0-9](?:[^0-9a-z]{0,3}[0-9])*", text):
                digits = [(m[0], m.end()) for m in re.finditer(r"[0-9]", run[0])]
                for end in range(6, len(digits) + 1):
                    if end == len(digits) or not run[0][digits[end - 1][1]].isdigit():  # Nothing of a longer number follows.
                        for size in (6, 7):
                            found.update(self.phones.get("".join(d for d, _ in digits[max(0, end - size):end]), ()))
        return [self.records[n][2] for n in sorted(found)]


@functools.lru_cache(maxsize=4)
def names(records):
    return Names(records)


def named_in(text, records):
    """Which of these records a text names: by name, person, email address, phone number, or as "customer 4".
    It would rather find one too many. What it finds stays on this computer."""
    return names(tuple((r["kind"], r["id"], r["name"], r["contact"], r["email"], r["phone"]) for r in records)).find(text) if records else []


def hushed(value, records):
    """The same without any text that names one of these records, wherever it stands: a product, a batch or an order can be called after
    a customer, and so can whatever somebody adds to Rattle OS later."""
    if isinstance(value, str):
        return "Stays on this computer" if named_in(value, records) else value
    if isinstance(value, dict):
        return {k: hushed(v, records) for k, v in value.items()}
    return [hushed(v, records) for v in value] if isinstance(value, (list, tuple)) else value


def still_stays(db, kind, ident, name):
    """Someone new with the name of a record that stayed here, and that a restored copy didn't have, stays here from the first moment.
    If the list of those names can't be read, so does everyone new."""
    file = db.execute("PRAGMA database_list").fetchone()[2]
    beside = Path(file).with_name("staying.json") if file else None
    if not beside or not beside.exists():
        return
    try:
        stays = any(k == kind and (not i or n.casefold() == name.casefold()) for k, i, n in json.loads(beside.read_text()))
    except Exception:  # Whatever is wrong with it.
        stays = True
    if stays:
        db.execute("INSERT OR IGNORE INTO kept VALUES(?,?)", (kind, ident))
