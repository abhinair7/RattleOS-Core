"""A small company's customers, stock, orders and invoices in one SQLite file.

`OPERATIONS` is the only way in. The desktop calls them for the person who clicks, and `apps.server` offers
the same ones to the assistant, where the Rattle gate decides about each call. Money is in whole cents.
"""

from contextlib import closing
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import random
import re
import secrets
import sqlite3

from . import before, bring, decisions, facts, making, recall, store, supply
from .records import MONEY, Refused, cents, day, field, find, hushed, moment, named_in, numbered, rows, sheet, stems, still_stays, text, whole

CURRENCIES = ("USD", "EUR", "GBP", "INR", "CAD", "AUD")
SCHEMA = """
CREATE TABLE IF NOT EXISTS company(id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, currency TEXT NOT NULL,
    tax INTEGER NOT NULL, sample INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    contact TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, sku TEXT NOT NULL COLLATE NOCASE UNIQUE,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE, price INTEGER NOT NULL CHECK(price>=0),
    stock INTEGER NOT NULL CHECK(stock>=0), reorder INTEGER NOT NULL CHECK(reorder>=0));
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, customer INTEGER NOT NULL REFERENCES customers,
    day TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('open','shipped','cancelled')));
CREATE TABLE IF NOT EXISTS lines(id INTEGER PRIMARY KEY, sale INTEGER NOT NULL REFERENCES orders,
    product INTEGER NOT NULL REFERENCES products, quantity INTEGER NOT NULL CHECK(quantity>0),
    price INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY, sale INTEGER NOT NULL UNIQUE REFERENCES orders,
    day TEXT NOT NULL, due TEXT NOT NULL, tax INTEGER NOT NULL, total INTEGER NOT NULL, paid TEXT);
CREATE TABLE IF NOT EXISTS machines(id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, kind TEXT NOT NULL,
    stopped TEXT NOT NULL DEFAULT '', since TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stops(id INTEGER PRIMARY KEY, machine INTEGER NOT NULL REFERENCES machines, reason TEXT NOT NULL,
    began TEXT NOT NULL, ended TEXT);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, product INTEGER NOT NULL REFERENCES products,
    machine INTEGER NOT NULL REFERENCES machines, quantity INTEGER NOT NULL CHECK(quantity>0), good INTEGER NOT NULL DEFAULT 0,
    scrap INTEGER NOT NULL DEFAULT 0, due TEXT NOT NULL, finished TEXT);
"""
KEPT = "CREATE TABLE kept(kind TEXT NOT NULL CHECK(kind IN ('customer','supplier')), record INTEGER NOT NULL, PRIMARY KEY(kind, record));\n"
SURE = """
CREATE TABLE calls(id TEXT PRIMARY KEY, done INTEGER NOT NULL);
"""
# When the customer wants it, the number that they or another program know it by, and which work is for it.
WANTED = """
ALTER TABLE orders ADD COLUMN due TEXT;
ALTER TABLE orders ADD COLUMN reference TEXT NOT NULL DEFAULT '';
ALTER TABLE jobs ADD COLUMN sale INTEGER REFERENCES orders;
CREATE INDEX orders_called ON orders(customer, reference);
CREATE INDEX lines_of ON lines(sale);
CREATE INDEX jobs_for ON jobs(sale);
CREATE INDEX steps_of ON steps(product);
"""
# Whether somebody ever said how many there are. A product that came in with an order has a stock that nobody knows, and not one of zero.
COUNTED = "".join(f"""
ALTER TABLE {name} ADD COLUMN counted INTEGER NOT NULL DEFAULT 1;
CREATE TRIGGER {name}_counted AFTER UPDATE OF stock ON {name} WHEN NEW.counted=0 AND OLD.counted=0 BEGIN UPDATE {name} SET counted=1 WHERE id=NEW.id; END;
""" for name in ("products", "materials"))
MIGRATIONS = (SCHEMA, store.LOG, supply.SCHEMA, supply.TERMS, KEPT, before.SCHEMA, recall.SCHEMA, decisions.SCHEMA, making.SCHEMA, SURE, WANTED, facts.SCHEMA, COUNTED)  # Only ever add to the end. A step that shipped never changes.


def connect(path):
    return store.open_file(path, MIGRATIONS)


# What a model on another computer gets to see. These views take the place of the tables of the same name, so every question that is
# asked of the records here is answered without the rows that a person keeps on this computer, whoever wrote the question.
# The function names_kept says whether a text that a person wrote names such a row: by name, person, email, phone or number.
VEIL = """
CREATE TEMP VIEW machines AS SELECT id, name, kind, CASE WHEN names_kept(stopped) THEN 'The reason stays on this computer' ELSE stopped END stopped, since, rate FROM main.machines;
CREATE TEMP VIEW stops AS SELECT id, machine, CASE WHEN names_kept(reason) THEN 'The reason stays on this computer' ELSE reason END reason, began, ended FROM main.stops;
CREATE TEMP VIEW kept AS SELECT * FROM main.kept WHERE 0;
CREATE TEMP VIEW staying AS SELECT kind, record FROM main.kept WHERE record>0
    UNION SELECT 'customer', id FROM main.customers WHERE EXISTS(SELECT 1 FROM main.kept WHERE kind='customer' AND record=0)
    UNION SELECT 'supplier', id FROM main.suppliers WHERE EXISTS(SELECT 1 FROM main.kept WHERE kind='supplier' AND record=0);
CREATE TEMP VIEW changes AS SELECT * FROM main.changes WHERE 0;
CREATE TEMP VIEW ways_back AS SELECT * FROM main.ways_back WHERE 0;
CREATE TEMP VIEW calls AS SELECT * FROM main.calls WHERE 0;
CREATE TEMP VIEW customers AS SELECT * FROM main.customers WHERE id NOT IN (SELECT record FROM temp.staying WHERE kind='customer');
CREATE TEMP VIEW orders AS SELECT id, customer, day, status, shipped, due, CASE WHEN names_kept(reference) THEN '' ELSE reference END reference FROM main.orders WHERE customer NOT IN (SELECT record FROM temp.staying WHERE kind='customer');
CREATE TEMP VIEW lines AS SELECT * FROM main.lines WHERE sale IN (SELECT id FROM temp.orders);
CREATE TEMP VIEW invoices AS SELECT * FROM main.invoices WHERE sale IN (SELECT id FROM temp.orders);
CREATE TEMP VIEW suppliers AS SELECT * FROM main.suppliers WHERE id NOT IN (SELECT record FROM temp.staying WHERE kind='supplier');
CREATE TEMP VIEW offers AS SELECT * FROM main.offers WHERE supplier NOT IN (SELECT record FROM temp.staying WHERE kind='supplier');
CREATE TEMP VIEW purchases AS SELECT id, supplier, day, status, CASE WHEN names_kept(reference) THEN '' ELSE reference END reference FROM main.purchases WHERE supplier NOT IN (SELECT record FROM temp.staying WHERE kind='supplier');
CREATE TEMP VIEW purchase_lines AS SELECT * FROM main.purchase_lines WHERE purchase IN (SELECT id FROM temp.purchases);
CREATE TEMP VIEW receipts AS SELECT * FROM main.receipts WHERE line IN (SELECT id FROM temp.purchase_lines);
CREATE TEMP VIEW materials AS SELECT id, code, name, unit, CASE WHEN id IN (SELECT material FROM main.offers WHERE supplier NOT IN (SELECT id FROM temp.suppliers)
    UNION SELECT material FROM main.purchase_lines WHERE purchase NOT IN (SELECT id FROM temp.purchases)) THEN 0 ELSE cost END AS cost, stock, reorder, counted FROM main.materials;
""" + decisions.VEIL + making.VEIL + facts.VEIL


def staying(db):
    names = lambda kind, table: rows(db, f"SELECT ? AS kind, t.id, t.name, t.contact, t.email, t.phone FROM main.{table} t WHERE EXISTS(SELECT 1 FROM main.kept k WHERE k.kind=? AND k.record IN (t.id, 0)) ORDER BY t.name", kind, kind)  # noqa: E731
    return {"customer": names("customer", "customers"), "supplier": names("supplier", "suppliers")}


def kept(path):
    """The records that a person keeps on this computer: the numbers of customers and suppliers, and what they are called."""
    with closing(connect(path)) as db:
        return staying(db)


def holds_back(path):
    """What stays on this computer, as a person decided it: "customer" and "supplier", each for one record or for all."""
    with closing(connect(path)) as db:
        return {kind: "all" if every else "some" for kind, every in db.execute("SELECT kind, max(record=0) FROM main.kept GROUP BY kind")}


def keeps_any(path):
    """Whether anything stays on this computer: a record that a person keeps here, or something they said to remember. That does until a
    person says otherwise."""
    with closing(connect(path)) as db:
        return bool(db.execute("SELECT EXISTS(SELECT 1 FROM main.kept) OR EXISTS(SELECT 1 FROM main.facts WHERE stays=1)").fetchone()[0])


# What a person decided about AI is kept in files beside the records, and one of those can be changed without RattleOS. So the change log
# has each rule as well. It can only grow, and each entry holds the one before it, so nobody can quietly put an old rule back.
AGAIN = {"stopped": "AI may work again.", "leaves": "AI may send something out of this computer again, once a person agrees to it.", "fresh": "A new AI model may work at once again."}
STARTS = (("AI may do this without asking: ", "AI asks before this again: "), ("AI may not do this: ", "AI may do this again: "))


def over(rule, says):
    """The words for a rule that doesn't hold any more."""
    known = AGAIN.get(rule) or next((then + says[len(now):] for now, then in STARTS if says.startswith(now)), None)
    return known or (says.replace(" may not work here.", " may work here again.") if rule.startswith("model/") and says.endswith(" may not work here.") else f"No longer so: {says}")


def last_rules(db):
    """Each rule as the change log had it last, and whether the log has any."""
    held, any_ = {}, False
    for text, in db.execute("SELECT arguments FROM main.changes WHERE operation='rule' ORDER BY id"):
        entry, any_ = json.loads(text), True
        held.pop(entry["rule"], None)
        if entry["says"]:
            held[entry["rule"]] = entry["says"]
    return held, any_


def ruled(path, now, by, account=""):
    """Write every rule for AI that isn't as the change log last had it into that log. `now` holds what was decided, as {rule: what it says}.
    `by` is "person", "rattleos" when a guard did it by itself, or "outside" when nobody did it in RattleOS. Returns the new sentences."""
    with closing(connect(path)) as db:
        if last_rules(db)[0] == now or not company(db):
            return []
        out = []
        db.execute("BEGIN IMMEDIATE")
        try:
            held, any_ = last_rules(db)
            for rule in sorted(now.keys() | held.keys()):
                was, says = held.get(rule), now.get(rule)
                if was != says:
                    said = says or over(rule, was)
                    line = said if by != "outside" else f"Changed outside Mellobell: {said}" if any_ else f"Already so when this log began: {said}"
                    store.note(db, "person", "rule", {"rule": rule, "says": says, "before": was, "by": by if any_ or by != "outside" else "before", "account": account}, line)
                    out.append(line)
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        return out


def veil(db):
    """From here on this connection sees what a model on another computer may see."""
    known = [r for rows in staying(db).values() for r in rows]
    db.create_function("names_kept", 1, lambda text: int(bool(named_in(text or "", known))))
    db.executescript(VEIL)


def all_stay(db, kind):
    """Whether every record of a kind stays here, also those that are still to come. That is the row with the number 0."""
    return bool(db.execute("SELECT 1 FROM main.kept WHERE kind=? AND record=0", (kind,)).fetchone())


def keep_here(db, stays, customer=None, supplier=None, every=None):
    if type(stays) is not bool:
        raise Refused("It stays on this computer, or it doesn't.")
    if every is not None:
        if customer is not None or supplier is not None or every not in ("customer", "supplier"):
            raise Refused("Pick all customers, all suppliers, or one of them.")
        db.execute("DELETE FROM kept WHERE kind=? AND record=0", (every,))
        if stays:
            db.execute("INSERT INTO kept VALUES(?,0)", (every,))
            return {"done": f"All {every}s stay on this computer, also those that are still to come."}
        left = db.execute("SELECT count(*) FROM kept WHERE kind=?", (every,)).fetchone()[0]
        return {"done": f"Models elsewhere may read {every}s, once you agree to one.{f' {left} that you picked still stay here.' if left > 1 else ' One that you picked still stays here.' if left else ''}"}
    kind, row = whose(db, customer, supplier)
    if not stays and all_stay(db, kind):
        raise Refused(f"All {kind}s stay on this computer. Change that in Permissions first.")
    db.execute("DELETE FROM kept WHERE kind=? AND record=?", (kind, row["id"]))
    if stays:
        db.execute("INSERT INTO kept VALUES(?,?)", (kind, row["id"]))
    return {"done": f"{row['name']} stays on this computer." if stays else f"{row['name']} may be read by models elsewhere, once you agree to one."}


def whose(db, customer, supplier):
    if (customer is None) == (supplier is None):
        raise Refused("Pick one customer or one supplier.")
    return ("supplier", find(db, "suppliers", supplier, "Supplier")) if customer is None else ("customer", find(db, "customers", customer, "Customer"))


def written(db):
    """How an amount in cents is written for a person."""
    currency = company(db)["currency"]
    return lambda cents: f"{cents / 100:,.2f} {currency}"


def take_back(db, change):
    seen, why = before.way(db, whole(change, "The change", 1))
    if why:
        raise Refused(why)
    did = db.execute("SELECT result FROM changes WHERE id=?", (change,)).fetchone()[0]
    try:
        before.put_back(db, seen)
    except before.HELD:
        raise Refused("Something that came later hangs on it, so that can’t be taken back.") from None
    db.execute("DELETE FROM ways_back WHERE change=?", (change,))
    # Taking back what was taken back does it again.
    return {"done": f"Done again: {did.partition(': ')[2]}" if did.startswith("Taken back: ") else f"Taken back: {did.removeprefix('Done again: ') if did.startswith('Done again: ') else did}"}


# Reading


def company(db):
    found = rows(db, "SELECT name, currency, tax, sample FROM company")
    return found[0] if found else None


def customers(db, search=""):
    return rows(
        db,
        """SELECT c.*, (SELECT count(*) FROM orders o WHERE o.customer=c.id AND o.status!='cancelled') orders,
        (SELECT coalesce(sum(i.total),0) FROM invoices i JOIN orders o ON o.id=i.sale
         WHERE o.customer=c.id AND i.paid IS NULL) owes
        FROM customers c WHERE instr(lower(c.name||' '||c.contact||' '||c.email), lower(?)) ORDER BY c.name""",
        text(search, "Search", needed=False),
    )


def products(db, search="", low_only=False):
    search = text(search, "Search", needed=False)
    look = lambda parts: rows(
        db,
        f"""SELECT *, counted AND stock<=reorder low FROM products
        WHERE {' AND '.join(["instr(lower(name||' '||sku), lower(?))"] * len(parts))} AND (counted AND stock<=reorder OR NOT ?) ORDER BY name""",
        *parts,
        bool(low_only),
    )
    return look([search]) or (look(stems(search)) if stems(search) else [])


def orders(db, search="", status=""):
    found = rows(
        db,
        """SELECT o.id, c.name customer, o.day, o.due, o.reference, o.status, i.id invoice,
        (SELECT sum(quantity*price) FROM lines WHERE sale=o.id) total
        FROM orders o JOIN customers c ON c.id=o.customer LEFT JOIN invoices i ON i.sale=o.id
        WHERE instr(lower(c.name||' '||o.id||' '||o.reference), lower(?)) AND ? IN ('', o.status) ORDER BY o.id DESC""",
        text(search, "Search", needed=False),
        text(status, "Status", needed=False).lower(),
    )
    lines, few = {}, len(found) <= 5000  # For a few orders their own lines are looked up, and not those of every year.
    for line in rows(
        db,
        f"""SELECT l.sale, p.name product, l.quantity, l.price FROM lines l JOIN products p ON p.id=l.product
        {f"WHERE l.sale IN ({','.join(str(int(o['id'])) for o in found)})" if few else ""} ORDER BY l.id""",
    ):
        lines.setdefault(line.pop("sale"), []).append(line)
    return [dict(order, lines=lines[order["id"]]) for order in found]


def invoices(db, search="", status=""):
    found = rows(
        db,
        """SELECT i.id, i.sale 'order', c.name customer, c.contact, c.email, i.day, i.due, i.tax, i.total, i.paid,
        CASE WHEN i.paid IS NOT NULL THEN 'paid' WHEN i.due < ? THEN 'overdue' ELSE 'due' END status
        FROM invoices i JOIN orders o ON o.id=i.sale JOIN customers c ON c.id=o.customer
        WHERE instr(lower(c.name||' '||i.id), lower(?)) AND (i.paid IS NULL OR ?) ORDER BY i.id DESC""",
        date.today().isoformat(),
        text(search, "Search", needed=False),
        status not in ("unpaid", "due", "overdue"),
    )
    wanted = {"": ("paid", "due", "overdue"), "unpaid": ("due", "overdue")}.get(status, (status,))
    return [invoice for invoice in found if invoice["status"] in wanted]


def machines(db, search=""):
    now, found = datetime.now(), []
    for machine in rows(db, "SELECT * FROM machines WHERE instr(lower(name||' '||kind), lower(?)) ORDER BY name", text(search, "Search", needed=False)):
        # What runs on it now, else the soonest work order that is meant for it.
        job = rows(
            db,
            """SELECT j.id, p.name product, j.quantity, j.good, j.scrap, j.due, (SELECT s.name FROM runs r JOIN steps s ON s.id=r.step WHERE r.machine=j.machine AND r.job=j.id AND r.ended IS NULL) step
            FROM jobs j JOIN products p ON p.id=j.product WHERE j.machine=? AND j.finished IS NULL ORDER BY step IS NULL, j.due, j.id LIMIT 1""",
            machine["id"],
        )
        week, lost = now - timedelta(days=7), 0
        for stop in rows(db, "SELECT began, ended FROM stops WHERE machine=?", machine["id"]):
            begin, end = max(datetime.fromisoformat(stop["began"]), week), datetime.fromisoformat(stop["ended"]) if stop["ended"] else now
            lost += max(0, int((end - begin).total_seconds() // 60))
        status = "stopped" if machine["stopped"] else "running" if job else "free"
        found.append(dict(machine, status=status, minutes_lost=lost, job=job[0] if job else None))
    return found


def work_orders(db, search="", open_only=False):
    found = rows(
        db,
        """SELECT j.id, p.name product, m.name machine, j.quantity, j.good, j.scrap, j.due, j.finished
        FROM jobs j JOIN products p ON p.id=j.product JOIN machines m ON m.id=j.machine
        WHERE instr(lower(p.name||' '||m.name||' '||j.id), lower(?)) AND (j.finished IS NULL OR NOT ?) ORDER BY j.finished IS NOT NULL, j.due, j.id""",
        text(search, "Search", needed=False),
        bool(open_only),
    )
    today = date.today().isoformat()
    return [dict(job, status="finished" if job["finished"] else "late" if job["due"] < today else "open") for job in found]


def stops(db, machine=""):
    """Why machines stopped, newest first."""
    return rows(
        db,
        """SELECT m.name machine, s.reason, s.began, s.ended FROM stops s JOIN machines m ON m.id=s.machine
        WHERE instr(lower(m.name), lower(?)) ORDER BY s.began DESC LIMIT 60""",
        text(machine, "Machine", needed=False),
    )


def pegged(db):
    """What each open order still waits for. The one that is wanted first takes from stock first, then the oldest, and then from what is
    being made, soonest first."""
    held = products(db)
    stock, unknown = {product["name"]: product["stock"] for product in held}, {product["name"] for product in held if not product["counted"]}
    coming = {}
    for job in work_orders(db, open_only=True):
        coming.setdefault(job["product"], []).append(dict(job, left=job["quantity"] - job["good"]))
    out = []
    for order in sorted(orders(db, status="open"), key=lambda o: (not o["due"], o["due"] or "", o["day"], o["id"])):
        need, waits = {}, []
        for line in order["lines"]:
            need[line["product"]] = need.get(line["product"], 0) + line["quantity"]
        for name, count in need.items():
            if name in unknown:  # Nobody knows whether it lacks this, so it is neither ready nor short.
                continue
            here = min(count, stock.get(name, 0))
            stock[name] = stock.get(name, 0) - here
            short, made = count - here, []
            if not short:
                continue
            missing = short
            for job in coming.get(name, []):
                part = min(missing, job["left"])
                if part:
                    job["left"] -= part
                    missing -= part
                    made.append({"work_order": job["id"], "machine": job["machine"], "quantity": part, "due": job["due"], "late": job["status"] == "late"})
            waits.append({"product": name, "short": short, "coming": made, "missing": missing})
        out.append({"order": order["id"], "customer": order["customer"], "day": order["day"], "total": order["total"], "due": order["due"], "waits": waits, "unknown": sorted(unknown & need.keys())})
    return out


def needs(db, plan=None):
    """What needs a person, with the money that hangs on it, most first. Everything here is counted from the records."""
    plan, out = pegged(db) if plan is None else plan, []
    waiting = lambda test: [o for o in plan if any(test(c) for w in o["waits"] for c in w["coming"])]  # noqa: E731
    add = lambda kind, held, **facts: out.append({"kind": kind, "money": sum(o["total"] for o in held), "orders": [o["order"] for o in held], **facts})  # noqa: E731
    owed = {}
    for invoice in invoices(db, status="overdue"):
        owed.setdefault(invoice["customer"], []).append(invoice)
    for customer, bills in owed.items():
        out.append({"kind": "owed", "money": sum(b["total"] for b in bills), "orders": [], "customer": customer, "invoices": [b["id"] for b in bills], "since": min(b["due"] for b in bills)})
    stopped = {}
    for machine in machines(db):
        if machine["status"] == "stopped":
            stopped[machine["name"]] = machine
            add("stopped", waiting(lambda c, name=machine["name"]: c["machine"] == name), machine=machine["name"], since=machine["since"], reason=machine["stopped"], product=(machine["job"] or {}).get("product"))
    jobs = work_orders(db, open_only=True)
    for job in jobs:
        if job["status"] == "late" and job["machine"] not in stopped:
            add("late", waiting(lambda c, ident=job["id"]: c["work_order"] == ident), work_order=job["id"], machine=job["machine"], product=job["product"], since=job["due"])
    for order in plan:
        if any(w["missing"] for w in order["waits"]):
            add("missing", [order], customer=order["customer"], since=order["day"])
    ready = [o for o in plan if not o["waits"] and not o["unknown"]]
    if ready:
        add("ship", ready, since=ready[0]["day"])
    # Promised for a day that is over, and nothing above says so already.
    said, today = {o for n in out for o in n["orders"]}, date.today().isoformat()
    promised = sorted((o for o in plan if o["due"] and o["due"] < today and o["order"] not in said), key=lambda o: (o["due"], o["order"]))
    if promised:
        add("promised", promised, since=promised[0]["due"])
    # Work that lacks a material that nobody ordered, or that waits for a delivery that is overdue.
    for one in supply.starved(db):
        add(one["kind"], waiting(lambda c, held=one["jobs"]: c["work_order"] in held), **{k: v for k, v in one.items() if k != "kind"})
    for one in rows(db, "SELECT id, title, check_on FROM decisions WHERE verdict IS NULL AND check_on<=? ORDER BY check_on", date.today().isoformat()):
        add("decide", [], decision=one["id"], title=one["title"], since=one["check_on"])
    made = {job["product"] for job in jobs}
    for product in products(db, low_only=True):
        if product["name"] not in made:
            add("low", [], product=product["name"], since="")
    return sorted(out, key=lambda n: (-n["money"], ["stopped", "delivery", "part", "late", "missing", "promised", "owed", "ship", "decide", "low"].index(n["kind"]), n["since"]))


def summary(db):
    """What to look at first."""
    unpaid = invoices(db, status="unpaid")
    late = [invoice for invoice in unpaid if invoice["status"] == "overdue"]
    first = date.today().replace(day=1)
    months = []
    for _ in range(6):
        months.insert(0, first.isoformat()[:7])
        first = (first - timedelta(days=1)).replace(day=1)
    sold = dict(
        db.execute(
            """SELECT substr(o.day,1,7), sum(l.quantity*l.price) FROM orders o JOIN lines l ON l.sale=o.id
            WHERE o.status!='cancelled' GROUP BY 1"""
        ).fetchall()
    )
    plan = pegged(db)
    return {
        "needs": needs(db, plan),
        "waits": [order for order in plan if order["waits"]],
        "unpaid": sum(invoice["total"] for invoice in unpaid),
        "overdue": sum(invoice["total"] for invoice in late),
        "overdue_invoices": late,
        "to_ship": orders(db, status="open"),
        "low_stock": products(db, low_only=True),
        "stopped_machines": [machine for machine in machines(db) if machine["status"] == "stopped"],
        "late_work_orders": [job for job in work_orders(db, open_only=True) if job["status"] == "late"],
        "sales_by_month": [{"month": month, "total": sold.get(month, 0)} for month in months],
    }


# Changing


def add_customer(db, name, contact="", email="", phone=""):
    email = text(email, "Email", needed=False)
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise Refused(f"{email} isn't an email address.")
    values = text(name, "Name"), text(contact, "Contact", needed=False), email, text(phone, "Phone", 40, False)
    try:
        ident = db.execute("INSERT INTO customers(name,contact,email,phone) VALUES(?,?,?,?)", values).lastrowid
    except sqlite3.IntegrityError:
        raise Refused(f"There is already a customer called {values[0]}.") from None
    still_stays(db, "customer", ident, values[0])
    return {"done": f"Added {values[0]}.", "id": ident}


def add_product(db, name, price, sku="", stock=0, reorder_at=0):
    name = text(name, "Name")
    number = db.execute("SELECT coalesce(max(id),0)+1 FROM products").fetchone()[0]
    sku = text(sku, "Code", 40, False) or f"P-{number:04}"
    values = sku, name, cents(price, "Price"), whole(stock, "Stock"), whole(reorder_at, "The reorder level")
    try:
        ident = db.execute("INSERT INTO products(sku,name,price,stock,reorder) VALUES(?,?,?,?,?)", values).lastrowid
    except sqlite3.IntegrityError:
        raise Refused(f"There is already a product with the name {name} or the code {sku}.") from None
    return {"done": f"Added {name}.", "id": ident}


def set_stock(db, product, stock):
    row, stock = find(db, "products", product, "Product"), whole(stock, "Stock")
    db.execute("UPDATE products SET stock=? WHERE id=?", (stock, row["id"]))
    return {"done": f"{row['name']} went from {row['stock']} to {stock} in stock."}


def set_reorder(db, product, reorder_at):
    row, level = find(db, "products", product, "Product"), whole(reorder_at, "The reorder level")
    db.execute("UPDATE products SET reorder=? WHERE id=?", (level, row["id"]))
    return {"done": f"{row['name']} now warns at {level}. Before, it was {row['reorder']}."}


def update_customer(db, customer, contact=None, email=None, phone=None):
    row = find(db, "customers", customer, "Customer")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", str(email)):
        raise Refused(f"{email} isn't an email address.")
    new = {k: row[k] if v is None else text(v, k.capitalize(), 40 if k == "phone" else 120, False) for k, v in (("contact", contact), ("email", email), ("phone", phone))}
    db.execute("UPDATE customers SET contact=:contact, email=:email, phone=:phone WHERE id=:id", {**new, "id": row["id"]})
    return {"done": f"Updated {row['name']}."}


def create_order(db, customer, lines, due=None, reference=""):
    who = find(db, "customers", customer, "Customer")
    if not isinstance(lines, list) or not 0 < len(lines) <= 200 or not all(isinstance(line, dict) for line in lines):
        raise Refused("An order needs at least one product with a quantity.")
    ident = db.execute(
        "INSERT INTO orders(customer,day,status,due,reference) VALUES(?,?,'open',?,?)", (who["id"], date.today().isoformat(), day(due) if due else None, text(reference, "Their number", 60, False))
    ).lastrowid
    total = 0
    for line in lines:
        product = find(db, "products", line.get("product"), "Product")
        quantity = whole(line.get("quantity"), "Quantity", 1)
        db.execute(
            "INSERT INTO lines(sale,product,quantity,price) VALUES(?,?,?,?)", (ident, product["id"], quantity, product["price"])
        )
        total += quantity * product["price"]
        if total > MONEY:
            raise Refused("The order is too large. Check the quantities.")
    return {"done": f"Created order {ident} for {who['name']}.", "id": ident, "total": total}


def ship_order(db, order):
    sale = numbered(db, "orders", order, "Order")
    if sale["status"] != "open":
        raise Refused(f"Order {sale['id']} is already {sale['status']}.")
    needed = rows(
        db,
        """SELECT p.id, p.name, p.stock, p.counted, sum(l.quantity) quantity FROM lines l JOIN products p ON p.id=l.product
        WHERE l.sale=? GROUP BY p.id""",
        sale["id"],
    )
    short = [f"{row['name']} (needs {row['quantity']}, has {row['stock']})" for row in needed if row["counted"] and row["stock"] < row["quantity"]]
    if short:
        raise Refused(f"There isn't enough stock: {', '.join(short)}.")
    counted = [row for row in needed if row["counted"]]
    for row in counted:
        db.execute("UPDATE products SET stock=stock-? WHERE id=?", (row["quantity"], row["id"]))
    db.execute("UPDATE orders SET status='shipped', shipped=? WHERE id=?", (date.today().isoformat(), sale["id"]))
    return {"done": f"Order {sale['id']} is shipped{', and its products are out of stock counts' if counted else ''}."}


def cancel_order(db, order):
    sale = numbered(db, "orders", order, "Order")
    if sale["status"] != "open":
        raise Refused(f"Order {sale['id']} is already {sale['status']}.")
    if rows(db, "SELECT 1 FROM invoices WHERE sale=?", sale["id"]):
        raise Refused(f"Order {sale['id']} already has an invoice.")
    db.execute("UPDATE orders SET status='cancelled' WHERE id=?", (sale["id"],))
    return {"done": f"Order {sale['id']} is cancelled."}


def create_invoice(db, order, due_in_days=30):
    sale = numbered(db, "orders", order, "Order")
    if sale["status"] == "cancelled":
        raise Refused(f"Order {sale['id']} is cancelled.")
    if rows(db, "SELECT 1 FROM invoices WHERE sale=?", sale["id"]):
        raise Refused(f"Order {sale['id']} already has an invoice.")
    days = whole(due_in_days, "Days until due")
    if days > 365:
        raise Refused("An invoice can be due at most 365 days from now.")
    net = db.execute("SELECT sum(quantity*price) FROM lines WHERE sale=?", (sale["id"],)).fetchone()[0]
    tax = (net * company(db)["tax"] + 5000) // 10000
    today = date.today()
    ident = db.execute(
        "INSERT INTO invoices(sale,day,due,tax,total) VALUES(?,?,?,?,?)",
        (sale["id"], today.isoformat(), (today + timedelta(days=days)).isoformat(), tax, net + tax),
    ).lastrowid
    return {"done": f"Created invoice {ident} for order {sale['id']}.", "id": ident, "total": net + tax}


def mark_paid(db, invoice):
    bill = numbered(db, "invoices", invoice, "Invoice")
    if bill["paid"]:
        raise Refused(f"Invoice {bill['id']} was already marked paid on {bill['paid']}.")
    db.execute("UPDATE invoices SET paid=? WHERE id=?", (date.today().isoformat(), bill["id"]))
    return {"done": f"Invoice {bill['id']} is marked as paid."}


def add_machine(db, name, kind=""):
    name = text(name, "Name", 60)
    try:
        ident = db.execute("INSERT INTO machines(name,kind,since) VALUES(?,?,?)", (name, text(kind, "Kind", 60, False), moment())).lastrowid
    except sqlite3.IntegrityError:
        raise Refused(f"There is already a machine called {name}.") from None
    return {"done": f"Added {name}.", "id": ident}


def stop_machine(db, machine, reason):
    row, reason = find(db, "machines", machine, "Machine"), text(reason, "The reason", 200)
    if row["stopped"]:
        raise Refused(f"{row['name']} is already stopped: {row['stopped']}.")
    db.execute("UPDATE machines SET stopped=?, since=? WHERE id=?", (reason, moment(), row["id"]))
    db.execute("INSERT INTO stops(machine,reason,began) VALUES(?,?,?)", (row["id"], reason, moment()))
    return {"done": f"{row['name']} is recorded as stopped."}


def restart_machine(db, machine):
    row = find(db, "machines", machine, "Machine")
    if not row["stopped"]:
        raise Refused(f"{row['name']} isn't stopped.")
    db.execute("UPDATE machines SET stopped='', since=? WHERE id=?", (moment(), row["id"]))
    db.execute("UPDATE stops SET ended=? WHERE machine=? AND ended IS NULL", (moment(), row["id"]))
    return {"done": f"{row['name']} is back."}


def create_work_order(db, product, quantity, machine, due):
    row, place = find(db, "products", product, "Product"), find(db, "machines", machine, "Machine")
    many = whole(quantity, "Quantity", 1)
    ident = db.execute("INSERT INTO jobs(product,machine,quantity,due) VALUES(?,?,?,?)", (row["id"], place["id"], many, day(due))).lastrowid
    return {"done": f"Created work order {ident}: {many} × {row['name']} on {place['name']}.", "id": ident}


def report_output(db, work_order, good, scrap=0):
    job = numbered(db, "jobs", work_order, "Work order")
    good, scrap = whole(good, "Good parts"), whole(scrap, "Scrap")
    if not good + scrap:
        raise Refused("Enter how many parts were made.")
    said = making.output(db, job, good, scrap)
    return {"done": f"Added {good} to stock for work order {job['id']}. {said}"}


SEARCH = field("string", "Part of a name. Leave out for all of them.")
LINE = {
    "type": "object",
    "properties": {"product": field("string", "Name or code"), "quantity": field("integer", "How many")},
    "required": ["product", "quantity"],
}
# Name: what runs, whether it changes anything, its title, what it does, its fields, and those that it needs.
ASKS = {"trace_delivery", "follow_figure"}  # Answers a question of its own, so it isn't part of what a page always shows.
OPERATIONS = {
    "summary": (summary, False, "See the overview", "Unpaid and overdue money, orders to ship, low stock and sales by month.", {}, []),
    "customers": (customers, False, "Look up customers", "Customers, with how many orders they have and what they owe.", {"search": SEARCH}, []),
    "products": (
        products, False, "Look up stock", "Products, with price, stock and reorder level.",
        {"search": SEARCH, "low_only": field("boolean", "Only those at or under their reorder level")}, [],
    ),
    "orders": (
        orders, False, "Look up orders", "Orders with their lines, newest first.",
        {"search": SEARCH, "status": field("string", "Leave out for all of them", enum=["open", "shipped", "cancelled"])}, [],
    ),
    "invoices": (
        invoices, False, "Look up invoices", "Invoices, newest first.",
        {"search": SEARCH, "status": field("string", "Leave out for all of them", enum=["unpaid", "overdue", "due", "paid"])}, [],
    ),
    "machines": (machines, False, "Look up machines", "Machines, whether each is running, what it is making and the minutes lost in the past week.", {"search": SEARCH}, []),
    "work_orders": (
        work_orders, False, "Look up work orders", "What is being made, on which machine, how much is done, scrapped and late.",
        {"search": SEARCH, "open_only": field("boolean", "Only unfinished ones")}, [],
    ),
    "stops": (stops, False, "Look up machine stops", "Why machines stopped, and for how long.", {"machine": field("string", "Machine name")}, []),
    "add_customer": (
        add_customer, True, "Add a customer", "Add a customer.",
        {key: field("string", about) for key, about in
         {"name": "Company name", "contact": "Person", "email": "Email address", "phone": "Phone number"}.items()}, ["name"],
    ),
    "add_product": (
        add_product, True, "Add a product", "Add a product that the company sells.",
        {"name": field("string", "Product name"), "price": field("number", "Price each, such as 12.5"),
         "sku": field("string", "Its code"), "stock": field("integer", "How many there are"),
         "reorder_at": field("integer", "Warn at this level")}, ["name", "price"],
    ),
    "set_stock": (
        set_stock, True, "Change a stock count", "Set how many of a product there are now.",
        {"product": field("string", "Name or code"), "stock": field("integer", "The new count")}, ["product", "stock"],
    ),
    "set_reorder": (
        set_reorder, True, "Change a reorder level", "Warn when a product is down to this many, so that more is made in time.",
        {"product": field("string", "Name or code"), "reorder_at": field("integer", "Warn at this level")}, ["product", "reorder_at"],
    ),
    "update_customer": (
        update_customer, True, "Update a customer", "Change a customer's contact person, email or phone.",
        {"customer": field("string", "Customer name"), "contact": field("string", "Person"), "email": field("string", "Email address"),
         "phone": field("string", "Phone number")}, ["customer"],
    ),
    "create_order": (
        create_order, True, "Create an order", "Create an order for a customer at today's prices.",
        {"customer": field("string", "Customer name"), "lines": field("array", "What they ordered", items=LINE), "due": field("string", "The date they want it, as 2027-03-31"),
         "reference": field("string", "The customer's own order number")}, ["customer", "lines"],
    ),
    "ship_order": (
        ship_order, True, "Ship an order", "Mark an order as shipped and take its products out of stock.",
        {"order": field("integer", "Order number")}, ["order"],
    ),
    "cancel_order": (
        cancel_order, True, "Cancel an order", "Cancel an order that hasn't shipped.", {"order": field("integer", "Order number")}, ["order"],
    ),
    "create_invoice": (
        create_invoice, True, "Create an invoice", "Create the invoice for an order. It isn't sent to anyone.",
        {"order": field("integer", "Order number"), "due_in_days": field("integer", "30 if left out")}, ["order"],
    ),
    "add_machine": (
        add_machine, True, "Add a machine", "Add a machine to the floor.",
        {"name": field("string", "Machine name"), "kind": field("string", "What it is, such as 5-axis mill")}, ["name"],
    ),
    "stop_machine": (
        stop_machine, True, "Record a machine stop", "Write down that a machine went down or stopped, and why. It doesn't control the machine.",
        {"machine": field("string", "Machine name"), "reason": field("string", "Why it stopped")}, ["machine", "reason"],
    ),
    "restart_machine": (
        restart_machine, True, "Record a restart", "Record that a stopped machine is back. It doesn't control the machine.",
        {"machine": field("string", "Machine name")}, ["machine"],
    ),
    "create_work_order": (
        create_work_order, True, "Create a work order", "Plan how many of a product to make, on which machine and by when.",
        {"product": field("string", "Name or code"), "quantity": field("integer", "How many"), "machine": field("string", "Machine name"),
         "due": field("string", "Date, such as 2027-03-31")}, ["product", "quantity", "machine", "due"],
    ),
    "report_output": (
        report_output, True, "Report parts made", "Add good parts to stock and record scrap for a work order.",
        {"work_order": field("integer", "Work order number"), "good": field("integer", "Good parts"), "scrap": field("integer", "Scrapped parts")},
        ["work_order", "good"],
    ),
    "mark_paid": (
        mark_paid, True, "Mark an invoice as paid", "Record that an invoice was paid. No money moves.",
        {"invoice": field("integer", "Invoice number")}, ["invoice"],
    ),
    **supply.OPERATIONS,
    **decisions.OPERATIONS,
    **making.OPERATIONS,
    **facts.OPERATIONS,
}


# Rules that only a person changes, on the desktop. No model is ever offered one of these, not even with an approval.
PERSONAL = {
    "keep_here": (
        keep_here, True, "Change who may read this", "Keep a customer or a supplier, with everything that hangs on it, away from models on other computers.",
        {"stays": field("boolean", "Whether it stays here"), "customer": field("string", "Name or number"), "supplier": field("string", "Name or number"), "every": field("string", "customer or supplier, for all of them")}, ["stays"],
    ),
    "take_back": (
        take_back, True, "Take a change back", "Put every record back as it was before one change, if nothing else altered it since.",
        {"change": field("integer", "Its number in the change log")}, ["change"],
    ),
    **facts.PERSONAL,
}
# Papers that others may have in their hands by now, and what a model elsewhere may have read. The other changes can be taken back.
STAYS_DONE = {"create_invoice", "create_purchase", "keep_here", "forget", "share_fact"}


def final(name, exact):
    """What a person is told before something that is meant to stay as it is, or None."""
    if name in ("keep_here", "share_fact") and exact["stays"] is False:
        return "What a model elsewhere has read once can't be taken back."
    return FINAL.get(name)


def operation(name, who="person"):
    found = OPERATIONS.get(name) or (PERSONAL.get(name) if who == "person" else None)
    if not found:
        raise Refused("There is no such operation.")
    return found


def accepts(name, arguments, who="person"):
    fields, needed = operation(name, who)[4:]
    if not isinstance(arguments, dict) or not set(needed) <= set(arguments) <= set(fields):
        raise Refused(f"This needs {', '.join(needed) or 'nothing'} and accepts {', '.join(fields) or 'nothing'}.")


def step(db, name, arguments, approved, who):
    if approved is not None and seal(name, arguments, details(db, name, arguments)[1]) != approved:
        raise Refused("The records changed after this was shown, so nothing was done. Ask again.")
    work, changes = operation(name, who)[:2]
    if not changes:
        return work(db, **arguments)
    before.watch(db)
    result = work(db, **arguments)
    seen = before.touched(db)
    entry = store.note(db, who, name, facts.logged(name, arguments, result) if name in facts.OPERATIONS or name in facts.PERSONAL else arguments, result["done"])
    if name not in STAYS_DONE:
        before.keep(db, entry, seen)
    if who != "person":  # A model learns what it was told before, and no more.
        return result
    return {**result, "touched": before.told(db, seen, written(db)), **({} if name in STAYS_DONE else {"change": entry})}


def run(path, name, arguments, approved=None, who="person", call=None):
    """Do one operation, entirely or not at all. `approved` is the seal of what a person saw and agreed to."""
    return run_all(path, [(name, arguments, approved)], who, call)[0]


def restore(path, name):
    """Go back to a copy of the records. What stays on this computer goes on staying here, also if the copy is older than that decision.
    If today's records are gone, empty or too damaged to say, everything stays here until a person decides again. A record that stays here
    and isn't in the copy is written down beside the records, by number and name, for the next copy that has it. A new customer may get
    the same number, and is someone else."""
    closed, beside, every = False, Path(path).with_name("staying.json"), {("customer", 0, ""), ("supplier", 0, "")}
    try:
        store.verify(path)
        with closing(store.reading(path)) as db:  # Not with `connect`, which would make good tables out of an empty file.
            if not db.execute("SELECT 1 FROM company").fetchone():
                raise ValueError("Nobody's records.")
            kept = {tuple(r) for r in db.execute("""SELECT kind, record, coalesce(CASE kind WHEN 'customer' THEN (SELECT name FROM customers WHERE id=record)
                                                    ELSE (SELECT name FROM suppliers WHERE id=record) END, '') FROM kept""")}
            free = {tuple(r) for r in db.execute("SELECT id, text FROM facts WHERE stays=0")}
    except Exception:  # Whatever is wrong with them.
        kept, free, closed = every, set(), True
    try:
        gone = {(str(kind), int(record), str(called)) for kind, record, called in json.loads(beside.read_text())} if beside.exists() else set()
    except Exception:
        kept, gone, closed = kept | every, set(), True
    left = kept | gone

    def note():
        fresh = beside.with_suffix(f".{secrets.token_hex(4)}")
        try:
            with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:  # Names, so for nobody else on this computer.
                stream.write(json.dumps(sorted(left)) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(fresh, beside)
        finally:
            fresh.unlink(missing_ok=True)

    def ready(draft):
        with closing(connect(draft)) as db:
            there = [(kind, *r) for kind in ("customer", "supplier") for r in db.execute(f"SELECT id, name FROM {kind}s")]
            held = {tuple(r) for r in db.execute("SELECT kind, record FROM kept")}
            told = [i for i, text in db.execute("SELECT id, text FROM facts WHERE stays=0") if (i, text) not in free]
        # The same number or the same name is enough to stay here. Only the same name is enough to be done with it.
        numbers, names = {(k, i) for k, i, _ in left}, {(k, n.casefold()) for k, _, n in left if n}
        missing = {(k, 0) for k, i, _ in left if not i} | {(k, i) for k, i, n in there if (k, i) in numbers or (k, n.casefold()) in names}
        changes = [("keep_here", {"stays": True, **({kind: record} if record else {"every": kind})}) for kind, record in sorted(missing - held, reverse=True)]
        if changes := changes + [("share_fact", {"fact": i, "stays": True}) for i in told]:
            run_all(draft, [(*c, None) for c in changes])
        note()  # All of them, in case this ends halfway.
        found = {(k, n.casefold()) for k, _, n in there}
        left.difference_update({r for r in left if not r[1] or (r[0], r[2].casefold()) in found})

    said = store.restore(path, name, ready)
    note()
    return {**said, "closed": closed}


def happened(path, call):
    """Whether the change of this call was made. If it wasn't, it can't be made any more: a call that comes late finds its number taken."""
    with closing(connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("INSERT OR IGNORE INTO calls VALUES(?,0)", (call,))
            done = db.execute("SELECT done FROM calls WHERE id=?", (call,)).fetchone()[0]
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        return bool(done)


NEAR = 1000  # Closed orders that the page has at hand. Older ones come when somebody looks for them.
OLDER = {
    "customer": "SELECT o.id FROM orders o JOIN customers c ON c.id=o.customer WHERE c.name=? ORDER BY o.id DESC LIMIT 5000",
    "product": "SELECT DISTINCT o.id FROM lines l JOIN orders o ON o.id=l.sale JOIN products p ON p.id=l.product WHERE p.name=? AND o.day>=date('now','-13 months') ORDER BY o.id DESC LIMIT 20000",
    "find": """SELECT o.id FROM orders o JOIN customers c ON c.id=o.customer LEFT JOIN invoices i ON i.sale=o.id
        WHERE instr(lower(c.name||' '||o.id||' '||o.reference||' '||coalesce(i.id,'')), lower(?1)) ORDER BY ?1 IN (o.id||'', coalesce(i.id,'')||'') DESC, o.id DESC LIMIT 200""",
}


def near(path, kind=None, what=""):
    """Orders with their invoices and customers, as the page works with them: everything that is open, and the newest of what is closed. Or, with a
    `kind`, those of one customer or product or that a word finds. `older` says how many closed ones were left out, and `habits` how many days each
    customer who owes something takes to pay, because the page can't work that out from a part."""
    with closing(connect(path)) as db:
        all_ = db.execute("SELECT count(*) FROM orders").fetchone()[0]
        if not kind and all_ <= NEAR:
            return {"orders": orders(db), "invoices": invoices(db), "customers": customers(db), "older": 0, "habits": {}, "people": 0}
        what = text(what, "Search", needed=False)
        db.execute("CREATE TEMP TABLE near(id INTEGER PRIMARY KEY)")
        db.execute(
            f"INSERT INTO near {OLDER[kind]}" if kind else """INSERT INTO near SELECT id FROM orders WHERE status='open' UNION SELECT sale FROM invoices WHERE paid IS NULL
            UNION SELECT id FROM (SELECT id FROM orders ORDER BY id DESC LIMIT ?)""",
            (what if kind else NEAR,),
        )
        db.execute("CREATE TEMP TABLE whose(id INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO whose SELECT DISTINCT customer FROM orders WHERE id IN (SELECT id FROM near)")
        if kind in (None, "find"):  # Also those who never ordered anything.
            db.execute("INSERT OR IGNORE INTO whose SELECT id FROM customers WHERE instr(lower(name||' '||contact), lower(?)) ORDER BY id DESC LIMIT ?", (what, 200 if kind else NEAR))
        # In place of the tables, as for the veil, so each is read as always. What a customer owes counts all of the orders, so that comes first.
        db.execute("CREATE TEMP VIEW customers AS SELECT * FROM main.customers WHERE id IN (SELECT id FROM temp.whose)")
        people = customers(db)
        habits = {
            name: [days, count]
            for name, days, count in db.execute(
                """SELECT c.name, avg(julianday(i.paid)-julianday(i.day)), count(*) FROM customers c JOIN orders o ON o.customer=c.id JOIN invoices i ON i.sale=o.id
                WHERE i.paid IS NOT NULL GROUP BY c.id"""
            )
        }
        for name, column in (("orders", "id"), ("lines", "sale"), ("invoices", "sale")):
            db.execute(f"CREATE TEMP VIEW {name} AS SELECT * FROM main.{name} WHERE {column} IN (SELECT id FROM temp.near)")
        held, rest = orders(db), db.execute("SELECT count(*) FROM main.customers").fetchone()[0] - len(people)
        return {"orders": held, "invoices": invoices(db), "customers": people, **({} if kind else {"older": all_ - len(held), "people": rest}), "habits": habits}


def run_veiled(path, name, arguments):
    """Read for a model on another computer. A record that stays here is, to it, a record that doesn't exist. It never changes anything
    itself: "that name is taken" would already say that someone is there. A person sees the change first, and what came of it."""
    accepts(name, arguments, "assistant")
    if OPERATIONS[name][1]:
        raise Refused("A person decides about each change.")
    with closing(connect(path)) as db:
        veil(db)
        stay = [r for some in staying(db).values() for r in some]
        try:
            return hushed(OPERATIONS[name][0](db, **arguments), stay)
        except Refused as error:
            raise Refused(hushed(str(error), stay)) from None


def meant(path, name, arguments):
    """What a model on another computer means, by number, so that no name it gives can reach a record that stays here."""
    accepts(name, arguments, "assistant")
    with closing(connect(path)) as db:
        veil(db)
        return details(db, name, arguments)[0]


def run_all(path, changes, who="person", call=None):
    """Do several, in their order: all of them, or nothing. Each is (name, arguments, seal). `call` is the number that the gate gave it."""
    for name, arguments, _ in changes:
        accepts(name, arguments, who)
    with closing(connect(path)) as db:
        if not company(db):
            raise Refused("Set up the company first.")
        db.execute("BEGIN IMMEDIATE")
        try:
            if call is not None and any(OPERATIONS[name][1] for name, _, _ in changes):
                if db.execute("SELECT 1 FROM calls WHERE id=?", (call,)).fetchone():
                    raise Refused("This came too late. It was called off, or it is already done.")
                db.execute("INSERT INTO calls VALUES(?,1)", (call,))
            results = [step(db, *change, who) for change in changes]
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        return results


# The line that shows each thing that is asked for. A workflow puts the source of a value beside it, and only a name may decide where.
LINES = {
    "add_customer": {"name": "Name", "contact": "Person", "email": "Email", "phone": "Phone"},
    "add_product": {"name": "Name", "price": "Price each", "sku": "Code", "stock": "In stock", "reorder_at": "Warn at"},
    "set_stock": {"product": "Product", "stock": "New count"},
    "set_reorder": {"product": "Product", "reorder_at": "New level"},
    "update_customer": {"customer": "Customer", "contact": "Person", "email": "Email", "phone": "Phone"},
    "create_order": {"customer": "Customer", "lines": "Product", "due": "Wanted by", "reference": "Their number"},
    "add_machine": {"name": "Name", "kind": "Kind"},
    "stop_machine": {"machine": "Machine", "reason": "Reason"},
    "restart_machine": {"machine": "Machine"},
    "create_work_order": {"product": "Product", "quantity": "Product", "machine": "Machine", "due": "Due"},
    "report_output": {"work_order": "Work order", "good": "Good parts to add", "scrap": "Scrap to add"},
    "ship_order": {"order": "Order"}, "cancel_order": {"order": "Order"}, "create_invoice": {"order": "Order", "due_in_days": "Due in days"}, "mark_paid": {"invoice": "Invoice"},
    **supply.LINES,
    **decisions.LINES,
    **making.LINES,
    **facts.LINES,
}


# Papers that keep their number and their words once they are written. The desktop says so before it writes one. The rest has a way back.
FINAL = {
    "create_purchase": "It can’t be changed afterwards. Nobody is told yet: you send it to the supplier yourself.",
    "create_invoice": "It can’t be changed afterwards. It isn’t sent to anyone.",
    "forget": facts.FINAL,
}


def seal(name, arguments, shown):
    return hashlib.sha256(json.dumps([name, arguments, shown], sort_keys=True).encode()).hexdigest()


def details(db, name, arguments):
    """A change in a form that can mean only one thing, and what a person has to see before approving it.

    Names become record numbers, so a record that is added or renamed later can't take the place of the one shown.
    """
    currency, tax = company(db)["currency"], company(db)["tax"]
    exact, shown = dict(arguments), []

    def show(label, value):
        shown.append([label, value if isinstance(value, str) else str(value)])

    def amount(value):
        return f"{value / 100:,.2f} {currency}"

    if name in supply.OPERATIONS:
        exact = supply.details(db, name, arguments, show, amount)
    elif name in making.OPERATIONS:
        exact = making.details(db, name, arguments, show, amount)
    elif name in facts.OPERATIONS or name in facts.PERSONAL:
        exact = facts.details(db, name, arguments, show)
    elif name in decisions.OPERATIONS:
        exact = decisions.details(db, name, arguments, show, currency)
    elif name == "add_customer":
        for key, label in (("name", "Name"), ("contact", "Person"), ("email", "Email"), ("phone", "Phone")):
            if arguments.get(key):
                show(label, text(arguments[key], label))
    elif name == "add_product":
        show("Name", text(arguments["name"], "Name"))
        show("Price each", amount(cents(arguments["price"], "Price")))
        if arguments.get("sku"):
            show("Code", text(arguments["sku"], "Code", 40))
        show("In stock", whole(arguments.get("stock", 0), "Stock"))
        show("Warn at", whole(arguments.get("reorder_at", 0), "The reorder level"))
    elif name == "set_stock":
        row = find(db, "products", arguments["product"], "Product")
        exact = {"product": row["id"], "stock": whole(arguments["stock"], "Stock")}
        show("Product", f"{row['name']} ({row['sku']})")
        show("In stock now", row["stock"])
        show("New count", exact["stock"])
    elif name == "set_reorder":
        row = find(db, "products", arguments["product"], "Product")
        exact = {"product": row["id"], "reorder_at": whole(arguments["reorder_at"], "The reorder level")}
        show("Product", f"{row['name']} ({row['sku']})")
        show("Warns at now", row["reorder"])
        show("New level", exact["reorder_at"])
    elif name == "update_customer":
        row = find(db, "customers", arguments["customer"], "Customer")
        exact["customer"] = row["id"]
        show("Customer", row["name"])
        for key, label in (("contact", "Person"), ("email", "Email"), ("phone", "Phone")):
            if arguments.get(key) is not None:
                exact[key] = text(arguments[key], label, 40 if key == "phone" else 120, False)
                show(label, f"{row[key] or 'none'} becomes {exact[key] or 'none'}")
    elif name == "create_order":
        who = find(db, "customers", arguments["customer"], "Customer")
        exact, total = {"customer": who["id"], "lines": []}, 0
        show("Customer", who["name"])
        if not isinstance(arguments["lines"], list) or not all(isinstance(line, dict) for line in arguments["lines"]):
            raise Refused("An order needs at least one product with a quantity.")
        for line in arguments["lines"]:
            row, quantity = find(db, "products", line.get("product"), "Product"), whole(line.get("quantity"), "Quantity", 1)
            exact["lines"].append({"product": row["id"], "quantity": quantity})
            show("Product", f"{quantity} × {row['name']} at {amount(row['price'])}")
            total += quantity * row["price"]
        if arguments.get("due"):
            exact["due"] = day(arguments["due"])
            show("Wanted by", exact["due"])
        if arguments.get("reference"):
            exact["reference"] = text(arguments["reference"], "Their number", 60)
            show("Their number", exact["reference"])
        show("Total before tax", amount(total))
    elif name == "add_machine":
        show("Name", text(arguments["name"], "Name", 60))
        if arguments.get("kind"):
            show("Kind", text(arguments["kind"], "Kind", 60))
    elif name == "keep_here":
        if arguments.get("every") in ("customer", "supplier") and set(arguments) == {"stays", "every"}:
            kind, exact = arguments["every"], {"stays": arguments["stays"], "every": arguments["every"]}
            show(f"{kind.capitalize()}s", f"All {db.execute(f'SELECT count(*) FROM {kind}s').fetchone()[0]:,}, and those that are still to come")
        else:
            kind, row = whose(db, arguments.get("customer"), arguments.get("supplier"))
            exact = {"stays": arguments["stays"], kind: row["id"]}
            show(kind.capitalize(), row["name"])
        hangs = "orders and invoices" if kind == "customer" else "prices, purchase orders and deliveries"
        show("From now on", f"No model on another computer sees it, or its {hangs}" if arguments["stays"] is True else f"A model on another computer may read it and its {hangs}, once you agree to that model")
    elif name == "take_back":
        did = db.execute("SELECT result FROM changes WHERE id=?", (whole(arguments["change"], "The change", 1),)).fetchone()
        if not did:
            raise Refused("There is no such change.")
        show("Take back", did[0])
    elif name in ("stop_machine", "restart_machine"):
        row = find(db, "machines", arguments["machine"], "Machine")
        exact["machine"] = row["id"]
        show("Machine", row["name"])
        show("Now", f"Stopped: {row['stopped']}" if row["stopped"] else "Not stopped")
        if name == "stop_machine":
            show("Reason", text(arguments["reason"], "The reason", 200))
    elif name == "create_work_order":
        row, place = find(db, "products", arguments["product"], "Product"), find(db, "machines", arguments["machine"], "Machine")
        exact = {"product": row["id"], "quantity": whole(arguments["quantity"], "Quantity", 1), "machine": place["id"], "due": day(arguments["due"])}
        show("Product", f"{exact['quantity']} × {row['name']}")
        show("Machine", place["name"])
        show("Due", exact["due"])
    elif name == "report_output":
        job = numbered(db, "jobs", arguments["work_order"], "Work order")
        exact = {"work_order": job["id"], "good": whole(arguments["good"], "Good parts"), "scrap": whole(arguments.get("scrap", 0), "Scrap")}
        show("Work order", f"{job['id']}, {numbered(db, 'products', job['product'], 'Product')['name']}")
        show("Made so far", f"{job['good']} of {job['quantity']}")
        show("Good parts to add", exact["good"])
        show("Scrap to add", exact["scrap"])
        for part in supply.takes(db, job["product"], exact["good"] + exact["scrap"]):
            show("Takes", f"{part['need']:,} {part['unit']} of {part['name']}, of {part['stock']:,} in stock")
    elif name in ("ship_order", "cancel_order", "create_invoice", "mark_paid"):
        bill = numbered(db, "invoices", arguments["invoice"], "Invoice") if name == "mark_paid" else None
        sale = numbered(db, "orders", bill["sale"] if bill else arguments["order"], "Order")
        exact = {"invoice": bill["id"]} if bill else {"order": sale["id"]}
        if bill:
            show("Invoice", bill["id"])
        show("Order", f"{sale['id']}, {sale['status']}")
        show("Customer", numbered(db, "customers", sale["customer"], "Customer")["name"])
        net = 0
        for line in rows(db, "SELECT p.name, l.quantity, l.price FROM lines l JOIN products p ON p.id=l.product WHERE l.sale=? ORDER BY l.id", sale["id"]):
            show("Product", f"{line['quantity']} × {line['name']} at {amount(line['price'])}")
            net += line["quantity"] * line["price"]
        if name == "create_invoice":
            exact["due_in_days"] = whole(arguments.get("due_in_days", 30), "Days until due")
            show("Due in days", exact["due_in_days"])
            net += (net * tax + 5000) // 10000
        show("Total" if bill or name == "create_invoice" else "Total before tax", amount(bill["total"] if bill else net))
    return exact, shown


def propose(path, name, arguments):
    """The exact change, what to show for it, and the seal that `run` checks when it is approved."""
    return propose_all(path, [(name, arguments)])[0][1:4]


def propose_all(path, changes):
    """Try several changes in their order and take them back again. Returns (name, exact arguments, what to show, seal, what it touches) for each.

    What is shown is what is sealed, read in the transaction that tried it. Nobody is asked to approve what would then be refused.
    """
    for name, arguments in changes:
        accepts(name, arguments)
    out = []
    with closing(connect(path)) as db:
        if not company(db):
            raise Refused("Set up the company first.")
        before.watch(db)
        db.execute("BEGIN IMMEDIATE")
        try:
            for name, arguments in changes:
                exact = details(db, name, arguments)[0]
                shown = details(db, name, exact)[1]
                operation(name)[0](db, **exact)
                out.append((name, exact, shown, seal(name, exact, shown), before.told(db, before.touched(db), written(db))))
        finally:
            db.execute("ROLLBACK")
    return out


def bring_in(path, read, keep):
    """What a file from another program holds, as the engine read it, shown or put into the records."""
    return bring.bring(connect, path, read, keep)


def load(path, kind, content):
    """Add customers or products from a CSV file, all of them or none."""
    if kind in supply.FILES:
        return supply.load(path, kind, content, connect)
    names = {
        "customers": {"name": "name company customer", "contact": "contact person", "email": "email", "phone": "phone telephone"},
        "products": {
            "name": "name product item", "price": "price", "sku": "sku code", "stock": "stock quantity qty", "reorder_at": "reorder reorder_at",
        },
    }
    if kind not in names:
        raise Refused("Choose what the file holds.")
    found = sheet(content, names[kind], OPERATIONS["add_customer" if kind == "customers" else "add_product"][5])
    add, count = (add_customer if kind == "customers" else add_product), 0
    with closing(connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            for number, values in found:
                try:
                    add(db, **values)
                except (Refused, TypeError) as error:
                    why = str(error) if isinstance(error, Refused) else "Something is missing."
                    raise Refused(f"Row {number}: {why} Nothing was added.") from None
                count += 1
            store.note(db, "person", f"import_{kind}", {"rows": count}, f"Added {count} {kind}.")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
    return {"done": f"Added {count} {kind}."}


def start(path, name, currency="USD", tax=0, sample=False, stays=()):
    """Set up the company once, empty or with a made-up one's records to try things on. `stays` are the kinds of records that no model elsewhere
    may read from the first moment on."""
    name = text(name, "Company name", 80)
    if currency not in CURRENCIES:
        raise Refused("Pick a currency.")
    tax = cents(tax, "Tax")
    if tax > 10000:
        raise Refused("Tax can be at most 100 percent.")
    with closing(connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            if company(db):
                raise Refused("The company is already set up.")
            db.execute("INSERT INTO company(id, name, currency, tax, sample) VALUES(1,?,?,?,?)", (name, currency, tax, bool(sample)))
            if sample:
                invent(db)
            for kind in stays:
                keep_here(db, True, every=kind)
            store.note(db, "person", "start", {"name": name, "sample": bool(sample), **({"stays": sorted(stays)} if stays else {})}, "Set up the company.")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        return company(db)


def rename(path, name):
    """A company that began with a list, and is given its name later."""
    name = text(name, "Company name", 80)
    with closing(connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("UPDATE company SET name=?", (name,))
            store.note(db, "person", "rename", {"name": name}, "Named the company.")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        return company(db)


def invent(db):
    """Six months of records for a made-up manufacturer of satellite parts. The addresses can't receive mail."""
    pick = random.Random(7)
    people = (
        "Meridian Satellites/Maya Ortiz", "Northstar Launch/Tom Becker", "Halcyon Orbital/Priya Raman", "Aquila Defense Systems/Ana Silva",
        "Redstone Avionics/Jack Moore", "Polar Ground Stations/Lena Fischer", "Tern Aerospace/Omar Haddad", "Cobalt Space Labs/Ruth Cole",
        "Vanguard Radar/Ivy Chen", "Lumen Optics/Sam Doyle", "Kestrel Drones/Nina Patel", "Atlas Test Range/Leo Grant",
    )
    for number, both in enumerate(people):
        firm, person = both.split("/")
        host = re.sub(r"[^a-z]", "", firm.lower())
        add_customer(db, firm, person, f"{person.split()[0].lower()}@{host}.example", f"555-01{number:02}")
    goods = (
        ("Star tracker", 18400, 9, 4), ("Reaction wheel", 12750, 12, 15), ("S-band radio", 7900, 21, 8), ("Sun sensor", 1450, 48, 20),
        ("Battery module", 5200, 18, 8), ("Solar panel", 9600, 26, 10), ("Magnetorquer", 2350, 7, 12), ("Wiring harness", 385.5, 140, 40),
        ("Thermal blanket", 640, 52, 15), ("Flight computer", 23900, 6, 3), ("Separation ring", 8150, 3, 5), ("Ground antenna", 31500, 4, 2),
    )
    for number, (name, price, stock, reorder) in enumerate(goods, 1):
        add_product(db, name, price, f"SP-{number:03}", stock, reorder)
    today = date.today()
    price = dict(db.execute("SELECT id, price FROM products").fetchall())
    for days in sorted((pick.randint(3, 170) for _ in range(46)), reverse=True) + [2, 1, 1, 0]:
        day = today - timedelta(days=days)
        ident = db.execute(
            "INSERT INTO orders(customer,day,status) VALUES(?,?,?)",
            (pick.randint(1, len(people)), day.isoformat(), "shipped" if days > 2 else "open"),
        ).lastrowid
        net = 0
        for product in pick.sample(sorted(price), pick.randint(1, 3)):
            quantity = pick.randint(1, 6)
            net += quantity * price[product]
            db.execute("INSERT INTO lines(sale,product,quantity,price) VALUES(?,?,?,?)", (ident, product, quantity, price[product]))
        if days > 5:
            due = day + timedelta(days=30)
            paid = due - timedelta(days=pick.randint(1, 20)) if days > 45 or pick.random() < 0.35 else None
            paid = None if paid and (paid > today or 45 < days < 80 and pick.random() < 0.3) else paid
            tax = (net * company(db)["tax"] + 5000) // 10000
            db.execute(
                "INSERT INTO invoices(sale,day,due,tax,total,paid) VALUES(?,?,?,?,?,?)",
                (ident, day.isoformat(), due.isoformat(), tax, net + tax, paid and paid.isoformat()),
            )
    now = datetime.now().replace(second=0, microsecond=0)
    floor = (
        ("Mill 1", "5-axis mill"), ("Mill 2", "5-axis mill"), ("Lathe 3", "Turning centre"), ("Laser 4", "Laser cutter"),
        ("Clean room 5", "Optics assembly"), ("Oven 6", "Composite curing"), ("Tester 7", "Vibration test"), ("Printer 8", "Metal printer"),
    )
    for name, kind in floor:
        add_machine(db, name, kind)
    reasons = ("Tool change", "Waiting for material", "Spindle too hot", "Coolant low", "Setup", "Sensor fault")
    for _ in range(26):
        machine, began = pick.randint(1, 8), now - timedelta(minutes=pick.randint(600, 9500))
        reason = "Spindle too hot" if machine == 2 and pick.random() < 0.8 else pick.choice(reasons)
        ended = began + timedelta(minutes=pick.randint(8, 95))
        db.execute("INSERT INTO stops(machine,reason,began,ended) VALUES(?,?,?,?)", (machine, reason, began.isoformat(timespec="minutes"), ended.isoformat(timespec="minutes")))
    for product, machine, quantity, good, scrap, due in (
        (2, 1, 40, 27, 1, 2), (11, 2, 12, 5, 2, -1), (4, 5, 60, 44, 0, 3), (7, 3, 24, 9, 0, 5), (6, 6, 16, 12, 1, 1), (8, 4, 200, 130, 6, 4), (12, 8, 4, 1, 0, 9), (1, 5, 10, 0, 0, 8),
    ):
        due = (today + timedelta(days=due)).isoformat()
        db.execute("INSERT INTO jobs(product,machine,quantity,good,scrap,due) VALUES(?,?,?,?,?,?)", (product, machine, quantity, good, scrap, due))
    began = (now - timedelta(minutes=38)).isoformat(timespec="minutes")
    db.execute("UPDATE machines SET stopped='Spindle too hot', since=? WHERE id=2", (began,))
    supply.invent(db, today)
    recall.invent(db, today)
    making.invent(db, today)
    decisions.invent(db, today)
    facts.invent(db, today)
    db.execute("DELETE FROM moves")
    db.execute("INSERT INTO moves(kind,record,day,change) VALUES('start',0,?,0)", ((today - timedelta(days=750)).isoformat(),))
    db.execute("INSERT INTO stops(machine,reason,began) VALUES(2,'Spindle too hot',?)", (began,))
