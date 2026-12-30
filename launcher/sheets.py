"""The first filled sheet of an Excel file, as the CSV text that everything else here reads.

An Excel file is a zip of XML files. It comes from anywhere, so it is read in this process without running anything that is in it: no
formulas, no macros, no links. Only values that Excel itself wrote down last are taken. Sizes are limited before anything is unpacked.
"""

import base64
import binascii
import csv
from datetime import datetime, timedelta
import io
import re
from xml.etree import ElementTree
from xml.parsers import expat
import zipfile
import zlib

MOST = 40_000_000  # Bytes of one part, unpacked.
ROWS, COLUMNS, CELLS, CELL = 50_000, 200, 1_000_000, 32_767  # The last is Excel's own limit for the text of one cell.
SPACE = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
DAYS = {*range(14, 23), *range(27, 37), *range(45, 48), *range(50, 59)}  # Excel's own number formats that show a date or a time.
NOT = "This isn't an Excel file that can be read, or it is damaged. Save it as CSV and try again."


def unsafe(*_):
    raise ValueError("This Excel file can't be read safely.")


def part(box, name):
    """One XML file of the zip. It never declares entities, and a small file that does can grow without end."""
    with box.open(name) as file:
        raw = file.read(MOST + 1)
    if len(raw) > MOST:
        raise ValueError("This Excel file is too large. Save the sheet as CSV.")
    check = expat.ParserCreate()
    check.StartDoctypeDeclHandler = check.EntityDeclHandler = unsafe
    check.Parse(raw, True)
    return ElementTree.fromstring(raw)


def said(node):
    """The text of a cell. What Excel only shows above it, for reading Japanese, isn't part of it."""
    return "".join(t.text or "" for run in node for t in ([run] if run.tag == SPACE + "t" else run.iter(SPACE + "t") if run.tag == SPACE + "r" else []))


def when(number, early):
    """Excel counts days from the start of 1900, or 1904 on old Macs, and believes that 1900 was a leap year."""
    if not 1 <= number < 2_958_466:
        return None
    day = (datetime(1904, 1, 1) if early else datetime(1899, 12, 30 if number >= 60 else 31)) + timedelta(seconds=round(number * 86400))
    return day.strftime("%Y-%m-%d") if number == int(number) else day.strftime("%Y-%m-%d %H:%M")


def place(name):
    """AB12 as its column, from 0."""
    letters = re.match(r"[A-Z]{1,3}", name or "")
    if not letters:
        return None
    n = 0
    for letter in letters[0]:
        n = n * 26 + ord(letter) - 64
    return n - 1


def sheets(box):
    """The names of the sheets with their files, in the order that Excel shows them. Hidden ones come last."""
    book = part(box, "xl/workbook.xml")
    files = {r.get("Id"): r.get("Target", "") for r in part(box, "xl/_rels/workbook.xml.rels")}
    out = []
    for sheet in book.iter(SPACE + "sheet"):
        target = files.get(sheet.get(LINK), "")
        target = target[1:] if target.startswith("/") else "xl/" + target
        if "worksheets/" in target and target in box.namelist():
            out.append((sheet.get("state", "visible") != "visible", sheet.get("name", ""), target))
    settings = book.find(SPACE + "workbookPr")
    return [(name, target) for _, name, target in sorted(out, key=lambda s: s[0])], settings is not None and settings.get("date1904") in ("1", "true")


def dated(box):
    """Which cell styles show a number as a date."""
    if "xl/styles.xml" not in box.namelist():
        return set()
    root = part(box, "xl/styles.xml")
    own = set()
    for kind in root.iter(SPACE + "numFmt"):
        shown = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", kind.get("formatCode", "")).lower()
        if re.search(r"[dy]", shown) and not re.search(r"[0#?]", shown.replace("00", "", 1) if "s.00" in shown else shown):
            own.add(int(kind.get("numFmtId", "-1")))
    styles = root.find(SPACE + "cellXfs")
    return {n for n, style in enumerate(styles if styles is not None else []) if int(style.get("numFmtId", "0")) in DAYS | own}


def grid(box, target, words, days, early):
    out, cells, size = [], 0, 0
    for row in part(box, target).iter(SPACE + "row"):
        line = []
        for cell in row.iter(SPACE + "c"):
            at = place(cell.get("r"))
            at = len(line) if at is None else at
            value, inside = cell.find(SPACE + "v"), cell.find(SPACE + "is")
            text, kind = (value.text or "") if value is not None else "", cell.get("t", "n")
            if kind == "s":
                text = words[int(text)] if text.isdigit() and int(text) < len(words) else ""
            elif kind == "inlineStr":
                text = said(inside) if inside is not None else ""
            elif kind == "b":
                text = {"1": "Yes", "0": "No"}.get(text, "")
            elif kind == "e":  # #N/A and its like say that there is no value.
                text = ""
            elif kind == "n" and text:
                try:
                    number = float(text)
                    text = (when(number, early) if int(cell.get("s", "0")) in days else None) or (f"{number:.10f}".rstrip("0").rstrip(".") if abs(number) < 1e15 else text)
                except (ValueError, OverflowError):
                    pass
            if text.strip():
                cells, size = cells + 1, size + len(text)
                if len(text) > CELL or size > MOST:  # Many cells can point to one long text, so a small file can become a huge one.
                    raise ValueError("This Excel file is too large. Save the sheet as CSV.")
                if at >= COLUMNS or cells > CELLS or len(out) >= ROWS:
                    raise ValueError(f"The sheet is too large. Mellobell takes {ROWS:,} rows and {COLUMNS} columns at a time.")
                line += [""] * (at - len(line)) + [text.strip()]
        out.append(line)
    return out


def table(rows):
    """Programs put a title above the table. The headings are the first row that is as wide as the table, give or take a column."""
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    usual = sorted(sum(map(bool, r)) for r in rows)[len(rows) // 2]
    head = next((n for n, r in enumerate(rows[:20]) if sum(map(bool, r)) >= max(1, usual - 1)), 0)
    rows = rows[head:]
    width = max(map(len, rows))
    rows = [r + [""] * (width - len(r)) for r in rows]
    kept = [n for n in range(width) if any(r[n] for r in rows)]
    # A column with values and no heading still needs a name.
    return [[r[n] or (f"Column {n + 1}" if i == 0 else "") for n in kept] for i, r in enumerate(rows)]


def text(raw):
    """(name of the sheet, its CSV text, the names of the others that aren't empty)."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as box:
            if sum(i.file_size for i in box.infolist()) > 4 * MOST:
                raise ValueError("This Excel file is too large. Save the sheet as CSV.")
            found, early = sheets(box)
            words = [said(s) for s in part(box, "xl/sharedStrings.xml").iter(SPACE + "si")] if "xl/sharedStrings.xml" in box.namelist() else []
            days, filled = dated(box), []
            for name, target in found[:20]:
                rows = table(grid(box, target, words, days, early))
                if len(rows) > 1:
                    filled.append((name, rows))
    except (zipfile.BadZipFile, KeyError, IndexError, ElementTree.ParseError, expat.ExpatError, RuntimeError, NotImplementedError, OSError, EOFError, zlib.error):
        raise ValueError(NOT) from None
    if not filled:
        raise ValueError("No sheet in this file has headings and rows.")
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(filled[0][1])
    return filled[0][0], out.getvalue(), [name for name, _ in filled[1:]]


def opened(file):
    """What the page sent: the bytes of a file as base64. CSV files come as text and don't pass here."""
    try:
        raw = base64.b64decode(file, validate=True)
    except (TypeError, ValueError, binascii.Error):
        raise ValueError(NOT) from None
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        raise ValueError("This is an old .xls file, or one with a password. Save it as .xlsx or CSV and try again.")
    return text(raw)
