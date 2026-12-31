"""Is what goes into a backup still the company's own data?

A copy that opens can still hold encrypted or emptied records, and a copy that nobody can change then keeps the damage for good. So
each copy, and the records themselves within minutes of a change, are compared with the last copy that was clean. Three findings are
exact: the records changed and the log has no entry for it, the log isn't the one that the clean copy had, and a table, a column or a
rule of the file is gone or new without Rattle OS having done it, which never takes one away. Three are signs: many
rows gone, many rows changed by few entries, and text that no longer reads like the company's own. A copy with a finding is kept and
marked. The clean one is never thinned out, and only a person can say that a finding is all right.

A list that Rattle OS keeps itself, such as the one of all calls to models, gets rows without an entry and lets its oldest go. There a
finding is an old row that changed, or one that is gone from the middle.

Whoever controls this computer can also change what is written here. The copies in another place are for that.
"""

from collections import Counter
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3

FILE = "clean.json"
OWN = "substr(name, 1, 7) <> 'sqlite_'"  # Names that SQLite keeps for itself. In LIKE, the _ would stand for any letter.
QUIET = {"changes", "ways_back", "calls", "about"}  # They follow the log, or keep what Rattle OS needs: to undo, to not do a thing twice, and where a database lives.
FEW, SHARE = 10, 0.3  # Fewer rows than this, or a smaller share of a table, is a normal day.
ENTRIES = 3  # One logged change touches a few rows: an order and its lines, a job and what it used.
BITS = 1.5  # How much harder new text is to guess, letter by letter, before it counts as unreadable. Words in new records stay below 1.
NAMES = {"lines": "order lines", "purchase_lines": "purchase order lines", "uses": "material used", "made": "pieces made", "moves": "stock movements", "readings": "measurements"}


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def held(place):
    try:
        found = json.loads((Path(place) / FILE).read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def keep(place, now):
    new = Path(place) / (FILE + ".new")
    new.write_text(json.dumps(now, ensure_ascii=False))
    new.chmod(0o600)
    os.replace(new, Path(place) / FILE)


def surprise(counts, text):
    """The average number of bits that each letter of a text costs somebody who only knows how often each letter came before."""
    total = sum(counts.values()) + 64
    return sum(-math.log2((counts[c] + .5) / total) for c in text) / len(text)


def grown(db, first, last):
    """An empty file as the clean one would be after Rattle OS's own steps from one version to the next. The number in a file only says which
    steps to take. It is never a reason to look away."""
    from . import business, store  # They use this file.

    if not first < last <= len(business.MIGRATIONS):
        raise ValueError("Mello has no such version.")
    out = sqlite3.connect(":memory:", isolation_level=None)
    for (sql,) in db.execute(f"SELECT sql FROM old.sqlite_master WHERE sql IS NOT NULL AND {OWN} ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, rowid"):
        out.execute(sql)
    for step in business.MIGRATIONS[first:last]:
        for statement in store.statements(step):
            out.execute(statement)
    return out


def shape(db):
    """What is different in the file itself: its tables, columns, triggers and indexes. Rattle OS adds some when it is updated, which is done
    again here to compare, and when a person adds a table or a column, which the log then says."""
    held = lambda file, where: {(k, n): s for k, n, s in file.execute(f"SELECT type, name, sql FROM {where}.sqlite_master WHERE {OWN}")}
    columns = lambda file, where, t: [r[1] for r in file.execute(f"PRAGMA {where}.table_info({quoted(t)})")]
    before, was, now = (db, "old"), held(db, "old"), held(db, "main")
    first, last = (db.execute(f"PRAGMA {w}.user_version").fetchone()[0] for w in ("old", "main"))
    ours, other = ("table", "about") not in was, []  # Whose tables these are: Rattle OS's, or a person's own.
    if first != last:
        try:
            if not ours:
                raise ValueError("A person's own database has none.")
            before = grown(db, first, last), "main"
            was = held(*before)
        except (sqlite3.Error, ValueError):
            other.append("the version number")
    call = lambda k, n: f"the {k} {NAMES.get(n, n)}" if k == "table" else f"the {k} {n}"
    lost, fresh = [call(*x) for x in sorted(was.keys() - now.keys())], sorted(now.keys() - was.keys())
    added = []
    for kind, name in sorted(was.keys() & now.keys()):
        a, b = (columns(*w, name) if kind == "table" else [] for w in (before, (db, "main")))
        lost += [f"the column {c} of {NAMES.get(name, name)}" for c in a if c not in b]
        added += [f"the column {c} of {NAMES.get(name, name)}" for c in b if c not in a]
        # A database that moved to a server and back is written down in other words, and means the same.
        if was[kind, name] != now[kind, name] and set(a) == set(b) and (kind != "table" or ours):
            other.append(call(kind, name))
    # What a person added to a database of their own is in the log, one entry for each.
    logged = dict(db.execute("SELECT operation, count(*) FROM main.changes WHERE id>(SELECT coalesce(max(id), 0) FROM old.changes) GROUP BY operation")) if not ours and ("table", "changes") in was.keys() & now.keys() else {}
    tables = [x for x in fresh if x[0] == "table"]
    new = [call(*x) for x in fresh if x[0] != "table"] + ([call(*x) for x in tables] if len(tables) > logged.get("table", 0) else []) + (added if len(added) > logged.get("column", 0) else [])
    return {"lost": lost, "new": new, "other": other}


def compare(old, new):
    """What is different between two files with the same kind of records. `old` is the clean one."""
    from .store import reading  # Which checks each copy it makes with what stands here.
    out = {"log": "same", "entries": 0, "by": {}, "tables": []}
    with closing(reading(new)) as db:
        db.execute("ATTACH DATABASE ? AS old", (Path(old).resolve().as_uri() + "?mode=rw",))
        tables = lambda where: {t for t, in db.execute(f"SELECT name FROM {where}.sqlite_master WHERE type='table' AND {OWN}")}
        both, out["shape"] = tables("old") & tables("main"), shape(db)
        # The clean copy says whether Rattle OS keeps this list itself. The new file could say so only to hide something.
        about = db.execute("SELECT held FROM old.about").fetchone() if "about" in tables("old") else None
        kept = bool(about and json.loads(about[0]).get("kept"))
        if "changes" not in tables("old"):
            out["log"] = "none"  # It keeps no log, so a change without an entry says nothing.
        else:
            last = db.execute("SELECT id, hash FROM old.changes ORDER BY id DESC LIMIT 1").fetchone() or (0, None)
            there = db.execute("SELECT hash FROM main.changes WHERE id=?", (last[0],)).fetchone() if "changes" in both else None
            if last[0] and (not there or there[0] != last[1]):
                out["log"] = "other"
            else:
                out["by"] = dict(db.execute("SELECT who, count(*) FROM main.changes WHERE id>? GROUP BY who", last[:1]))
                out["entries"] = sum(out["by"].values())
                out["log"] = "longer" if out["entries"] else "same"
        for t in sorted(both - QUIET):
            info = lambda where: {r[1]: r for r in db.execute(f"PRAGMA {where}.table_info({quoted(t)})")}
            was, now = info("old"), info("main")
            names = [c for c in was if c in now]
            # Without a key of its own, SQLite's row number says which row is which.
            key = [quoted(c) for c in sorted((c for c in names if was[c][5]), key=lambda c: was[c][5])] or ["rowid"]
            rest = [c for c in names if quoted(c) not in key]
            on = " AND ".join(f"o.{k} IS n.{k}" for k in key)
            source = f"old.{quoted(t)} o LEFT JOIN main.{quoted(t)} n ON {on}"
            differ = " OR ".join(f"o.{quoted(c)} IS NOT n.{quoted(c)}" for c in rest) or "0"
            try:
                rows, gone, changed = db.execute(f"SELECT count(*), coalesce(sum(n.{key[0]} IS NULL), 0), coalesce(sum(n.{key[0]} IS NOT NULL AND ({differ})), 0) FROM {source}").fetchone()
                added = db.execute(f"SELECT count(*) FROM main.{quoted(t)}").fetchone()[0] - (rows - gone)
                if kept:
                    first = db.execute(f"SELECT coalesce(min({key[0]}), 0) FROM main.{quoted(t)}").fetchone()[0]
                    added, gone = 0, gone and db.execute(f"SELECT count(*) FROM {source} WHERE n.{key[0]} IS NULL AND o.{key[0]}>=?", (first,)).fetchone()[0]
            except sqlite3.OperationalError:  # A search index or another table that has no rows of its own.
                continue
            if not (gone or changed or added):
                continue
            strange = 0
            if changed >= FEW:
                counts, before, after, cells = Counter(), [], [], 0
                for c in rest:
                    pairs = db.execute(f"SELECT o.{quoted(c)}, n.{quoted(c)} FROM {source} WHERE n.{key[0]} IS NOT NULL AND typeof(o.{quoted(c)})='text' AND typeof(n.{quoted(c)}) IN ('text','blob') "
                                       f"AND o.{quoted(c)} IS NOT n.{quoted(c)} LIMIT 2000").fetchall()
                    if len(pairs) >= FEW:
                        a, b = "".join(str(p[0]) for p in pairs)[:50000], "".join(p[1].decode("latin-1") if isinstance(p[1], bytes) else p[1] for p in pairs)[:50000]
                        if a and b:
                            counts = Counter(a)
                            before.append(surprise(counts, a))
                            after.append(surprise(counts, b))
                            strange = max(strange, after[-1] - before[-1])
            out["tables"].append({"name": t, "rows": rows, "gone": gone, "changed": changed, "added": added, "strange": round(strange, 2)})
    return out


def said(found, usual):
    """The findings in words, the exact ones first."""
    out, name = [], lambda t: NAMES.get(t["name"], t["name"].replace("_", " "))
    count = lambda n, one: f"{n:,} {one}{'' if n == 1 else 's'}"
    if found["log"] == "other":
        out.append("The change log isn't the one that the last clean copy had. The file was swapped, or its log was rewritten.")
    few = lambda names: f"{', '.join(names[:3])}{f' and {len(names) - 3} more' if len(names) > 3 else ''}"
    for names, words in ((found["shape"]["lost"], "Gone from the file"), (found["shape"]["new"], "New in the file"), (found["shape"]["other"], "Changed in the file itself")):
        if names:
            out.append(f"{words}: {few(names)}. Mello didn't do that.")
    if found["log"] == "other":
        pass
    elif found["log"] == "same" and found["tables"]:
        rows = sum(t["gone"] + t["changed"] + t["added"] for t in found["tables"])
        names = [name(t) for t in sorted(found["tables"], key=lambda t: -(t["gone"] + t["changed"] + t["added"]))]
        out.append(f"{count(rows, 'row')} changed in {', '.join(names[:3])}{' and more' if len(names) > 3 else ''}, and the change log has no entry for it. Something other than Mello wrote to the file.")
    by = " and ".join(f"{count(n, 'entry').replace('entrys', 'entries')} by {'the assistant' if who == 'assistant' else 'people'}" for who, n in sorted(found["by"].items()))
    for t in found["tables"]:
        if t["gone"] >= FEW and t["gone"] >= SHARE * t["rows"]:
            out.append(f"{t['gone']:,} of {t['rows']:,} rows are gone from {name(t)}.")
        if t["strange"] > BITS:
            out.append(f"The text in {name(t)} no longer reads like yours. It looks encrypted.")
        elif found["log"] != "same" and t["changed"] >= FEW and t["changed"] >= SHARE * t["rows"] and t["changed"] > ENTRIES * found["entries"] and t["changed"] / t["rows"] > 1.5 * usual.get(t["name"], 0):
            out.append(f"{t['changed']:,} of {t['rows']:,} rows in {name(t)} changed at once{', with ' + by if by else ''}.")
    return out


def judge(place, file):
    """Compare a file with the last clean copy. An empty list means that nothing stands out, or that there is nothing to compare with yet."""
    now = held(place)
    last = Path(place) / str(now.get("last"))
    if not now.get("last") or not last.is_file():
        return []
    return said(compare(last, file), now.get("usual", {}))


def mark(place, name, findings):
    """Write down whether a new copy is clean. The names of copies that are gone are dropped."""
    now, there = held(place), {p.name for p in Path(place).iterdir()}
    odd = {n: f for n, f in now.get("odd", {}).items() if n in there}
    if findings:
        odd[name] = findings
    else:
        now["last"] = name
    keep(place, {**now, "odd": odd})


def sign(findings):
    """A short name for what a person was shown, so that a yes counts for that and for nothing that came after."""
    return hashlib.sha256(json.dumps(findings, ensure_ascii=False).encode()).hexdigest()[:32]


def agree(place, name, seen):
    """A person says that a finding was the company itself. `seen` names what they were shown: if the new copy shows anything else by now,
    nothing is taken as clean. What was usual once may happen again, such as a new price list each spring."""
    now, new = held(place), Path(place) / name
    if not isinstance(seen, str) or seen != sign(now.get("odd", {}).get(name, [])):
        raise ValueError("More changed since you looked. Look at it again first.")
    last = Path(place) / str(now.get("last"))
    if now.get("last") and last.is_file():
        for t in compare(last, new)["tables"]:
            if t["rows"] and t["changed"]:
                now.setdefault("usual", {})[t["name"]] = max(now.get("usual", {}).get(t["name"], 0), round(t["changed"] / t["rows"], 3))
    keep(place, {**now, "last": name, "odd": {n: f for n, f in now.get("odd", {}).items() if n != name}})


def start(place, name):
    """A person put this copy back, so what comes next is compared with it. What was found in other copies stays known."""
    now = held(place)
    keep(place, {**now, "last": name, "odd": {n: f for n, f in now.get("odd", {}).items() if n != name}})
