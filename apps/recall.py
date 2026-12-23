"""Follow a delivery through the records: into the parts that were made of it, and with them to the customers.

Here the records are only collected and put into words. The sums are in `engine/src/recall.rs`: for each order the least and the
most that it can have, whatever order people took things off the shelf in.
"""

from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
import subprocess

from .records import Refused, find, rows, text, whole

ENGINE = Path(__file__).resolve().parents[1] / ".build/engine/release/rattleos-engine"
# Every change of a count is written down by the database itself, whoever makes it. What deliveries, use, output and shipping
# don't explain was a count by hand. The books are whole from the day after a "start".
SCHEMA = """
ALTER TABLE receipts ADD COLUMN batch TEXT NOT NULL DEFAULT '';
CREATE TABLE made(id INTEGER PRIMARY KEY, job INTEGER REFERENCES jobs, product INTEGER NOT NULL REFERENCES products, day TEXT NOT NULL,
    good INTEGER NOT NULL CHECK(good>=0), scrap INTEGER NOT NULL CHECK(scrap>=0));
ALTER TABLE uses ADD COLUMN made INTEGER REFERENCES made;
ALTER TABLE orders ADD COLUMN shipped TEXT;
CREATE TABLE moves(id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('start','product','material')), record INTEGER NOT NULL,
    day TEXT NOT NULL, change INTEGER NOT NULL);
CREATE INDEX moves_of ON moves(kind, record, day);
CREATE INDEX uses_by_made ON uses(made);
CREATE TRIGGER product_moved AFTER UPDATE OF stock ON products WHEN NEW.stock<>OLD.stock BEGIN
    INSERT INTO moves(kind,record,day,change) VALUES('product', NEW.id, date('now','localtime'), NEW.stock-OLD.stock); END;
CREATE TRIGGER material_moved AFTER UPDATE OF stock ON materials WHEN NEW.stock<>OLD.stock BEGIN
    INSERT INTO moves(kind,record,day,change) VALUES('material', NEW.id, date('now','localtime'), NEW.stock-OLD.stock); END;
INSERT INTO moves(kind,record,day,change) VALUES('start', 0, date('now','localtime'), 0);
"""


def gap(db):
    """The books may miss something up to today, for example because older deliveries came in from a file."""
    db.execute("INSERT INTO main.moves(kind,record,day,change) VALUES('start', 0, ?, 0)", (date.today().isoformat(),))


def counted(db, kind, record, since, known):
    """What was counted by hand on each day since: the changes that nothing else explains. `known` is what the records say moved."""
    moved = Counter(dict(db.execute("SELECT day, sum(change) FROM main.moves WHERE kind=? AND record=? AND day>? GROUP BY day", (kind, record, since)).fetchall()))
    moved.subtract({day: n for day, n in known.items() if day > since})
    return [{"day": day, "more": n} for day, n in sorted(moved.items()) if n]


def deliveries(db, material):
    """What came of a material, the newest first."""
    row = find(db, "materials", material, "Material")
    return rows(db, """SELECT r.id, r.day, r.good, r.bad, r.batch, l.purchase, s.name supplier FROM receipts r JOIN purchase_lines l ON l.id=r.line
        JOIN purchases p ON p.id=l.purchase JOIN suppliers s ON s.id=p.supplier WHERE l.material=? ORDER BY r.day DESC, r.id DESC""", row["id"])


def suspects(db, material=None, purchase=None, batch="", delivery=None):
    """The deliveries that are meant: one by its number, a supplier's batch, or all that came on a purchase order."""
    batch = text(batch, "The batch", needed=False)
    if delivery is None and purchase is None and not batch:
        raise Refused("Say which delivery: its batch or its purchase order.")
    found = rows(db, "SELECT r.id, r.day, r.good, r.batch, l.purchase, l.material FROM receipts r JOIN purchase_lines l ON l.id=r.line ORDER BY r.day, r.id")
    if delivery is not None:
        found = [r for r in found if r["id"] == whole(delivery, "The delivery", 1)]
    if batch:
        same = [r for r in found if r["batch"].casefold() == batch.casefold()]
        if not same:  # Said or typed without its dashes, as long as that means one batch.
            bare = lambda s: "".join(c for c in s.casefold() if c.isalnum())  # noqa: E731
            close = [r for r in found if bare(r["batch"]) and bare(r["batch"]) == bare(batch)]
            same = close if len({r["batch"] for r in close}) == 1 else []
        found = same
    if purchase is not None:
        found = [r for r in found if r["purchase"] == whole(purchase, "Purchase order", 1)]
    if material is not None:
        ident = find(db, "materials", material, "Material")["id"]
        found = [r for r in found if r["material"] == ident]
    if not found:
        raise Refused("No delivery like that arrived here.")
    if len({r["material"] for r in found}) > 1:
        names = [db.execute("SELECT name FROM materials WHERE id=?", (m,)).fetchone()[0] for m in sorted({r["material"] for r in found})]
        raise Refused(f"That brought {', '.join(names)}. Say which one.")
    return found


def asked(db, bad):
    """Everything the engine needs to follow these deliveries. It reads the records themselves, since a gap would make the sums wrong."""
    material = bad[0]["material"]
    since = db.execute("SELECT max(day) FROM main.moves WHERE kind='start'").fetchone()[0]
    came = rows(db, "SELECT r.id, r.day, r.good FROM main.receipts r JOIN main.purchase_lines l ON l.id=r.line WHERE l.material=?", material)
    used = rows(db, "SELECT day, quantity amount, made part FROM main.uses WHERE material=?", material)
    takes = dict(db.execute("SELECT product, quantity FROM main.recipes WHERE material=?", (material,)).fetchall())
    # A recipe may have changed since. What was made of it then still counts.
    takes = {**dict.fromkeys((p for p, in db.execute("SELECT DISTINCT m.product FROM main.uses u JOIN main.made m ON m.id=u.made WHERE u.material=?", (material,))), 1), **takes}
    known, wrong = Counter(), {r["id"] for r in bad}
    for r in came:
        known[r["day"]] += r["good"]
    for r in used:
        known[r["day"]] -= r["amount"]
    products, parts = [], []
    for product, each in sorted(takes.items()):
        finished = rows(db, "SELECT id, day, good, scrap FROM main.made WHERE product=?", product)
        sent = rows(db, "SELECT o.id 'order', coalesce(o.shipped, o.day) day, o.shipped IS NOT NULL sure, sum(l.quantity) amount FROM main.orders o JOIN main.lines l ON l.sale=o.id WHERE o.status='shipped' AND l.product=? GROUP BY o.id", product)
        parts += [{**m, "product": product, "each": each} for m in finished]
        moved = Counter()
        for m in finished:
            moved[m["day"]] += m["good"]
        for s in sent:
            s["sure"] = bool(s["sure"])
            if s["sure"]:
                moved[s["day"]] -= s["amount"]
        now = db.execute("SELECT stock FROM main.products WHERE id=?", (product,)).fetchone()[0]
        products.append({"id": product, "now": now, "counted": counted(db, "product", product, since, moved), "sent": sent})
    now = db.execute("SELECT stock FROM main.materials WHERE id=?", (material,)).fetchone()[0]
    return {"since": since, "material": {"now": now, "came": [{"day": r["day"], "good": r["good"], "bad": r["id"] in wrong} for r in came],
            "counted": counted(db, "material", material, since, known), "used": used}, "parts": parts, "products": products}


def trace(db, batch="", purchase=None, material=None, delivery=None):
    """Who has something from this delivery."""
    bad = suspects(db, material, purchase, batch, delivery)
    given = asked(db, bad)
    done = subprocess.run([str(ENGINE), "recall"], input=json.dumps(given), capture_output=True, text=True, timeout=60)
    said = json.loads(done.stdout or '{"error": "The engine gave no answer."}')
    if "error" in said:
        raise Refused(said["error"])
    return told(db, bad, given, said)


def told(db, bad, given, said):
    """The answer for a person or an AI. Orders that this reader may not see are only counted."""
    material = dict(db.execute("SELECT id, name, unit FROM materials WHERE id=?", (bad[0]["material"],)).fetchone())
    first, ranges = min(r["day"] for r in bad), {o["id"]: o for o in said["orders"]}
    orders, hidden = [], 0
    for ident, r in sorted(ranges.items(), reverse=True):
        if r["high"] == 0:
            continue
        row = db.execute("SELECT o.id, o.day, o.shipped, c.name customer FROM orders o JOIN customers c ON c.id=o.customer WHERE o.id=?", (ident,)).fetchone()
        if not row:
            hidden += 1
            continue
        has = [p for p, in db.execute(f"SELECT DISTINCT p.name FROM lines l JOIN products p ON p.id=l.product WHERE l.sale=? AND p.id IN ({','.join('?' * len(given['products']))}) ORDER BY 1", (ident, *(p["id"] for p in given["products"])))]
        orders.append({**dict(row), "products": has, "sure": r["low"] > 0, "least": r["low"], "most": r["high"]})
    orders.sort(key=lambda o: (not o["sure"], -o["id"]))
    names = {p["id"]: db.execute("SELECT name FROM products WHERE id=?", (p["id"],)).fetchone()[0] for p in given["products"]}
    return {
        "material": material["name"], "unit": material["unit"], "material_id": material["id"], "since": given["since"], "first": first,
        "deliveries": [{k: r[k] for k in ("id", "day", "good", "batch", "purchase")} for r in bad],
        "supplier": (db.execute("SELECT s.name FROM purchases p JOIN suppliers s ON s.id=p.supplier WHERE p.id=?", (bad[0]["purchase"],)).fetchone() or ["A supplier that stays on this computer"])[0],
        "left": {"least": said["material"]["low"], "most": said["material"]["high"], "now": given["material"]["now"]},
        "products": [{"name": names[p["id"]], "least": p["low"], "most": p["high"], "now": next(g["now"] for g in given["products"] if g["id"] == p["id"])} for p in said["products"] if p["high"]],
        "orders": orders, "hidden": hidden, "clear": sum(r["high"] == 0 for r in ranges.values()),
    }


def invent(db, today):
    """For the made-up company: when its orders left, and half a year of finished parts, each with the material that went into it."""
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    for ident, day in db.execute("SELECT id, day FROM orders WHERE status='shipped' AND shipped IS NULL").fetchall():
        db.execute("UPDATE orders SET shipped=? WHERE id=?", (min((date.fromisoformat(day) + timedelta(days=1 + ident % 4)).isoformat(), ago(1)), ident))
    for ident, day, firm in db.execute("SELECT r.id, r.day, s.name FROM receipts r JOIN purchase_lines l ON l.id=r.line JOIN purchases p ON p.id=l.purchase JOIN suppliers s ON s.id=p.supplier").fetchall():
        db.execute("UPDATE receipts SET batch=? WHERE id=?", ("".join(w[0] for w in firm.split()) + f"-{day[2:4]}{day[5:7]}-{ident % 100:02}", ident))
    weeks = [n for n in range(3, 182, 7)][::-1]
    lots, takes = {}, {}
    for product, in db.execute("SELECT id FROM products").fetchall():
        sold = db.execute("SELECT coalesce(sum(l.quantity), 0) FROM lines l JOIN orders o ON o.id=l.sale WHERE o.status='shipped' AND l.product=?", (product,)).fetchone()[0]
        for n, back in enumerate(weeks):  # As many as were sold, spread over the weeks.
            good = sold * (n + 1) // len(weeks) - sold * n // len(weeks)
            if good:
                lots[product, back] = db.execute("INSERT INTO made(product,day,good,scrap) VALUES(?,?,?,0)", (product, ago(back), good)).lastrowid
    for material, product, each in db.execute("SELECT material, product, quantity FROM recipes ORDER BY material, product").fetchall():
        takes.setdefault(material, []).append((product, each))
    for material, into in takes.items():
        for back in weeks:
            row = db.execute("SELECT id, quantity FROM uses WHERE material=? AND day=?", (material, ago(back))).fetchone()
            some = [(lots[p, back], each) for p, each in into if (p, back) in lots]
            if not row or not some:
                continue
            rest, whole_ = row["quantity"], sum(each for _, each in some)
            for n, (lot, each) in enumerate(some):
                part = rest if n == len(some) - 1 else min(rest, row["quantity"] * each // whole_)
                rest -= part
                if n == 0:
                    db.execute("UPDATE uses SET quantity=?, made=? WHERE id=?", (max(1, part), lot, row["id"]))
                    rest -= max(1, part) - part
                elif part > 0:
                    db.execute("INSERT INTO uses(material,day,quantity,made) VALUES(?,?,?,?)", (material, ago(back), part, lot))
