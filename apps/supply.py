"""Suppliers, materials, what a product is made of, purchase orders and deliveries: the buying side of the company's records.

`engine/src/supply.rs` works out what to order and when things arrive. This file only keeps the records, in the same way and under
the same gate as `business.py`. Placing a purchase order here writes it down. It sends nothing to a supplier and pays nobody.
"""

from contextlib import closing, contextmanager
from datetime import date, timedelta
import math
import random
import re
import sqlite3

from . import recall, store
from .records import MONEY, MOST, Refused, cents, day, field, find, numbered, rows, sheet, still_stays, text, whole

SCHEMA = """
CREATE TABLE suppliers(id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, contact TEXT NOT NULL,
    email TEXT NOT NULL, phone TEXT NOT NULL);
CREATE TABLE materials(id INTEGER PRIMARY KEY, code TEXT NOT NULL COLLATE NOCASE UNIQUE, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    unit TEXT NOT NULL, cost INTEGER NOT NULL CHECK(cost>=0), stock INTEGER NOT NULL CHECK(stock>=0), reorder INTEGER NOT NULL CHECK(reorder>=0));
CREATE TABLE recipes(product INTEGER NOT NULL REFERENCES products, material INTEGER NOT NULL REFERENCES materials,
    quantity INTEGER NOT NULL CHECK(quantity>0), PRIMARY KEY(product, material));
CREATE TABLE offers(supplier INTEGER NOT NULL REFERENCES suppliers, material INTEGER NOT NULL REFERENCES materials, price INTEGER NOT NULL CHECK(price>=0),
    days INTEGER NOT NULL CHECK(days>=0), least INTEGER NOT NULL CHECK(least>0), pack INTEGER NOT NULL CHECK(pack>0), PRIMARY KEY(supplier, material));
CREATE TABLE purchases(id INTEGER PRIMARY KEY, supplier INTEGER NOT NULL REFERENCES suppliers, day TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('open','received','cancelled')), reference TEXT NOT NULL DEFAULT '');
CREATE TABLE purchase_lines(id INTEGER PRIMARY KEY, purchase INTEGER NOT NULL REFERENCES purchases, material INTEGER NOT NULL REFERENCES materials,
    quantity INTEGER NOT NULL CHECK(quantity>0), price INTEGER NOT NULL CHECK(price>=0), due TEXT NOT NULL);
CREATE TABLE receipts(id INTEGER PRIMARY KEY, line INTEGER NOT NULL REFERENCES purchase_lines, day TEXT NOT NULL,
    good INTEGER NOT NULL CHECK(good>=0), bad INTEGER NOT NULL CHECK(bad>=0));
CREATE TABLE uses(id INTEGER PRIMARY KEY, material INTEGER NOT NULL REFERENCES materials, day TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0));
CREATE TABLE planning(id INTEGER PRIMARY KEY CHECK(id=1), service INTEGER NOT NULL, holding INTEGER NOT NULL, placing INTEGER NOT NULL, slip INTEGER NOT NULL);
CREATE INDEX uses_by_day ON uses(material, day);
CREATE INDEX lines_by_purchase ON purchase_lines(purchase);
CREATE INDEX receipts_by_line ON receipts(line);
"""
TERMS = "ALTER TABLE offers ADD COLUMN day TEXT NOT NULL DEFAULT '';\n"  # Since when a supplier asks this. Empty where nobody knows.
USUAL = {"service": 95, "holding": 20, "placing": 6000, "slip": 0}  # Percent, percent a year, cents an order, hundredths of a percent a week.


# Reading


def suppliers(db, search=""):
    found = rows(db, "SELECT * FROM suppliers WHERE instr(lower(name||' '||contact), lower(?)) ORDER BY name", text(search, "Search", needed=False))
    open_ = dict(db.execute("SELECT supplier, count(*) FROM purchases WHERE status='open' GROUP BY 1").fetchall())
    return [dict(row, open_purchases=open_.get(row["id"], 0)) for row in found]


def materials(db, search="", low_only=False):
    found = rows(db, "SELECT * FROM materials WHERE instr(lower(name||' '||code), lower(?)) ORDER BY name", text(search, "Search", needed=False))
    coming = dict(db.execute("SELECT l.material, sum(max(0, l.quantity - coalesce((SELECT sum(good) FROM receipts WHERE line=l.id), 0))) FROM purchase_lines l JOIN purchases p ON p.id=l.purchase WHERE p.status='open' GROUP BY 1").fetchall())
    into = {}
    for row in rows(db, "SELECT r.material, p.name product, r.quantity FROM recipes r JOIN products p ON p.id=r.product ORDER BY p.name"):
        into.setdefault(row["material"], []).append({"product": row["product"], "quantity": row["quantity"]})
    offers = {}
    for row in rows(db, "SELECT o.material, s.name supplier, o.price, o.days, o.least, o.pack FROM offers o JOIN suppliers s ON s.id=o.supplier ORDER BY o.price"):
        offers.setdefault(row.pop("material"), []).append(row)
    out = [dict(row, low=bool(row["counted"]) and row["stock"] <= row["reorder"], on_order=max(0, coming.get(row["id"], 0)), goes_into=into.get(row["id"], []), offers=offers.get(row["id"], [])) for row in found]
    return [row for row in out if row["low"]] if low_only else out


def purchases(db, search="", open_only=False):
    """Purchase orders with their lines, newest first."""
    said, today = text(search, "Search", needed=False).lower(), date.today().isoformat()
    lines = {}
    for line in rows(db, """SELECT l.purchase, l.id, m.name material, m.unit, l.quantity, l.price, l.due, coalesce(sum(r.good), 0) good, coalesce(sum(r.bad), 0) bad, max(r.day) last
            FROM purchase_lines l JOIN materials m ON m.id=l.material LEFT JOIN receipts r ON r.line=l.id GROUP BY l.id ORDER BY l.id"""):
        lines.setdefault(line.pop("purchase"), []).append(line)
    found = []
    for order in rows(db, "SELECT p.id, s.name supplier, p.day, p.status, p.reference FROM purchases p JOIN suppliers s ON s.id=p.supplier WHERE (p.status='open' OR NOT ?) ORDER BY p.day DESC, p.id DESC", bool(open_only)):
        mine = lines.get(order["id"], [])
        if said and said not in f"{order['id']} {order['supplier']} {order['reference']} {' '.join(line['material'] for line in mine)}".lower():
            continue
        late = order["status"] == "open" and any(line["due"] < today and line["good"] < line["quantity"] for line in mine)
        found.append(dict(order, lines=mine, late=late, total=sum(line["quantity"] * line["price"] for line in mine)))
    return found


def planning(db):
    """The rules that a plan follows."""
    found = rows(db, "SELECT service, holding, placing, slip FROM planning")
    return found[0] if found else dict(USUAL)


def starved(db):
    """Open work that lacks a material. The soonest work takes from the shelf first, then from the deliveries that are due first."""
    shelf = dict(db.execute("SELECT id, stock FROM materials WHERE counted").fetchall())  # Of the others nobody knows whether they are short.
    names = dict(db.execute("SELECT id, name FROM materials").fetchall())
    coming, out, today = {}, {}, date.today().isoformat()
    for line in rows(db, """SELECT l.purchase, l.material, l.due, s.name supplier, l.quantity - coalesce((SELECT sum(good) FROM receipts WHERE line=l.id), 0) rest FROM purchase_lines l
            JOIN purchases p ON p.id=l.purchase JOIN suppliers s ON s.id=p.supplier WHERE p.status='open' ORDER BY l.due, l.id"""):
        if line["rest"] > 0:
            coming.setdefault(line["material"], []).append(line)
    for job in rows(db, "SELECT j.id, r.material, r.quantity * (j.quantity - j.good) need FROM jobs j JOIN recipes r ON r.product=j.product WHERE j.finished IS NULL ORDER BY j.due, j.id"):
        if job["material"] not in shelf:
            continue
        short = job["need"] - min(job["need"], shelf[job["material"]])
        shelf[job["material"]] -= job["need"] - short
        for line in coming.get(job["material"], []):
            part = min(short, line["rest"])
            line["rest"] -= part
            short -= part
            if part and line["due"] < today:
                out.setdefault(("delivery", line["purchase"]), {"kind": "delivery", "purchase": line["purchase"], "supplier": line["supplier"], "material": names[job["material"]], "since": line["due"], "jobs": []})["jobs"].append(job["id"])
        if short > 0:
            one = out.setdefault(("part", job["material"]), {"kind": "part", "material": names[job["material"]], "short": 0, "since": "", "jobs": []})
            one["short"] += short
            one["jobs"].append(job["id"])
    return [dict(one, jobs=sorted(set(one["jobs"]))) for one in out.values()]


def everything(db):
    """All that the engine needs to plan."""
    plan, lines = planning(db), {}
    for line in rows(db, "SELECT l.id, l.purchase, p.supplier, l.material, l.quantity, l.price, p.day, l.due, p.status='open' open FROM purchase_lines l JOIN purchases p ON p.id=l.purchase WHERE p.status!='cancelled' ORDER BY l.id"):
        lines[line["id"]] = dict(line, open=bool(line["open"]), arrivals=[])
    for one in rows(db, "SELECT line, day, good, bad FROM receipts ORDER BY day, id"):
        if one["line"] in lines:
            lines[one["line"]]["arrivals"].append({k: one[k] for k in ("day", "good", "bad")})
    jobs = {}
    for part in rows(db, "SELECT j.id, j.due, r.material, r.quantity * (j.quantity - j.good) quantity FROM jobs j JOIN recipes r ON r.product=j.product WHERE j.finished IS NULL"):
        jobs.setdefault(part["id"], {"id": part["id"], "due": part["due"], "parts": []})["parts"].append({"material": part["material"], "quantity": part["quantity"]})
    return {"today": date.today().isoformat(), "service": plan["service"] / 100, "holding": plan["holding"] / 100, "placing": plan["placing"], "slip": plan["slip"] / 10000,
            "suppliers": rows(db, "SELECT id FROM suppliers ORDER BY name"), "materials": rows(db, "SELECT id, stock, reorder, cost FROM materials ORDER BY name"), "offers": rows(db, "SELECT supplier, material, price, days, least, pack FROM offers"),
            "uses": rows(db, "SELECT material, day, sum(quantity) quantity FROM uses GROUP BY material, day"), "lines": list(lines.values()), "jobs": list(jobs.values())}


def signals(db):
    """Counts in the company's own records that may say earlier than the past use what will be needed: [day, how many, their sum]."""
    asked = {
        "orders": "SELECT o.day, count(DISTINCT o.id), sum(l.quantity) FROM orders o JOIN lines l ON l.sale=o.id GROUP BY o.day",
        # An invoice counts on the day after it was due, since nobody knew it sooner.
        "overdue": "SELECT date(due, '+1 day'), count(*), count(*) FROM invoices WHERE (paid IS NULL OR paid>due) AND due<date('now', 'localtime') GROUP BY due",
        "stops": "SELECT substr(began, 1, 10), count(*), count(*) FROM stops GROUP BY 1",
    }
    return {name: [list(row) for row in db.execute(sql).fetchall()] for name, sql in asked.items()}


# Changing


def takes(db, product, count, place=None):
    """What this many parts are made of, and how much of it is there. With a place, only what has gone in up to that step."""
    parts = rows(db, """SELECT m.id, m.name, m.unit, m.stock, r.quantity * ? need FROM recipes r JOIN materials m ON m.id=r.material LEFT JOIN steps s ON s.id=r.step
        WHERE r.product=? AND (? IS NULL OR coalesce(s.place, 1) <= ?) ORDER BY m.name""", count, product, place, place)
    for part in parts:
        if part["need"] > MOST:
            raise Refused(f"That would take {part['need']:,} {part['unit']} of {part['name']}. Check what one of them is made of.")
    return parts


def use(db, product, count, made=None, place=None):
    """Take what these parts were made of off the shelf. Says so where the count can't be right."""
    wrong = []
    for part in takes(db, product, count, place):
        need = part["need"]
        db.execute("UPDATE materials SET stock=max(0, stock-?) WHERE id=?", (need, part["id"]))
        db.execute("INSERT INTO uses(material,day,quantity,made) VALUES(?,?,?,?)", (part["id"], date.today().isoformat(), need, made))
        if need > part["stock"]:
            wrong.append(f"{part['name']} ({need} used, {part['stock']} counted)")
    return f" Count these again, since more was used than was there: {', '.join(wrong)}." if wrong else ""


def add_supplier(db, name, contact="", email="", phone=""):
    email = text(email, "Email", needed=False)
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise Refused(f"{email} isn't an email address.")
    try:
        ident = db.execute("INSERT INTO suppliers(name,contact,email,phone) VALUES(?,?,?,?)", (text(name, "Name"), text(contact, "Contact", needed=False), email, text(phone, "Phone", 40, False))).lastrowid
    except sqlite3.IntegrityError:
        raise Refused(f"There is already a supplier called {text(name, 'Name')}.") from None
    still_stays(db, "supplier", ident, text(name, "Name"))
    return {"done": f"Added {text(name, 'Name')}.", "id": ident}


def add_material(db, name, code="", unit="pieces", cost=0, stock=0, reorder_at=0):
    name, code = text(name, "Name"), text(code, "Code", 40, False)
    code = code or f"M-{db.execute('SELECT coalesce(max(id), 0) + 1 FROM materials').fetchone()[0]:03}"
    try:
        ident = db.execute("INSERT INTO materials(code,name,unit,cost,stock,reorder) VALUES(?,?,?,?,?,?)",
                           (code, name, text(unit, "Unit", 20), cents(cost, "Cost"), whole(stock, "Stock"), whole(reorder_at, "The reorder level"))).lastrowid
    except sqlite3.IntegrityError:
        raise Refused(f"There is already a material called {name} or with the code {code}.") from None
    return {"done": f"Added {name}.", "id": ident}


def count_material(db, material, stock):
    row, now = find(db, "materials", material, "Material"), whole(stock, "Stock")
    db.execute("UPDATE materials SET stock=? WHERE id=?", (now, row["id"]))
    return {"done": f"{row['name']}: {row['stock']} is now {now} {row['unit']}."}


def set_level(db, material, reorder_at):
    row, level = find(db, "materials", material, "Material"), whole(reorder_at, "The reorder level")
    db.execute("UPDATE materials SET reorder=? WHERE id=?", (level, row["id"]))
    return {"done": f"{row['name']} is ordered at {level} {row['unit']} now. Before, it was {row['reorder']}."}


def set_offer(db, supplier, material, price, days, least=1, pack=1):
    who, row = find(db, "suppliers", supplier, "Supplier"), find(db, "materials", material, "Material")
    many = whole(days, "Days to deliver")
    if many > 1000:
        raise Refused("Delivery can take at most 1,000 days.")
    price = cents(price, "Price")
    db.execute("INSERT INTO offers VALUES(?,?,?,?,?,?,?) ON CONFLICT(supplier, material) DO UPDATE SET price=excluded.price, days=excluded.days, least=excluded.least, pack=excluded.pack, day=excluded.day",
               (who["id"], row["id"], price, many, whole(least, "The least amount", 1), whole(pack, "The pack", 1), date.today().isoformat()))
    if not row["cost"]:
        db.execute("UPDATE materials SET cost=? WHERE id=?", (price, row["id"]))
    return {"done": f"{who['name']} sells {row['name']} and needs {many} days."}


def set_recipe(db, product, material, quantity, step=None):
    made, row, many = find(db, "products", product, "Product"), find(db, "materials", material, "Material"), whole(quantity, "Quantity")
    from .making import which  # That one needs this file first.

    old = db.execute("SELECT step FROM recipes WHERE product=? AND material=?", (made["id"], row["id"])).fetchone()
    at = which(db, made, step) if step not in (None, "") else None
    db.execute("DELETE FROM recipes WHERE product=? AND material=?", (made["id"], row["id"]))
    if many:
        db.execute("INSERT INTO recipes(product,material,quantity,step) VALUES(?,?,?,?)", (made["id"], row["id"], many, at["id"] if at else old and old[0]))
    return {"done": f"One {made['name']} takes {many} {row['unit']} of {row['name']}{', at “' + at['name'] + '”' if at else ''}." if many else f"{made['name']} no longer takes {row['name']}."}


def price_of(db, supplier, row):
    offer = rows(db, "SELECT price, days, least, pack FROM offers WHERE supplier=? AND material=?", supplier, row["id"])
    return offer[0] if offer else None


def expected(line, due, offer):
    """The day on which a line has to arrive: its own, the order's, or what the supplier usually needs."""
    when = day(line.get("due") or due) if line.get("due") or due else (date.today() + timedelta(days=offer["days"])).isoformat()
    if when < date.today().isoformat():
        raise Refused("A delivery can't be due before today.")
    return when


def create_purchase(db, supplier, lines, due=None, reference=""):
    who = find(db, "suppliers", supplier, "Supplier")
    if not isinstance(lines, list) or not 0 < len(lines) <= 200 or not all(isinstance(line, dict) and set(line) <= {"material", "quantity", "due"} for line in lines):
        raise Refused("A purchase order needs at least one material with a quantity.")
    today, total = date.today(), 0
    ident = db.execute("INSERT INTO purchases(supplier,day,status,reference) VALUES(?,?,'open',?)", (who["id"], today.isoformat(), text(reference, "Your reference", 60, False))).lastrowid
    for line in lines:
        row, many = find(db, "materials", line.get("material"), "Material"), whole(line.get("quantity"), "Quantity", 1)
        offer = price_of(db, who["id"], row)
        if not offer:
            raise Refused(f"{who['name']} has no price for {row['name']} here. Enter what it asks for it first.")
        if many < offer["least"] or many % offer["pack"]:
            raise Refused(f"{who['name']} sells {row['name']} from {offer['least']} {row['unit']} up, in packs of {offer['pack']}.")
        db.execute("INSERT INTO purchase_lines(purchase,material,quantity,price,due) VALUES(?,?,?,?,?)", (ident, row["id"], many, offer["price"], expected(line, due, offer)))
        total += many * offer["price"]
        if total > MONEY:
            raise Refused("The order is too large. Check the quantities.")
    return {"done": f"Purchase order {ident} for {who['name']} is written down. It wasn't sent.", "id": ident, "total": total}


def awaited(db, order, row, line=None):
    """The line of an order that a delivery of this material belongs to: the one that was picked, or the first that waits."""
    lines = rows(db, "SELECT l.id, l.due, l.quantity, coalesce((SELECT sum(good) FROM receipts WHERE line=l.id), 0) good FROM purchase_lines l WHERE l.purchase=? AND l.material=? ORDER BY l.due, l.id", order["id"], row["id"])
    if not lines:
        raise Refused(f"{row['name']} isn't on purchase order {order['id']}.")
    if line is not None:
        lines = [x for x in lines if x["id"] == whole(line, "The line", 1)]
        if not lines:
            raise Refused(f"That line isn't {row['name']} on purchase order {order['id']}.")
    return next((x for x in lines if x["good"] < x["quantity"]), lines[-1])


def receive(db, purchase, material, good, bad=0, line=None, batch=""):
    order, row = numbered(db, "purchases", purchase, "Purchase order"), find(db, "materials", material, "Material")
    if order["status"] != "open":
        raise Refused(f"Purchase order {order['id']} is already {order['status']}.")
    good, bad, batch = whole(good, "Good ones"), whole(bad, "Rejected ones"), text(batch, "The batch", 60, needed=False)
    if not good + bad:
        raise Refused("Enter how many arrived.")
    line = awaited(db, order, row, line)
    if good > line["quantity"] - line["good"] or line["good"] == line["quantity"]:
        raise Refused(f"Only {line['quantity'] - line['good']} more {row['unit']} of {row['name']} were expected on purchase order {order['id']} for {line['due']}.")
    db.execute("INSERT INTO receipts(line,day,good,bad,batch) VALUES(?,?,?,?,?)", (line["id"], date.today().isoformat(), good, bad, batch))
    db.execute("UPDATE materials SET stock=stock+? WHERE id=?", (good, row["id"]))
    rest = db.execute("SELECT count(*) FROM purchase_lines l WHERE purchase=? AND quantity > coalesce((SELECT sum(good) FROM receipts WHERE line=l.id), 0)", (order["id"],)).fetchone()[0]
    if not rest:
        db.execute("UPDATE purchases SET status='received' WHERE id=?", (order["id"],))
    return {"done": f"{good} {row['unit']} of {row['name']} are in stock.{f' {bad} were rejected.' if bad else ''} {'The order is complete.' if not rest else 'More is still to come.'}"}


def cancel_purchase(db, purchase):
    order = numbered(db, "purchases", purchase, "Purchase order")
    if order["status"] != "open":
        raise Refused(f"Purchase order {order['id']} is already {order['status']}.")
    part = rows(db, "SELECT 1 FROM receipts r JOIN purchase_lines l ON l.id=r.line WHERE l.purchase=?", order["id"])
    # What came stays in the books. What is missing isn't waited for any more, and still counts against the supplier.
    db.execute("UPDATE purchases SET status=? WHERE id=?", ("received" if part else "cancelled", order["id"]))
    return {"done": f"Purchase order {order['id']} is {'closed with what came' if part else 'cancelled'}. Tell the supplier, since nothing was sent."}


def set_planning(db, service=None, holding=None, placing=None, slip=None):
    now = planning(db)
    if service is not None:
        now["service"] = whole(service, "The share of rounds without a gap", 50)
        if now["service"] > 99:
            raise Refused("No plan can promise more than 99 of 100. Pick 50 to 99.")
    if holding is not None:
        now["holding"] = whole(holding, "What keeping stock costs")
        if now["holding"] > 100:
            raise Refused("Keeping stock can cost at most 100 percent a year.")
    if placing is not None:
        now["placing"] = cents(placing, "What placing an order costs")
    if slip is not None:
        now["slip"] = cents(slip, "What a week's delay costs")
        if now["slip"] > 10000:
            raise Refused("A week's delay can cost at most 100 percent.")
    db.execute("INSERT OR REPLACE INTO planning VALUES(1,:service,:holding,:placing,:slip)", now)
    return {"done": "The plan follows these rules now."}


SEARCH = field("string", "Part of a name. Leave out for all of them.")
MATERIAL = field("string", "Name or code")
OPERATIONS = {
    "suppliers": (suppliers, False, "Look up suppliers", "Suppliers, and how many purchase orders are open with each.", {"search": SEARCH}, []),
    "materials": (materials, False, "Look up materials", "What the company buys: stock, what is on order, who sells it and what it goes into.", {"search": SEARCH, "low_only": field("boolean", "Only those at or under their reorder level")}, []),
    "purchases": (purchases, False, "Look up purchase orders", "Purchase orders with their lines, what arrived and what is late.", {"search": SEARCH, "open_only": field("boolean", "Only open ones")}, []),
    "trace_delivery": (recall.trace, False, "Trace a delivery", "Which orders have something from a delivery, for a recall: surely, maybe, or not at all. Give its batch or its purchase order.", {"batch": field("string", "The supplier's batch or lot number"), "purchase": field("integer", "Purchase order number"), "material": MATERIAL}, []),
    "planning": (planning, False, "See the planning rules", "How sure the plan has to be, and what stock, orders and delays cost.", {}, []),
    "add_supplier": (add_supplier, True, "Add a supplier", "Add a supplier.", {"name": field("string", "Company name"), "contact": field("string", "Person"), "email": field("string", "Email address"), "phone": field("string", "Phone number")}, ["name"]),
    "add_material": (add_material, True, "Add a material", "Put a new kind of material on the list. To buy one that is on it, create a purchase.", {"name": field("string", "Name"), "code": field("string", "Its code"), "unit": field("string", "What it is counted in, such as pieces, m or kg"), "cost": field("number", "What one costs, such as 12.5"), "stock": field("integer", "How many there are"), "reorder_at": field("integer", "Warn at this level")}, ["name"]),
    "count_material": (count_material, True, "Change a material's count", "Set how much of a material there is now.", {"material": MATERIAL, "stock": field("integer", "The new count")}, ["material", "stock"]),
    "set_level": (set_level, True, "Change a material's reorder level", "Warn when a material is down to this much, so that more is bought in time.", {"material": MATERIAL, "reorder_at": field("integer", "The new level")}, ["material", "reorder_at"]),
    "set_offer": (set_offer, True, "Change a supplier's terms", "Set what a supplier asks for a material and how long it takes.", {"supplier": field("string", "Supplier name"), "material": MATERIAL, "price": field("number", "Price each"), "days": field("integer", "Days until it arrives"), "least": field("integer", "The least that it sells"), "pack": field("integer", "It sells whole packs of this many")}, ["supplier", "material", "price", "days"]),
    "set_recipe": (set_recipe, True, "Change what a product is made of", "Set how much of a material one product takes. 0 takes it off the list.", {"product": field("string", "Name or code"), "material": MATERIAL, "quantity": field("integer", "For one product"),
                    "step": field("string", "The step that needs it, by name or place. The first one if left out")}, ["product", "material", "quantity"]),
    "create_purchase": (create_purchase, True, "Create a purchase order", "Buy material from a supplier: write down an order at its price. It isn't sent to anyone.", {"supplier": field("string", "Supplier name"), "lines": field("array", "What to buy", items={"type": "object", "properties": {"material": MATERIAL, "quantity": field("integer", "How many"), "due": field("string", "Only if this one is due on another day")}, "required": ["material", "quantity"]}), "due": field("string", "Date, such as 2027-03-31. Leave out for the supplier's usual time"), "reference": field("string", "Your own number for it")}, ["supplier", "lines"]),
    "receive": (receive, True, "Record a delivery", "Write down a delivery: what arrived goes into stock, and what was rejected is noted.", {"purchase": field("integer", "Purchase order number"), "material": MATERIAL, "good": field("integer", "Good ones"), "bad": field("integer", "Rejected ones"), "line": field("integer", "The line's number, if the order has this material more than once"), "batch": field("string", "The supplier's batch or lot number")}, ["purchase", "material", "good"]),
    "cancel_purchase": (cancel_purchase, True, "Close a purchase order", "Cancel a purchase order: stop waiting for what hasn't arrived.", {"purchase": field("integer", "Purchase order number")}, ["purchase"]),
    "set_planning": (set_planning, True, "Change the planning rules", "Set how sure the plan has to be, and what stock, orders and delays cost.", {"service": field("integer", "In how many of 100 rounds a material must not run out"), "holding": field("integer", "What keeping stock costs, in percent of its value a year"), "placing": field("number", "What placing one order costs"), "slip": field("number", "What a week's delay costs, in percent of the customer's order")}, []),
}
LINES = {
    "add_supplier": {"name": "Name", "contact": "Person", "email": "Email", "phone": "Phone"},
    "add_material": {"name": "Name", "code": "Code", "unit": "Counted in", "cost": "Cost each", "stock": "In stock", "reorder_at": "Warn at"},
    "count_material": {"material": "Material", "stock": "New count"},
    "set_level": {"material": "Material", "reorder_at": "New level"},
    "set_offer": {"supplier": "Supplier", "material": "Material", "price": "Price each", "days": "Days to deliver", "least": "Sold from", "pack": "In packs of"},
    "set_recipe": {"product": "Product", "material": "Material", "quantity": "For one product", "step": "Goes in at"},
    "create_purchase": {"supplier": "Supplier", "lines": "Material", "due": "Due", "reference": "Your reference"},
    "receive": {"purchase": "Purchase order", "material": "Material", "good": "Good ones to add", "bad": "Rejected", "line": "Promised for", "batch": "Batch"},
    "cancel_purchase": {"purchase": "Purchase order"},
    "set_planning": {"service": "Rounds of 100 without a gap", "holding": "Keeping stock, percent a year", "placing": "Placing an order", "slip": "A week's delay, percent of the order"},
}


def details(db, name, arguments, show, amount):
    """The part of `business.details` for these operations."""
    exact, line = dict(arguments), LINES[name]
    if name == "add_supplier":
        for key in ("name", "contact", "email", "phone"):
            if arguments.get(key):
                show(line[key], text(arguments[key], line[key]))
    elif name == "add_material":
        show("Name", text(arguments["name"], "Name"))
        if arguments.get("code"):
            show("Code", text(arguments["code"], "Code", 40))
        show("Counted in", text(arguments.get("unit", "pieces"), "Unit", 20))
        show("Cost each", amount(cents(arguments.get("cost", 0), "Cost")))
        show("In stock", whole(arguments.get("stock", 0), "Stock"))
        show("Warn at", whole(arguments.get("reorder_at", 0), "The reorder level"))
    elif name == "count_material":
        row = find(db, "materials", arguments["material"], "Material")
        exact = {"material": row["id"], "stock": whole(arguments["stock"], "Stock")}
        show("Material", f"{row['name']} ({row['code']})")
        show("In stock now", f"{row['stock']} {row['unit']}")
        show("New count", exact["stock"])
    elif name == "set_level":
        row = find(db, "materials", arguments["material"], "Material")
        exact = {"material": row["id"], "reorder_at": whole(arguments["reorder_at"], "The reorder level")}
        show("Material", f"{row['name']} ({row['code']})")
        show("Ordered at now", f"{row['reorder']} {row['unit']}")
        show("New level", exact["reorder_at"])
    elif name == "set_offer":
        who, row = find(db, "suppliers", arguments["supplier"], "Supplier"), find(db, "materials", arguments["material"], "Material")
        exact.update(supplier=who["id"], material=row["id"])
        now = price_of(db, who["id"], row)
        show("Supplier", who["name"])
        show("Material", f"{row['name']} ({row['code']})")
        if now:
            show("Now", f"{amount(now['price'])} each in {now['days']} days, from {now['least']} up in packs of {now['pack']}")
        show("Price each", amount(cents(arguments["price"], "Price")))
        show("Days to deliver", whole(arguments["days"], "Days to deliver"))
        show("Sold from", whole(arguments.get("least", 1), "The least amount", 1))
        show("In packs of", whole(arguments.get("pack", 1), "The pack", 1))
    elif name == "set_recipe":
        made, row = find(db, "products", arguments["product"], "Product"), find(db, "materials", arguments["material"], "Material")
        exact = {"product": made["id"], "material": row["id"], "quantity": whole(arguments["quantity"], "Quantity")}
        now = rows(db, "SELECT quantity FROM recipes WHERE product=? AND material=?", made["id"], row["id"])
        show("Product", made["name"])
        show("Material", f"{row['name']} ({row['code']})")
        show("Now", f"{now[0]['quantity'] if now else 0} {row['unit']}")
        show("For one product", f"{exact['quantity']} {row['unit']}")
        if arguments.get("step") not in (None, ""):
            from .making import which
            one = which(db, made, arguments["step"])
            exact["step"] = one["name"]
            show("Goes in at", f"{one['place']}, {one['name']}")
    elif name == "create_purchase":
        who, total = find(db, "suppliers", arguments["supplier"], "Supplier"), 0
        exact = {"supplier": who["id"], "lines": []}
        show("Supplier", who["name"])
        if not isinstance(arguments["lines"], list) or not all(isinstance(x, dict) for x in arguments["lines"]):
            raise Refused("A purchase order needs at least one material with a quantity.")
        for x in arguments["lines"]:
            row, many = find(db, "materials", x.get("material"), "Material"), whole(x.get("quantity"), "Quantity", 1)
            offer = price_of(db, who["id"], row)
            if not offer:
                raise Refused(f"{who['name']} has no price for {row['name']} here. Enter what it asks for it first.")
            when = expected(x, arguments.get("due"), offer)  # Settled now, so that other terms can't move it later.
            exact["lines"].append({"material": row["id"], "quantity": many, "due": when})
            show("Material", f"{many:,} {row['unit']} of {row['name']} at {amount(offer['price'])}, for {when}")
            total += many * offer["price"]
        if arguments.get("due"):
            exact["due"] = day(arguments["due"])
            show("Due", exact["due"])
        if arguments.get("reference"):
            exact["reference"] = text(arguments["reference"], "Your reference", 60)
            show("Your reference", exact["reference"])
        show("Total", amount(total))
        show("Sent to the supplier", "No")
    elif name in ("receive", "cancel_purchase"):
        order = numbered(db, "purchases", arguments["purchase"], "Purchase order")
        exact["purchase"] = order["id"]
        show("Purchase order", order["id"])
        show("Supplier", numbered(db, "suppliers", order["supplier"], "Supplier")["name"])
        if name == "receive":
            row = find(db, "materials", arguments["material"], "Material")
            exact.update(material=row["id"], good=whole(arguments["good"], "Good ones"), bad=whole(arguments.get("bad", 0), "Rejected ones"))
            line = awaited(db, order, row, arguments.get("line"))
            exact["line"] = line["id"]
            show("Material", f"{row['name']} ({row['code']})")
            show("Promised for", f"{line['due']}, {line['quantity'] - line['good']:,} {row['unit']} still to come")
            show("Good ones to add", exact["good"])
            show("Rejected", exact["bad"])
            if arguments.get("batch"):
                exact["batch"] = text(arguments["batch"], "The batch", 60)
                show("Batch", exact["batch"])
        for x in rows(db, "SELECT m.name, m.unit, l.quantity, coalesce((SELECT sum(good) FROM receipts WHERE line=l.id), 0) good FROM purchase_lines l JOIN materials m ON m.id=l.material WHERE l.purchase=? ORDER BY l.id", order["id"]):
            show("Arrived so far", f"{x['good']} of {x['quantity']} {x['unit']} of {x['name']}")
    elif name == "set_planning":
        now = planning(db)
        for key, value in (("service", str(now["service"])), ("holding", str(now["holding"])), ("placing", amount(now["placing"])), ("slip", f"{now['slip'] / 100:g}")):
            if arguments.get(key) is not None:
                show(line[key], f"{value} becomes {arguments[key]}")
    return exact


# Files. What comes out of another program, with the headings that such programs use.

FILES = {
    "suppliers": ({"name": "name supplier vendor company", "contact": "contact person", "email": "email", "phone": "phone telephone"}, ["name"]),
    "materials": ({"name": "name material item part description", "code": "code sku number", "unit": "unit uom", "cost": "cost price", "stock": "stock quantity qty on_hand", "reorder_at": "reorder reorder_at min minimum"}, ["name"]),
    "purchases": ({"supplier": "supplier vendor", "material": "material item part description article", "quantity": "quantity qty ordered_quantity ordered_qty quantity_ordered qty_ordered", "ordered": "ordered order_date po_date day date created",
                   "due": "due promised due_date promised_date need_by delivery_date confirmed", "came": "received received_date receipt_date arrived delivered actual_date", "good": "received_quantity quantity_received qty_received received_qty good",
                   "bad": "rejected bad rejected_quantity", "price": "price unit_price cost unit_cost", "batch": "batch lot batch_number lot_number charge", "reference": "po order purchase_order po_number order_number document reference"}, ["supplier", "material", "quantity", "ordered", "due"]),
    "uses": ({"material": "material item part description article", "day": "day date used_on issue_date", "quantity": "quantity qty used issued"}, ["material", "day", "quantity"]),
}


def load(path, kind, content, connect, keep=True, wrong=None):
    """Add what a CSV file holds, all of it or nothing. Purchases bring suppliers and materials along if they are new. With a list for
    `wrong`, a row that says something impossible stays out and is named there.

    A file may be brought in again, with more in it than last time. What is there already stays as it is.
    """
    names, needed = FILES[kind]
    found, unpriced = sheet(content, names, needed, {"ordered": "order date", "due": "promised date"}), False
    with closing(connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            before = Before(db, kind)
            read = {"suppliers": lambda v: add_supplier(db, **v), "materials": lambda v: add_material(db, **v), "uses": lambda v: before.used(db, v), "purchases": lambda v: understood(db, v)}[kind]
            made = []
            for n, v in found:
                db.execute("SAVEPOINT one")
                try:
                    with row(n):
                        absent = [key for key in needed if key not in v]
                        if absent:
                            raise Refused(f"{absent[0].capitalize()} is missing.")
                        made.append((n, read(v)))
                except Refused as error:
                    if wrong is None:
                        raise
                    db.execute("ROLLBACK TO one")
                    wrong.append({"row": n, "why": str(error).partition(": ")[2].removesuffix(" Nothing was added.")})
                db.execute("RELEASE one")
            if kind == "purchases":
                unpriced = any(v["price"] is None for _, v in made)
                before.settle(db, made)
            for ident in before.touched:
                rest = db.execute("SELECT count(*) FROM purchase_lines l WHERE purchase=? AND quantity > coalesce((SELECT sum(good) FROM receipts WHERE line=l.id), 0)", (ident,)).fetchone()[0]
                db.execute("UPDATE purchases SET status=? WHERE id=?", ("open" if rest else "received", ident))
            new = len(found) - before.same - before.more - len(wrong or ())
            if kind in ("uses", "purchases"):
                recall.gap(db)
            store.note(db, "person", f"import_{kind}", {"rows": len(found), "new": new, "updated": before.more}, f"Added {new} rows of {kind}.")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT" if keep else "ROLLBACK")
    said = f"Added {new:,} {'rows of use' if kind == 'uses' else 'deliveries and orders' if kind == 'purchases' else kind}."
    if before.more:
        said += f" More has arrived on {before.more:,} that were here, which goes into stock."
    if before.same:
        said += f" {before.same:,} were here already."
    return {"done": said + (" Some rows have no price. Enter what the supplier asks before you plan with it." if unpriced else "")}


@contextmanager
def row(n):
    """What is wrong in one row of a file says which row it is."""
    try:
        yield
    except (Refused, TypeError) as error:
        raise Refused(f"Row {n}: {error if isinstance(error, Refused) else 'Something is missing.'} Nothing was added.") from None


class Before:
    """What the records held before a file came in, so that a row that is there already isn't added twice."""

    def __init__(self, db, kind):
        self.same = self.more = 0
        self.touched, self.closed, self.orders, self.held = set(), set(), {}, {}
        if kind == "uses":
            for row in rows(db, "SELECT material, day, quantity, count(*) many FROM uses GROUP BY 1, 2, 3"):
                self.held[row["material"], row["day"], row["quantity"]] = row["many"]
        elif kind == "purchases":
            for row in rows(db, """SELECT l.id, l.purchase, p.supplier, p.day, p.reference, p.status, l.material, l.quantity, l.price, l.due, coalesce(sum(r.good), 0) good, coalesce(sum(r.bad), 0) bad, max(r.day) came
                    FROM purchase_lines l JOIN purchases p ON p.id=l.purchase LEFT JOIN receipts r ON r.line=l.id GROUP BY l.id ORDER BY l.id"""):
                self.orders.setdefault((row["supplier"], row["reference"], row["day"]), row["purchase"])
                self.held.setdefault((row["supplier"], row["reference"], row["day"]), []).append(row)
                if row["status"] == "cancelled" or row["status"] == "received" and row["good"] < row["quantity"]:
                    self.closed.add(row["purchase"])

    def used(self, db, v):
        """A row of use. Each one that was there already answers for one row of the file."""
        one = (exactly(db, "materials", v["material"]), v["day"], whole(v["quantity"], "Quantity", 1))
        if v["day"] > date.today().isoformat():
            raise Refused(f"{v['day']} is still to come, so nothing was used on it.")
        if self.held.get(one):
            self.held[one] -= 1
            self.same += 1
        else:
            db.execute("INSERT INTO uses(material,day,quantity) VALUES(?,?,?)", one)

    def take(self, v, fits=lambda x: True):
        """The line here that a row of the file speaks of, which then speaks for no other row. The one with the most arrived goes first."""
        lines = self.held.get(v["key"], [])
        found = [x for x in lines if x["material"] == v["material"] and (x["quantity"], x["due"]) == (v["quantity"], v["due"]) and v["price"] in (None, x["price"]) and fits(x)]
        if not found:
            return None
        best = max(found, key=lambda x: (x["status"] == "open", x["good"], x["bad"]))
        lines.remove(best)
        return best

    def settle(self, db, made):
        """Match the whole file against what is here before anything is added, so that the order of its rows doesn't matter."""
        arrived = lambda x: (x["good"], x["bad"], x["came"])  # noqa: E731
        rest = []
        for n, v in made:  # First what is the same in everything.
            if self.take(v, lambda x: arrived(x) == arrived(v)):
                self.same += 1
            else:
                rest.append((n, v))
        new = []
        for n, v in sorted((x for x in rest if x[1]["came"]), key=lambda x: (-x[1]["good"], x[0])):  # Then where more has arrived since.
            line = self.take(v, lambda x: x["good"] <= v["good"] and x["bad"] <= v["bad"] and (x["came"] or "") <= v["came"] and x["good"] + x["bad"] < v["good"] + v["bad"])
            if line:
                with row(n):
                    if line["status"] != "open":
                        raise Refused("This order is closed here, so nothing more can arrive on it.")
                    more = v["good"] - line["good"]  # A file gives what arrived until then, all together.
                    db.execute("INSERT INTO receipts(line,day,good,bad,batch) VALUES(?,?,?,?,?)", (line["id"], v["came"], more, v["bad"] - line["bad"], v["batch"]))
                    db.execute("UPDATE materials SET stock=stock+? WHERE id=?", (more, line["material"]))
                self.touched.add(line["purchase"])
                self.more += 1
            else:
                new.append((n, v))
        for n, v in rest:  # Then where the file doesn't know yet that it arrived.
            if not v["came"]:
                if self.take(v):
                    self.same += 1
                else:
                    new.append((n, v))
        for n, v in sorted(new, key=lambda x: x[0]):
            with row(n):
                self.add(db, v)

    def add(self, db, v):
        reference, supplier, material = v["key"][1], v["key"][0], v["material"]
        line = self.take(v)
        if line:
            raise Refused(f"Here, {line['good']} of this arrived by {line['came']}. The file says {v['good']} by {v['came']}. Correct one of them first.")
        ident = self.orders.get(v["key"]) if reference else None  # Without a number of its own, each row is an order for itself.
        if ident in self.closed:
            raise Refused(f"Order {reference} is closed here, so nothing can be added to it.")
        other = next((x for x in self.held.get(v["key"], []) if x["material"] == material), None)
        if other and reference:
            raise Refused(f"Order {reference} is here already with other terms for {v['name']}: {other['quantity']} for {other['due']}. Correct one of them first.")
        if ident is None:
            ident = self.orders[v["key"]] = db.execute("INSERT INTO purchases(supplier,day,status,reference) VALUES(?,?,'open',?)", (supplier, v["ordered"], reference)).lastrowid
        self.touched.add(ident)
        ident = db.execute("INSERT INTO purchase_lines(purchase,material,quantity,price,due) VALUES(?,?,?,?,?)", (ident, material, v["quantity"], v["price"] or 0, v["due"])).lastrowid
        if v["came"]:
            db.execute("INSERT INTO receipts(line,day,good,bad,batch) VALUES(?,?,?,?,?)", (ident, v["came"], v["good"], v["bad"], v["batch"]))
        if v["price"] is None:
            return
        # The newest price and time stand for what the supplier asks now, whatever the order of the rows.
        days = (date.fromisoformat(v["due"]) - date.fromisoformat(v["ordered"])).days
        db.execute("""INSERT INTO offers VALUES(?,?,?,?,1,1,?) ON CONFLICT(supplier, material) DO UPDATE SET price=excluded.price, days=excluded.days, day=excluded.day WHERE excluded.day>=offers.day""",
                   (supplier, material, v["price"], days, v["ordered"]))
        newest = db.execute("SELECT max(p.day) FROM purchase_lines l JOIN purchases p ON p.id=l.purchase WHERE l.material=? AND l.price>0", (material,)).fetchone()[0]
        if v["price"] and v["ordered"] >= newest:
            db.execute("UPDATE materials SET cost=? WHERE id=?", (v["price"], material))


def exactly(db, table, name, make=None):
    """In a file, a name means the record of that name and never one that is only like it."""
    code = " OR code=?" if table == "materials" else ""
    found = rows(db, f"SELECT id FROM {table} WHERE name=?{code}", *[text(name, "Name")] * (2 if code else 1))
    if not found and not make:
        raise Refused(f"There is no {table[:-1]} called {name}.")
    return found[0]["id"] if found else make(db, name)["id"]


def heard_of(db, name):
    """A material that a file of purchases names. Nobody said how much of it there is."""
    made = add_material(db, name)
    db.execute("UPDATE materials SET counted=0 WHERE id=?", (made["id"],))
    return made


def understood(db, v):
    """One row of past purchases: a line of an order, and what came of it."""
    supplier, material = exactly(db, "suppliers", v["supplier"], add_supplier), exactly(db, "materials", v["material"], heard_of)
    many, price = whole(v["quantity"], "Quantity", 1), cents(v["price"], "Price") if "price" in v else None
    if v["due"] < v["ordered"]:
        raise Refused("It was promised for a day before it was ordered.")
    if many * (price or 0) > MONEY:
        raise Refused("The amount is too large. Check the quantity and the price.")
    good = whole(v["good"], "What arrived") if "good" in v else many if "came" in v else 0
    bad = whole(v["bad"], "What was rejected") if "bad" in v else 0
    if "came" not in v and good + bad:
        raise Refused(f"{good + bad} arrived, but the row doesn't say on which day.")
    if v.get("came", v["ordered"]) < v["ordered"]:
        raise Refused("It arrived before it was ordered.")
    if max(v["ordered"], v.get("came", "")) > date.today().isoformat():
        raise Refused(f"{max(v['ordered'], v.get('came', ''))} is still to come, so nothing was ordered or arrived on it.")
    if good * 10 > many * 11:  # Suppliers do send a little more, up to a tenth.
        raise Refused(f"{good:,} arrived, but only {many:,} were ordered. Check the row.")
    return {"key": (supplier, text(v.get("reference", ""), "Reference", 60, False), v["ordered"]), "material": material, "name": v["material"], "quantity": many, "price": price,
            "ordered": v["ordered"], "due": v["due"], "came": v["came"] if good + bad else None, "good": good, "bad": bad, "batch": text(v.get("batch", ""), "Batch", 60, False)}


# The made-up company


def pace(week):
    """How busy the made-up company is, so many weeks ago. Below zero is still to come."""
    return math.exp(.24 * math.sin(week / 5.9 + 1.7) + .14 * math.sin(week / 2.7 + 3.5))


def quotes(today):
    """Two years of made-up requests for a quote. They come five weeks before the use that they lead to, with luck of their own."""
    pick, out = random.Random(23), ["Day,Requests"]
    for back in range(727, -1, -1):
        day = today - timedelta(days=back)
        if day.weekday() < 5:
            out.append(f"{day.isoformat()},{max(0, round(pick.gauss(6, 1.6) * pace(back / 7 - 5)))}")
    return "\n".join(out)


def invent(db, today):
    """Two years of buying for the made-up maker of satellite parts. No name here belongs to a real company."""
    pick = random.Random(11)
    # Name, person, how often it is late, by how many days at most, what its prices did in the last half year.
    firms = (("Ostervik Bearings", "Nils Aune", .08, 6, 1.0), ("Calder Titanium", "Rhea Calder", .6, 26, 1.02), ("Norrholm Metals", "Eva Lind", .06, 5, 1.01), ("Marrow Electronics", "Dev Rao", .16, 10, 1.09),
             ("Lindquist Glass", "Per Lindquist", .12, 8, 1.0), ("Tessera Cells", "Mina Cho", .1, 7, 0.97), ("Pallas Composites", "Iris Kane", .2, 9, 1.03))
    for name, person, *_ in firms:
        add_supplier(db, name, person, f"{person.split()[0].lower()}@{re.sub(r'[^a-z]', '', name.lower())}.example", "")
    # Name, unit, price, what a week takes, and who sells it: supplier, price against the first, days, least, pack.
    goods = (
        ("Precision bearing", "pieces", 148, 14, ((1, 1, 28, 20, 10),)), ("Titanium bar, 40 mm", "m", 212, 11, ((2, 1, 35, 10, 5), (3, 1.05, 30, 10, 5))), ("Aluminum plate, 7075", "plates", 96, 9, ((3, 1, 14, 10, 5),)),
        ("Optical glass blank", "pieces", 380, 3, ((5, 1, 49, 4, 2),)), ("Image sensor", "pieces", 940, 2.6, ((4, 1, 56, 5, 5),)), ("Radiation-tolerant processor", "pieces", 4100, 1.1, ((4, 1, 84, 2, 1),)),
        ("37-pin connector", "pieces", 41, 22, ((4, 1, 21, 50, 25),)), ("Silver-plated wire", "m", 3.4, 260, ((4, 1, 14, 500, 100),)), ("Lithium-ion cell", "pieces", 27, 30, ((6, 1, 28, 100, 20),)),
        ("Triple-junction solar cell", "pieces", 118, 38, ((6, 1, 42, 100, 50),)), ("Carbon fiber prepreg", "m", 74, 8, ((7, 1, 35, 25, 25),)), ("Kapton film", "m", 19, 26, ((7, 1, 21, 50, 50),)),
        ("Magnet wire", "kg", 33, 7, ((1, 1, 14, 10, 5),)), ("Radio amplifier", "pieces", 265, 6, ((4, 1, 42, 10, 5),)), ("Titanium screw, M4", "pieces", 1.9, 190, ((2, 1, 21, 500, 100), (3, 1.12, 18, 500, 100))), ("Separation spring", "pieces", 23, 5, ((1, 1, 21, 20, 10),)),
    )
    for number, (name, unit, price, week, sellers) in enumerate(goods, 1):
        level = int(week * (sellers[0][2] / 7 + 1) * 1.1)
        add_material(db, name, f"M-{number:03}", unit, price, 0, level)
        for supplier, factor, days, least, pack in sellers:
            set_offer(db, supplier, number, round(price * factor, 2), days, least, pack)
    for product, parts in {1: {4: 2, 5: 1, 3: 1, 7: 1}, 2: {1: 2, 2: 1, 13: 1, 7: 1}, 3: {14: 2, 7: 2, 3: 1}, 4: {5: 1, 7: 1}, 5: {9: 8, 3: 1, 7: 1}, 6: {10: 24, 11: 2, 12: 2}, 7: {13: 2, 2: 1}, 8: {8: 12, 7: 2}, 9: {12: 5}, 10: {6: 1, 7: 4, 3: 1}, 11: {2: 3, 16: 8, 15: 48}, 12: {2: 2, 14: 4, 3: 6, 15: 60, 7: 6}}.items():
        for material, many in parts.items():
            set_recipe(db, product, material, many)
    ago = lambda n: (today - timedelta(days=n)).isoformat()
    for number, (name, unit, price, week, sellers) in enumerate(goods, 1):
        supplier, _, days, least, pack = sellers[0]
        level, amount = int(week * (days / 7 + 1) * 1.1), max(least, -(-int(week * 9) // pack) * pack)
        stock, due = level + amount, []
        for back in range(727, -1, -1):
            for one in [x for x in due if x[0] == back]:
                stock += one[1]
                due.remove(one)
            if back % 7 == 3:
                need = max(0, round(pick.gauss(week, week * .32) * pace(back / 7) + .5)) if week >= 5 else sum(pick.random() < week / 8 for _ in range(8))
                need = min(need, stock)
                stock -= need
                if need:
                    db.execute("INSERT INTO uses(material,day,quantity) VALUES(?,?,?)", (number, ago(back), need))
            if stock + sum(x[1] for x in due) <= level:
                who, late, most, drift = supplier, *firms[supplier - 1][2:]
                lead = days + (pick.randint(max(3, most // 3), most) if pick.random() < late else -pick.randint(0, 2))
                paid = round(price * 100 * (drift if back < 183 else 1))
                order = db.execute("INSERT INTO purchases(supplier,day,status) VALUES(?,?,?)", (who, ago(back), "received" if back >= lead else "open")).lastrowid
                line = db.execute("INSERT INTO purchase_lines(purchase,material,quantity,price,due) VALUES(?,?,?,?,?)", (order, number, amount, paid, ago(back - days))).lastrowid
                if back >= lead:
                    bad = pick.randint(1, max(1, amount // 12)) if pick.random() < .07 else 0
                    db.execute("INSERT INTO receipts(line,day,good,bad) VALUES(?,?,?,?)", (line, ago(back - lead), amount, bad))
                due.append((back - lead, amount))
        db.execute("UPDATE materials SET stock=?, cost=? WHERE id=?", (stock, round(price * 100 * firms[supplier - 1][4]), number))
        db.execute("UPDATE offers SET price=? WHERE supplier=? AND material=?", (round(price * 100 * firms[supplier - 1][4]), supplier, number))
    # The story of today: titanium that should be here since five days, and two work orders that wait for it.
    db.execute("UPDATE purchases SET status='received' WHERE id IN (SELECT purchase FROM purchase_lines WHERE material=2) AND status='open'")
    db.execute("DELETE FROM purchase_lines WHERE material=2 AND NOT EXISTS(SELECT 1 FROM receipts WHERE line=purchase_lines.id)")
    db.execute("DELETE FROM purchases WHERE NOT EXISTS(SELECT 1 FROM purchase_lines WHERE purchase=purchases.id)")
    db.execute("UPDATE materials SET stock=9 WHERE id=2")
    order = db.execute("INSERT INTO purchases(supplier,day,status) VALUES(2,?,'open')", (ago(40),)).lastrowid
    db.execute("INSERT INTO purchase_lines(purchase,material,quantity,price,due) VALUES(?,2,100,21624,?)", (order, ago(5)))
    db.execute("INSERT INTO planning VALUES(1,95,20,6000,50)")
