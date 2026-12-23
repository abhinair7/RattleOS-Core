"""Extract candidates with page offsets. Never post a bill or change stock from a document."""
from collections import defaultdict
from contextlib import closing
from datetime import date
import re
import sqlite3

TYPE = re.compile(r"\b(purchase order|invoice|quotation|packing (?:slip|list)|certificate of (?:analysis|conformity))\b", re.I)
DATE = re.compile(r"(?<![\w-])(?:\d{4}-\d\d-\d\d|\d{1,2}[./-]\d{1,2}[./-]\d{2,4})(?![\w-])")
CURRENCY = r"(?:USD|EUR|GBP|CAD|AUD|INR|JPY|[$€£₹])"
NUMBER = r"[-+]?\d(?:[\d,.]*\d)?"
AMOUNT = re.compile(rf"(?<![\w/.,-])(?:{CURRENCY}[ \t]*{NUMBER}|{NUMBER}[ \t]*{CURRENCY})(?!\w)", re.I)
PART = re.compile(r"\b(?:part(?:[ \t]+(?:no\.?|number))?|sku|p/n|item code|material code)[ \t:#=]+([a-z0-9][a-z0-9._/-]{0,63})(?![\w/-])", re.I)

WORD = re.compile(r"[\w./-]+")
MOST = 200_000  # Letters of one page that are searched for part numbers.


def extract(text, scanned=False):
    values = []
    for kind, pattern in (("Type", TYPE), ("Date", DATE), ("Amount", AMOUNT), ("Part", PART)):
        for n, hit in enumerate(pattern.finditer(text)):
            if n == 50:
                values.append({"kind": kind, "raw": "More matches on this page", "check": True})
                break
            start, end = hit.span(1 if kind == "Part" else 0)
            raw = text[start:end].rstrip(".") if kind == "Part" else text[start:end]
            check = scanned or kind in ("Part", "Type")
            if kind == "Date":
                try:
                    date.fromisoformat(raw)
                except ValueError:
                    check = True
            if kind == "Amount":
                # Never infer the currency of a dollar sign or turn a decimal comma into thousands.
                number = re.search(NUMBER, raw)[0]
                check |= "$" in raw or not re.fullmatch(r"[-+]?\d+(?:\.\d{2})?", number) or (
                    start > 0 and text[start-1] in "(-" or end < len(text) and text[end] == ")")
            values.append({"kind": kind, "raw": raw, "start": start, "end": start + len(raw), "check": check})
    return sorted(values, key=lambda r: r.get("start", len(text)))


def link(values, file, text=""):
    """Tie part numbers to the company's own records, and find those that stand on the page without the word "part" before them.

    Done on display, so restoring the records can't leave a link to a number that means something else now."""
    if not file.is_file():
        return values
    parts = [r for r in values if r["kind"] == "Part" and "start" in r]
    words = {}  # Every word on the page that could be a number of ours, and where it stands first.
    for hit in WORD.finditer(text[:MOST]):
        word = hit[0].rstrip(".-/")
        if 3 <= len(word) <= 64 and any(c.isdigit() for c in word):
            words.setdefault(word.upper(), hit.start())
    codes, matches = list({*words, *(r["raw"].upper() for r in parts)}), defaultdict(list)
    with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for table, key in (("products", "sku"), ("materials", "code")):
            for n in range(0, len(codes), 500):
                some = codes[n:n + 500]
                for ident, code, name in db.execute(f"SELECT id,{key},name FROM {table} WHERE upper({key}) IN ({','.join('?' * len(some))})", some):
                    matches[code.upper()].append({"table": table, "id": ident, "name": name})
    for item in parts:
        found = matches[item["raw"].upper()]
        if len(found) == 1:
            item.update(record=found[0], check=False)
    named = {r["raw"].upper() for r in parts}
    more = [{"kind": "Part", "raw": text[at:at + len(code)], "start": at, "end": at + len(code), "check": False, "record": matches[code][0]}
            for code, at in words.items() if code not in named and len(matches.get(code, ())) == 1]
    return sorted([*values, *more], key=lambda r: r.get("start", 1 << 30))
