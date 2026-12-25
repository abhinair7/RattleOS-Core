"""What a change does to the records, seen from the records themselves: each field as it was and as it is after, and the way back.

While a change runs, SQLite writes down every row that it adds, alters or removes. A person sees that before saying yes, so nothing
that a change does beside what its name says stays hidden. The same list, kept with the change log, puts everything back exactly,
for as long as nothing else has altered one of those rows since.
"""

import json
import sqlite3

SCHEMA = "CREATE TABLE ways_back(change INTEGER PRIMARY KEY, touched TEXT NOT NULL);\n"
KEEP = 500  # The newest changes that can be taken back.
APART = {"changes", "ways_back", "moves"}
# Rows that only serve the books, or say again what another row shows.
QUIET = {"stops", "uses", "made", "company", "calls"}


def quoted(name):
    return f'"{name}"'


def tables(db):
    names = [t for t, in db.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND substr(name, 1, 7) <> 'sqlite_' ORDER BY name") if t not in APART]
    return {t: [(c["name"], c["pk"]) for c in db.execute(f'PRAGMA main.table_info("{t}")')] for t in names}


def watch(db):
    """Write down each row that this connection touches from now on."""
    db.execute("PRAGMA recursive_triggers=ON")  # A row that replaces another counts as that one being removed.
    db.execute("CREATE TEMP TABLE IF NOT EXISTS touched(n INTEGER PRIMARY KEY, place TEXT, was TEXT, now TEXT)")
    for table, columns in tables(db).items():
        row = lambda which: "json_object(" + ", ".join(f"'{c}', {which}.{quoted(c)}" for c, _ in columns) + ")"  # noqa: B023, E731
        for event, was, now in (("INSERT", "NULL", row("NEW")), ("UPDATE", row("OLD"), row("NEW")), ("DELETE", row("OLD"), "NULL")):
            db.execute(f"""CREATE TEMP TRIGGER IF NOT EXISTS "{table}_{event}" AFTER {event} ON main."{table}"
                BEGIN INSERT INTO touched(place, was, now) VALUES('{table}', {was}, {now}); END""")


def touched(db):
    """What was touched since the last look, as [table, row before or None, row after or None]. A row that was touched twice counts once."""
    keys, out = {t: [c for c, pk in columns if pk] for t, columns in tables(db).items()}, {}
    for table, was, now in db.execute("SELECT place, was, now FROM touched ORDER BY n"):
        was, now = json.loads(was or "null"), json.loads(now or "null")
        for row in (was, now):
            if row:
                kept = out.setdefault((table, *(row[k] for k in keys[table])), [table, was if row is was else None, None])
                kept[2] = now if row is now else None
    db.execute("DELETE FROM touched")
    return [t for t in out.values() if t[1] != t[2]]


# In words


def told(db, seen, money):
    """The same for a person: {what, id, name, field, before, after}. `before` is None for something new, `after` for something gone."""
    gone = {}
    for table, was, _ in seen:
        if was and "id" in was:
            gone.setdefault((table, was["id"]), was)

    def of(table, ident, column="name"):
        row = db.execute(f"SELECT {quoted(column)} FROM main.{quoted(table)} WHERE id=?", (ident,)).fetchone()
        return row[0] if row else gone.get((table, ident), {}).get(column, "?")

    count = lambda v: f"{v:,}"  # noqa: E731
    same = str
    states = lambda **words: lambda v: words[v]  # noqa: E731
    order = states(open="To ship", shipped="Shipped", cancelled="Cancelled")
    bought = states(open="On its way", received="Arrived", cancelled="Cancelled")
    unit = lambda r: of("materials", r["material"] if "material" in r else r["id"], "unit")  # noqa: E731
    KINDS = {  # What it is, how one is called, and the fields that a person knows, each with how its value is written.
        "customers": ("customer", lambda r: r["name"], [("contact", "Person", same), ("email", "Email", same), ("phone", "Phone", same)]),
        "suppliers": ("supplier", lambda r: r["name"], [("contact", "Person", same), ("email", "Email", same), ("phone", "Phone", same)]),
        "products": ("product", lambda r: r["name"], [("stock", "In stock", count), ("reorder", "Warns at", count), ("price", "Price", money), ("sku", "Code", same)]),
        "materials": ("material", lambda r: r["name"], [("stock", "In stock", count), ("reorder", "Warns at", count), ("cost", "Cost", money), ("unit", "Counted in", same), ("code", "Code", same)]),
        "machines": ("machine", lambda r: r["name"], [("stopped", "State", lambda v: f"Stopped: {v}" if v else "Not stopped"), ("kind", "Kind", same), ("rate", "An hour costs", lambda v: money(v) if v is not None else "Not said")]),
        "orders": ("order", lambda r: f"Order {r['id']}", [("status", "State", order), ("customer", "Customer", lambda v: of("customers", v)), ("day", "Ordered", same), ("due", "Wanted by", lambda v: v or "Not said"), ("reference", "Their number", same), ("shipped", "Left on", lambda v: v or "Not yet")]),
        "lines": ("order", lambda r: f"Order {r['sale']}, {of('products', r['product'])}", [("quantity", "Quantity", count), ("price", "Price each", money)]),
        "invoices": ("invoice", lambda r: f"Invoice {r['id']}", [("paid", "State", lambda v: f"Paid {v}" if v else "Not paid"), ("sale", "Order", same), ("total", "Total", money), ("tax", "Tax", money), ("due", "Due", same)]),
        "jobs": ("job", lambda r: f"Work order {r['id']}", [("product", "Product", lambda v: of("products", v)), ("machine", "Machine", lambda v: of("machines", v)), ("quantity", "Planned", count), ("good", "Good parts", count), ("scrap", "Scrap", count), ("due", "Needed by", same), ("finished", "State", lambda v: "Finished" if v else "In work")]),
        "purchases": ("purchase", lambda r: f"Purchase order {r['id']}", [("status", "State", bought), ("supplier", "Supplier", lambda v: of("suppliers", v)), ("reference", "Your reference", same)]),
        "purchase_lines": ("purchase", lambda r: f"Purchase order {r['purchase']}, {of('materials', r['material'])}", [("quantity", "Quantity", count), ("price", "Price each", money), ("due", "Promised for", same)]),
        "decisions": ("decision", lambda r: r["title"], [("verdict", "State", lambda v: {"keep": "Kept", "change": "To be changed", "drop": "Dropped"}.get(v, "Not checked yet")), ("check_on", "Checked on", same), ("learned", "Learned", same)]),
        "receipts": ("purchase", lambda r: "Delivery of " + (of("materials", of("purchase_lines", r["line"], "material"))), [("good", "Good", count), ("bad", "Rejected", count), ("batch", "Batch", same)]),
        "recipes": ("product", lambda r: f"{of('products', r['product'])} takes {of('materials', r['material'])}", [("quantity", "Of it", count)]),
        "offers": ("supplier", lambda r: f"{of('materials', r['material'])} from {of('suppliers', r['supplier'])}", [("price", "Price each", money), ("days", "Days it takes", count), ("least", "At least", count), ("pack", "In packs of", count)]),
        "planning": ("plan", lambda r: "How the plan counts", [("service", "Sure in, of 100", count), ("holding", "Keeping stock, % a year", count), ("placing", "Placing an order", money), ("slip", "A week late, %", lambda v: f"{v / 100:g}")]),
        "shifts": ("shift", lambda r: r["name"], [("days", "Days", lambda v: ", ".join(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[int(d) - 1] for d in v)), ("began", "From", same), ("ended", "To", same)]),
        "closed": ("day off", lambda r: r["name"], [("first", "First day", same), ("last", "Last day", same)]),
        "steps": ("step", lambda r: f"{of('products', r['product'])}, {r['name']}", [("name", "Step", same), ("place", "Place", count), ("machine", "Machine", lambda v: of("machines", v)), ("setup", "Minutes to set up", count), ("each", "Minutes a piece", lambda v: f"{v / 60:g}"), ("alike", "Another machine of that kind", lambda v: "Can do it too" if v else "Can’t do it"), ("gone", "State", lambda v: "Taken away" if v else "In use")]),
        "runs": ("run", lambda r: f"{of('steps', r['step'])} on {of('machines', r['machine'])}", [("ended", "State", lambda v: "Done" if v else "Runs"), ("good", "Right the first time", count), ("rework", "Reworked", count), ("scrap", "Scrapped", count), ("setup", "Minutes to set up", count)]),
        "faults": ("fault", lambda r: f"{r['kind']}, {of('products', r['product'])}", [("pieces", "Pieces", count), ("outcome", "What became of them", states(rework="Reworked", scrap="Scrapped", customer="Came back from a customer")), ("cost", "Cost", lambda v: money(v) if v is not None else "Not said")]),
        "measures": ("measure", lambda r: r["name"], [("low", "The least", lambda v: "No limit" if v is None else f"{v:g}"), ("high", "The most", lambda v: "No limit" if v is None else f"{v:g}"), ("unit", "Unit", same), ("since", "Limits drawn from", lambda v: v.replace("T", " ") or "The first readings")]),
        "readings": ("measure", lambda r: of("measures", r["measure"]), [("found", "Readings", lambda v: ", ".join(f"{x:g}" for x in json.loads(v)))]),
        "facts": ("fact", lambda r: f"Fact {r['id']}", [("text", "Remembered", same), ("until", "Until", lambda v: v or ""), ("stays", "Who may read it", lambda v: "Only this computer" if v else "Any model you agree to"), ("ended", "State", lambda v: f"Replaced on {v}" if v else "")]),
        "kept": ("customer", lambda r: of("customers" if r["kind"] == "customer" else "suppliers", r["record"]) if r["record"] else f"All {r['kind']}s", []),
    }
    out = []
    for table, was, now in seen:
        if table in QUIET:
            continue
        kind, name, fields = KINDS[table]
        row = now or was
        item = {"what": kind, "id": row.get("id", row.get("sale", row.get("purchase"))), "name": name(row)}
        if table == "kept":
            out.append({**item, "field": "Who may read it", "before": "Only this computer" if was else "Any model you agree to", "after": "Only this computer" if now else "Any model you agree to"})
            continue
        there = len(out)
        for column, label, write in fields:
            before, after = (None if r is None or column not in r else write(r[column]) for r in (was, now))
            if before != after and not (was is None and after in ("", "0") or now is None and before in ("", "0")):
                also = f" {unit(row)}" if column == "stock" and table == "materials" else ""
                out.append({**item, "field": label, "before": before, "after": after, **({"unit": also.strip()} if also else {})})
        if len(out) == there and (was is None or now is None):  # Nothing but its name.
            out.append({**item, "field": "Name", "before": was and name(was), "after": now and name(now)})
    return out


# The way back


def keep(db, change, seen):
    """Remember how to take a change back, beside its entry in the log and in the same step."""
    if seen:
        db.execute("INSERT INTO main.ways_back VALUES(?,?)", (change, json.dumps(seen)))
        db.execute("DELETE FROM main.ways_back WHERE change<=?", (change - KEEP,))


def way(db, change):
    """What to put back, or a sentence that says why it can't be."""
    row = db.execute("SELECT touched FROM main.ways_back WHERE change=?", (change,)).fetchone()
    if not row:
        return None, "That can’t be taken back any more."
    seen, columns = json.loads(row[0]), tables(db)
    for table, was, now in seen:
        keys = [c for c, pk in columns[table] if pk]
        found = db.execute(f"SELECT * FROM main.{quoted(table)} WHERE {' AND '.join(f'{quoted(k)}=?' for k in keys)}", [(now or was)[k] for k in keys]).fetchone()
        found = {c: found[c] for c in found.keys()} if found else None
        # A column that came with a later version counts as it is.
        if (found is None) != (now is None) or found and any(found.get(c) != v for c, v in now.items()):
            return None, "Something changed since, so that can’t be taken back as it was."
    return seen, None


def put_back(db, seen):
    """Undo each touch, the last one first. The caller holds the transaction."""
    columns = tables(db)
    for table, was, now in reversed(seen):
        keys = [c for c, pk in columns[table] if pk]
        where, at = " AND ".join(f"{quoted(k)}=?" for k in keys), [(now or was)[k] for k in keys]
        if was is None:
            db.execute(f"DELETE FROM main.{quoted(table)} WHERE {where}", at)
        elif now is None:
            db.execute(f"INSERT INTO main.{quoted(table)}({', '.join(map(quoted, was))}) VALUES({', '.join('?' * len(was))})", list(was.values()))
        else:
            db.execute(f"UPDATE main.{quoted(table)} SET {', '.join(f'{quoted(c)}=?' for c in was)} WHERE {where}", [*was.values(), *at])


HELD = sqlite3.IntegrityError  # Something new hangs on it, such as an invoice for that order.
