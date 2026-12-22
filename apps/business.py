"""A small company's customers, stock, orders and invoices in one SQLite file.

`OPERATIONS` is the only way in. The desktop calls them for the person who clicks, and `apps.server` offers
the same ones to the assistant, where the Rattle gate decides about each call. Money is in whole cents.
"""

from contextlib import closing
import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import io
import random
import re
import sqlite3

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
"""
MOST = 10**9  # The largest price in whole units and the largest quantity.


class Refused(ValueError):
    """Something the person or the assistant can put right. The text says how."""


def connect(path):
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA)
    return db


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


def cents(value, what):
    try:
        amount = Decimal(str(value).strip().replace(",", ""))
    except InvalidOperation:
        raise Refused(f"{what} has to be an amount, such as 12.50.") from None
    if isinstance(value, bool) or not amount.is_finite() or not 0 <= amount <= MOST or amount != round(amount, 2):
        raise Refused(f"{what} has to be an amount from 0 up, with at most two decimals.")
    return int(amount * 100)


def find(db, table, wanted, what):
    """A record from its number, its exact name, or a part of the name that only one has."""
    also = " OR sku=:w" if table == "products" else ""
    found = rows(db, f"SELECT * FROM {table} WHERE name=:w{also} LIMIT 1".replace(":w", "?"), *[wanted] * (2 if also else 1))
    if not found and (type(wanted) is int or str(wanted).isdigit()):
        found = rows(db, f"SELECT * FROM {table} WHERE id=?", int(str(wanted)[:15]))
    if not found:
        part = text(wanted, what)
        found = rows(db, f"SELECT * FROM {table} WHERE instr(lower(name), lower(?)) ORDER BY name LIMIT 6", part)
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
    return rows(
        db,
        """SELECT *, stock<=reorder low FROM products
        WHERE instr(lower(name||' '||sku), lower(?)) AND (stock<=reorder OR NOT ?) ORDER BY name""",
        text(search, "Search", needed=False),
        bool(low_only),
    )


def orders(db, search="", status=""):
    found = rows(
        db,
        """SELECT o.id, c.name customer, o.day, o.status, i.id invoice,
        (SELECT sum(quantity*price) FROM lines WHERE sale=o.id) total
        FROM orders o JOIN customers c ON c.id=o.customer LEFT JOIN invoices i ON i.sale=o.id
        WHERE instr(lower(c.name||' '||o.id), lower(?)) AND ? IN ('', o.status) ORDER BY o.id DESC""",
        text(search, "Search", needed=False),
        text(status, "Status", needed=False).lower(),
    )
    lines = {}
    for line in rows(
        db, "SELECT l.sale, p.name product, l.quantity, l.price FROM lines l JOIN products p ON p.id=l.product ORDER BY l.id"
    ):
        lines.setdefault(line.pop("sale"), []).append(line)
    return [dict(order, lines=lines[order["id"]]) for order in found]


def invoices(db, search="", status=""):
    found = rows(
        db,
        """SELECT i.id, i.sale 'order', c.name customer, c.contact, c.email, i.day, i.due, i.tax, i.total, i.paid,
        CASE WHEN i.paid IS NOT NULL THEN 'paid' WHEN i.due < ? THEN 'overdue' ELSE 'due' END status
        FROM invoices i JOIN orders o ON o.id=i.sale JOIN customers c ON c.id=o.customer
        WHERE instr(lower(c.name||' '||i.id), lower(?)) ORDER BY i.id DESC""",
        date.today().isoformat(),
        text(search, "Search", needed=False),
    )
    wanted = {"": ("paid", "due", "overdue"), "unpaid": ("due", "overdue")}.get(status, (status,))
    return [invoice for invoice in found if invoice["status"] in wanted]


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
    return {
        "unpaid": sum(invoice["total"] for invoice in unpaid),
        "overdue": sum(invoice["total"] for invoice in late),
        "overdue_invoices": late,
        "to_ship": orders(db, status="open"),
        "low_stock": products(db, low_only=True),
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


def create_order(db, customer, lines):
    who = find(db, "customers", customer, "Customer")
    if not isinstance(lines, list) or not 0 < len(lines) <= 200 or not all(isinstance(line, dict) for line in lines):
        raise Refused("An order needs at least one product with a quantity.")
    ident = db.execute(
        "INSERT INTO orders(customer,day,status) VALUES(?,?,'open')", (who["id"], date.today().isoformat())
    ).lastrowid
    total = 0
    for line in lines:
        product = find(db, "products", line.get("product"), "Product")
        quantity = whole(line.get("quantity"), "Quantity", 1)
        db.execute(
            "INSERT INTO lines(sale,product,quantity,price) VALUES(?,?,?,?)", (ident, product["id"], quantity, product["price"])
        )
        total += quantity * product["price"]
    return {"done": f"Created order {ident} for {who['name']}.", "id": ident, "total": total}


def ship_order(db, order):
    sale = numbered(db, "orders", order, "Order")
    if sale["status"] != "open":
        raise Refused(f"Order {sale['id']} is already {sale['status']}.")
    needed = rows(
        db,
        """SELECT p.id, p.name, p.stock, sum(l.quantity) quantity FROM lines l JOIN products p ON p.id=l.product
        WHERE l.sale=? GROUP BY p.id""",
        sale["id"],
    )
    short = [f"{row['name']} (needs {row['quantity']}, has {row['stock']})" for row in needed if row["stock"] < row["quantity"]]
    if short:
        raise Refused(f"There isn't enough stock: {', '.join(short)}.")
    for row in needed:
        db.execute("UPDATE products SET stock=stock-? WHERE id=?", (row["quantity"], row["id"]))
    db.execute("UPDATE orders SET status='shipped' WHERE id=?", (sale["id"],))
    return {"done": f"Order {sale['id']} is shipped, and its products are out of stock counts."}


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


def field(kind, about, **more):
    return dict(type=kind, description=about, **more)


SEARCH = field("string", "Part of a name. Leave out for all of them.")
LINE = {
    "type": "object",
    "properties": {"product": field("string", "Name or code"), "quantity": field("integer", "How many")},
    "required": ["product", "quantity"],
}
# Name: what runs, whether it changes anything, its title, what it does, its fields, and those that it needs.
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
    "add_customer": (
        add_customer, True, "Add a customer", "Add a customer.",
        {key: field("string", about) for key, about in
         {"name": "Company name", "contact": "Person", "email": "Email address", "phone": "Phone number"}.items()}, ["name"],
    ),
    "add_product": (
        add_product, True, "Add a product", "Add a product to stock.",
        {"name": field("string", "Product name"), "price": field("number", "Price each, such as 12.5"),
         "sku": field("string", "Its code"), "stock": field("integer", "How many there are"),
         "reorder_at": field("integer", "Warn at this level")}, ["name", "price"],
    ),
    "set_stock": (
        set_stock, True, "Change a stock count", "Set how many of a product there are now.",
        {"product": field("string", "Name or code"), "stock": field("integer", "The new count")}, ["product", "stock"],
    ),
    "create_order": (
        create_order, True, "Create an order", "Create an order for a customer at today's prices.",
        {"customer": field("string", "Customer name"), "lines": field("array", "What they ordered", items=LINE)}, ["customer", "lines"],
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
    "mark_paid": (
        mark_paid, True, "Mark an invoice as paid", "Record that an invoice was paid. No money moves.",
        {"invoice": field("integer", "Invoice number")}, ["invoice"],
    ),
}


def run(path, name, arguments):
    """Do one operation, entirely or not at all."""
    if name not in OPERATIONS:
        raise Refused("There is no such operation.")
    work, _, _, _, fields, needed = OPERATIONS[name]
    if not isinstance(arguments, dict) or not set(needed) <= set(arguments) <= set(fields):
        raise Refused(f"This needs {', '.join(needed) or 'nothing'} and accepts {', '.join(fields) or 'nothing'}.")
    with closing(connect(path)) as db:
        if not company(db):
            raise Refused("Set up the company first.")
        db.execute("BEGIN IMMEDIATE")
        try:
            result = work(db, **arguments)
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        return result


def explain(path, name, arguments):
    """What a change is about, from the records themselves, for the person who has to approve it."""
    with closing(connect(path)) as db:
        try:
            if name == "set_stock":
                row = find(db, "products", arguments["product"], "Product")
                return f"{row['name']} has {row['stock']} in stock now."
            if name in ("ship_order", "cancel_order", "create_invoice", "mark_paid"):
                bill = numbered(db, "invoices", arguments["invoice"], "Invoice") if name == "mark_paid" else None
                sale = numbered(db, "orders", bill["sale"] if bill else arguments["order"], "Order")
                who = numbered(db, "customers", sale["customer"], "Customer")["name"]
                lines = rows(db, "SELECT p.name, l.quantity, l.price FROM lines l JOIN products p ON p.id=l.product WHERE l.sale=?", sale["id"])
                total = bill["total"] if bill else sum(line["quantity"] * line["price"] for line in lines)
                goods = ", ".join(f"{line['quantity']} × {line['name']}" for line in lines)
                return f"{who}: {goods}. {'Total' if bill else 'Before tax'} {total / 100:,.2f} {company(db)['currency']}."
            if name == "create_order":
                return f"For {find(db, 'customers', arguments['customer'], 'Customer')['name']}, at today's prices."
        except (Refused, KeyError, TypeError) as error:
            return str(error) if isinstance(error, Refused) else ""
    return ""


def load(path, kind, content):
    """Add customers or products from a CSV file, all of them or none."""
    names = {
        "customers": {"name": "name company customer", "contact": "contact person", "email": "email", "phone": "phone telephone"},
        "products": {
            "name": "name product item", "price": "price", "sku": "sku code", "stock": "stock quantity qty", "reorder_at": "reorder reorder_at",
        },
    }
    if kind not in names or not isinstance(content, str):
        raise Refused("Choose customers or products.")
    table = csv.reader(io.StringIO(content.lstrip("\ufeff")))
    head = [re.sub(r"[^a-z]+", "_", cell.lower()).strip("_") for cell in next(table, [])]
    places = {}
    for key, words in names[kind].items():
        fits = [i for i, cell in enumerate(head) if cell in words.split() or cell.split("_")[0] in words.split()]
        if fits:
            places[key] = fits[0]
    missing = [key for key in OPERATIONS["add_customer" if kind == "customers" else "add_product"][5] if key not in places]
    if missing:
        raise Refused(f"The first row needs a column called {' and one called '.join(missing)}.")
    add, count = (add_customer if kind == "customers" else add_product), 0
    with closing(connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            for number, cells in enumerate(table, 2):
                if not any(cell.strip() for cell in cells):
                    continue
                values = {key: cells[i].strip() for key, i in places.items() if i < len(cells) and cells[i].strip()}
                try:
                    add(db, **values)
                except (Refused, TypeError) as error:
                    why = str(error) if isinstance(error, Refused) else "Something is missing."
                    raise Refused(f"Row {number}: {why} Nothing was added.") from None
                count += 1
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
    return {"done": f"Added {count} {kind}."}


def start(path, name, currency="USD", tax=0, sample=False):
    """Set up the company once, empty or with a made-up one's records to try things on."""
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
            db.execute("INSERT INTO company VALUES(1,?,?,?,?)", (name, currency, tax, bool(sample)))
            if sample:
                invent(db)
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        return company(db)


def invent(db):
    """Six months of records for a made-up supplier of satellite parts. The addresses can't receive mail."""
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
