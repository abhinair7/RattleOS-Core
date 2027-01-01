"""Brings what another program knows into the records: orders with their customers, products, machines and steps, all from one file.

engine/src/intake.rs reads the file and says what each column means. Here it becomes records. The same work is done twice: once to show
what would come of it, and taken back, and once for good after a person said yes. A row that can't go in stays out whole and says why,
while the others go in. A file may come again every morning: what is there already stays, and what changed is changed.
"""

from collections import Counter
from contextlib import closing
import csv
from datetime import date
import io
import re

from . import before, making, store, supply
from .records import Refused, cents, moment, rows, text, whole

MOST = 20_000
PAID = ("paid", "paid in full", "yes", "y", "true", "closed", "settled")
UNPAID = ("", "unpaid", "not paid", "no", "n", "false", "open", "due", "overdue", "sent", "outstanding", "pending")
CALLED = {"orders": ("order", "orders"), "customers": ("customer", "customers"), "products": ("product", "products"), "machines": ("machine", "machines"), "steps": ("work step", "work steps"), "jobs": ("work order", "work orders"), "suppliers": ("supplier", "suppliers"), "invoices": ("invoice", "invoices")}


def amount(v, key):
    """An amount of the file in cents, or None where it says nothing."""
    return cents(round(float(v[key]), 2), key.capitalize()) if v.get(key) else None


def pieces(v, key):
    """Whole pieces. Programs write 14 as 14.00, and some let a count go below nothing."""
    if v.get(key) is None:
        return None
    number = float(v[key])
    if number != int(number):
        raise Refused(f"{v[key]} isn't a whole number of pieces.")
    return whole(max(0, int(number)), key.capitalize())


class Work:
    """One file going in. `became` says of each record what happened to it first, so that an order that is new isn't also a changed one."""

    def __init__(self, db, today):
        self.db, self.today = db, today
        self.became, self.nths, self.soonest, self.unpriced, self.trail = {}, {}, {}, {}, []
        self.closed = set()  # Orders that left or were called off by the file that is read now.

    def one(self, sql, *values):
        found = rows(self.db, sql, *values)
        return found[0] if found else None

    def put(self, place, key, value):
        """Remember something in a way that `back` can forget again, if the row turns out to be wrong further on."""
        self.trail.append((place, key, place.get(key)))
        place[key] = value

    def back(self):
        for place, key, was in reversed(self.trail):
            if was is None:
                del place[key]
            else:
                place[key] = was
        self.trail = []

    def count(self, what):
        return Counter(table for (table, _), became in self.became.items() if became == what)

    def add(self, table, **values):
        ident = self.db.execute(f"INSERT INTO {table}({','.join(values)}) VALUES({','.join('?' * len(values))})", tuple(values.values())).lastrowid
        self.put(self.became, (table, ident), "new")
        return self.one(f"SELECT * FROM {table} WHERE id=?", ident)

    def change(self, table, row, **values):
        """Only what is said and differs. Returns the row as it is then."""
        differs = {k: v for k, v in values.items() if v is not None and row[k] != v}
        if differs:
            self.db.execute(f"UPDATE {table} SET {', '.join(f'{k}=?' for k in differs)} WHERE id=?", (*differs.values(), row["id"]))
        self.met(table, row["id"], "changed" if differs else "same")
        return {**row, **differs}

    def met(self, table, ident, became):
        was = self.became.get((table, ident))
        if was is None or was == "same" and became == "changed":
            self.put(self.became, (table, ident), became)

    def nth(self, *key):
        """How many equal rows came before this one, so that two equal rows are two records and the same file twice is not."""
        self.put(self.nths, key, self.nths.get(key, -1) + 1)
        return self.nths[key]

    # The records that a row names

    def person(self, table, v, key):
        name = text(v.get(key), table[:-1].capitalize(), 120)
        given = {k: text(v[k], k.capitalize(), 40 if k == "phone" else 120, False) for k in ("contact", "email", "phone") if v.get(k)}
        found = self.one(f"SELECT * FROM {table} WHERE name=?", name)
        return self.change(table, found, **given) if found else self.add(table, name=name, **{"contact": "", "email": "", "phone": "", **given})

    def product(self, v, details=False):
        """By its code, then by its name. One that isn't there is made, with a price of 0 if the file has none."""
        code, name = v.get("code") and text(v["code"], "Code", 40), v.get("product") and text(v["product"], "Product", 120)
        if not code and not name:
            raise Refused("It names no product.")
        found = (code and self.one("SELECT * FROM products WHERE sku=?", code)) or (name and self.one("SELECT * FROM products WHERE name=?", name))
        price = amount(v, "price")
        if found and not details:
            return found
        if found:
            if price and not found["price"]:  # Orders that came before the price were worth nothing until now.
                self.db.execute("UPDATE lines SET price=? WHERE product=? AND price=0 AND sale IN (SELECT id FROM orders WHERE status='open')", (price, found["id"]))
            return self.change("products", found, name=name or None, sku=code or None, price=price, stock=pieces(v, "stock"), reorder=pieces(v, "reorder"), counted=1 if v.get("stock") is not None else None)
        name = name or code
        if self.one("SELECT 1 FROM products WHERE name=?", name):
            name = f"{name} ({code})"
        number = self.one("SELECT coalesce(max(id),0)+1 n FROM products")["n"]
        made = self.add("products", sku=code or f"P-{number:04}", name=name, price=price or 0, stock=pieces(v, "stock") or 0 if details else 0, reorder=pieces(v, "reorder") or 0 if details else 0, counted=int(details and v.get("stock") is not None))
        if price is None:
            self.put(self.unpriced, made["id"], True)
        return made

    def machine(self, v):
        name = text(v.get("machine"), "Machine", 60)
        found, kind, rate = self.one("SELECT * FROM machines WHERE name=?", name), v.get("kind") and text(v["kind"], "Kind", 60), amount(v, "rate")
        return self.change("machines", found, kind=kind or None, rate=rate) if found else self.add("machines", name=name, kind=kind or "", since=moment(), rate=rate)

    def step(self, v, product):
        """How long one piece takes on a machine. Its place in the file is its place here, whatever numbers the other program uses."""
        on, place, each, setup = self.machine(v), v.get("place"), v.get("each"), v.get("setup")
        name = text(v.get("step") or (f"Step {place}" if place and str(place).isdigit() else place) or on["name"], "The step", 60)
        if not each:
            raise Refused(f"It doesn't say how long “{name}” takes for one piece.")
        there = self.one("SELECT * FROM steps WHERE product=? AND name=? AND gone=''", product["id"], name)
        if there and there["machine"] == on["id"] and there["each"] == max(1, round(each)) and (setup is None or there["setup"] == round(setup)):
            return self.met("steps", there["id"], "same")
        ident = making.set_step(self.db, product["name"], name, on["name"], each / 60, setup if setup is not None else there["setup"] if there else 0, alike=bool(on["kind"]))["id"]
        self.met("steps", ident, "changed" if there else "new")

    def own_number(self, table, number):
        """Order 2104 and INV-1041 are found here by 2104 and 1041, if those numbers are free."""
        digits = re.search(r"\d{1,12}$", number or "")
        return {"id": int(digits[0])} if digits and int(digits[0]) and not self.one(f"SELECT 1 FROM {table} WHERE id=?", int(digits[0])) else {}

    # What a file holds

    def orders(self, v):
        who, product, quantity = self.person("customers", {"customer": v.get("customer")}, "customer"), self.product(v), pieces(v, "quantity")
        if not quantity:
            raise Refused("It has no quantity.")
        number, due, price = text(v.get("order") or "", "The order number", 60, False), v.get("due"), amount(v, "price")
        gone = v["left"] if v.get("left") and v["left"] <= self.today else None  # A day that is still to come is a plan.
        state = "cancelled" if v.get("state") == "cancelled" else "shipped" if v.get("state") == "shipped" or gone else "open"
        made = "machine" in v and "each" in v  # Then each row is one step of the same line, and not another line.
        if number:
            sale = self.one("SELECT * FROM orders WHERE customer=? AND reference=? COLLATE NOCASE", who["id"], number)
        else:  # Without a number, an order is known by who wants what and when.
            nth = 0 if made else self.nth("order", who["id"], product["id"], quantity, due)
            sale = self.one("SELECT o.* FROM orders o JOIN lines l ON l.sale=o.id WHERE o.customer=? AND o.reference='' AND l.product=? AND l.quantity=? AND o.due IS ? ORDER BY o.id LIMIT 1 OFFSET ?", who["id"], product["id"], quantity, due, nth)
        if sale and sale["status"] != "open" and sale["id"] not in self.closed:  # It left or was called off here. The other program may not know yet.
            return self.met("orders", sale["id"], "same")
        first = min(filter(None, (due, sale and self.soonest.get(sale["id"]))), default=None)  # An order is wanted when its first line is.
        sale = self.change("orders", sale, due=first) if sale else self.add("orders", customer=who["id"], day=v.get("day") or self.today, status=state, due=due, reference=number, shipped=gone if state == "shipped" else None, **self.own_number("orders", number))
        if state != sale["status"]:  # The stock here stays as it was last told: the program that sent the order counts its own.
            sale = self.change("orders", sale, status=state, shipped=gone if state == "shipped" else None)
        if state != "open":
            self.closed.add(sale["id"])  # By this file, so its other lines still belong to it.
        self.put(self.soonest, sale["id"], first)
        line = self.one("SELECT * FROM lines WHERE sale=? AND product=? ORDER BY id LIMIT 1 OFFSET ?", sale["id"], product["id"], 0 if made else self.nth("line", sale["id"], product["id"]))
        if line:
            if self.change("lines", line, quantity=quantity, price=price) != line:
                self.met("orders", sale["id"], "changed")
        else:
            self.add("lines", sale=sale["id"], product=product["id"], quantity=quantity, price=product["price"] if price is None else price)
            self.met("orders", sale["id"], "changed")
        if made:
            self.step(v, product)
        if v.get("machine") and due and state == "open":
            job = self.one("SELECT * FROM jobs WHERE sale=? AND product=?", sale["id"], product["id"])
            if not job:  # The first machine that the file names is where the work starts.
                self.add("jobs", product=product["id"], machine=self.machine(v)["id"], quantity=quantity, due=due, sale=sale["id"])
            elif not job["finished"]:
                self.change("jobs", job, quantity=quantity, due=due)

    def steps(self, v):
        self.step(v, self.product(v))

    def invoices(self, v):
        """An invoice here belongs to an order, so its row names one that is here. One order has one invoice."""
        who = self.person("customers", {"customer": v.get("customer")}, "customer")
        number, order = text(v.get("invoice") or "", "The invoice number", 60, False), text(v.get("order") or "", "The order number", 60, False)
        total, tax = amount(v, "amount"), amount(v, "tax")
        if not number or total is None:
            raise Refused("It needs an invoice number and an amount.")
        sale = order and self.one("SELECT * FROM orders WHERE customer=? AND reference=? COLLATE NOCASE", who["id"], order)
        if not sale:
            raise Refused(f"No order {order} of theirs is here. Bring in the orders first." if order else "It names no order, and an invoice here belongs to one.")
        said = (v.get("payment") or "").strip().lower()
        if said not in PAID and said not in UNPAID and not v.get("paid"):
            raise Refused(f"“{said}” doesn't say whether it is paid.")
        day, due = v.get("billed") or v.get("day"), v.get("due")
        paid = v.get("paid") or (day or self.today if said in PAID else None)
        there = self.one("SELECT * FROM invoices WHERE sale=?", sale["id"])
        if there:
            if ("invoices", there["id"]) in self.became:
                raise Refused(f"Order {order} has another invoice in this file, and one order has one invoice here.")
            return self.change("invoices", there, day=day, due=due, total=total, tax=tax, paid=paid)  # What is paid here isn't unpaid by an older list.
        self.add("invoices", sale=sale["id"], day=day or self.today, due=due or day or self.today, total=total, tax=tax or 0, paid=paid, **self.own_number("invoices", number))

    def products(self, v):
        self.product(v, True)

    def customers(self, v):
        self.person("customers", v, "customer")

    def suppliers(self, v):
        self.person("suppliers", v, "supplier")

    def machines(self, v):
        self.machine(v)


def together(held):
    """The state of an order whose lines say different things: it is open while one line is. A line that was called off is left out of what goes on."""
    states = {v.get("state") or ("shipped" if v.get("left") else "open") for _, v in held}
    if len(states) == 1:
        return held
    stay = [(n, v) for n, v in held if v.get("state") != "cancelled"]
    return [(n, {**{k: x for k, x in v.items() if k != "left"}, "state": "open"}) for n, v in stay] if "open" in states else [(n, {**v, "state": "shipped"}) for n, v in stay]


KINDS = ("orders", "steps", "products", "customers", "suppliers", "machines", "invoices")
ONE = {"orders": "order", "steps": "product"}


def whole_of(kind, n, v):
    """What only makes sense whole: an order with all its lines and steps, and a product with all its steps. Any other row is for itself."""
    if kind == "orders" and v.get("order"):
        return v.get("customer", "").lower(), v["order"].lower()
    if kind == "steps":
        return (v.get("code") or v.get("product") or "").lower()
    return n


def listed(counts):
    parts = [f"{count:,} {CALLED[kind][count != 1]}" for kind, count in counts.items() if kind in CALLED]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


# What a row of purchases is called there. A program may name a part by its number only, and one that asks no price may still know the cost.
BOUGHT = {"supplier": ("supplier",), "material": ("product", "code"), "quantity": ("quantity",), "ordered": ("day",), "due": ("due",), "arrived": ("came",), "good": ("good",), "bad": ("bad",), "price": ("price", "cost"), "batch": ("batch",), "reference": ("order",)}


def purchases(connect, path, held, keep):
    """Deliveries have rules of their own, for what came late, short or twice. They read a file of their own, so one is written for them."""
    out, wrong = io.StringIO(), []
    write = csv.writer(out, lineterminator="\n")
    write.writerow(BOUGHT)
    write.writerows([next((v[k] for k in keys if k in v), "") for keys in BOUGHT.values()] for _, v in held)
    said = supply.load(path, "purchases", out.getvalue(), connect, keep, wrong) if held else {"done": "Everything was here already."}
    return said, [{"row": held[w["row"] - 2][0], "why": w["why"]} for w in wrong]


def bring(connect, path, read, keep):
    """Put what the engine read into the records. `keep` False only shows what would come of it. `new` and `changed` say it in words,
    and `gone` names the orders that are open here and not in the file any more."""
    kind = read["kind"]
    if kind not in (*KINDS, "purchases"):
        raise Refused("Choose what the file holds.")
    if read["lacks"]:
        raise Refused("The file has no column for what this needs.")
    if len(read["rows"]) > MOST:
        raise Refused(f"That is more than {MOST:,} rows. Split the file.")
    wrong, blamed, groups, gone = [], {}, {}, []
    for odd in read["odd"]:
        blamed.setdefault(odd["row"], []).append(f"{odd['column']} “{odd['value']}”: {odd['why']}")
    if kind == "purchases":
        said, wrong = purchases(connect, path, [(n, v) for n, v in read["rows"] if n not in blamed], keep)
        wrong = sorted([{"row": n, "why": " ".join(why)} for n, why in blamed.items()] + wrong, key=lambda w: w["row"])
        return {"new": "", "changed": "", "unpriced": 0, "gone": [], "change": None, **said, "wrong": wrong}
    with closing(connect(path)) as db:
        if not rows(db, "SELECT 1 FROM company"):
            raise Refused("Set up the company first.")
        db.execute("BEGIN IMMEDIATE")
        try:
            before.watch(db)
            work = Work(db, date.today().isoformat())
            for n, values in read["rows"]:
                groups.setdefault(whole_of(kind, n, values), []).append((n, values))
            for held in groups.values():
                faults = {n: " ".join(blamed[n]) for n, _ in held if n in blamed}
                db.execute("SAVEPOINT one")
                work.trail = []
                for n, values in () if faults else together(held) if kind == "orders" else held:
                    try:
                        getattr(work, kind)(values)
                    except (Refused, before.HELD) as error:
                        faults[n] = str(error) if isinstance(error, Refused) else "It doesn't fit the records."
                        break
                if faults:
                    db.execute("ROLLBACK TO one")
                    work.back()
                    first = min(faults)
                    wrong += [{"row": n, "why": faults.get(n) or f"It belongs to the same {ONE[kind]} as row {first}, which can't go in."} for n, _ in held]
                db.execute("RELEASE one")
            wrong.sort(key=lambda w: w["row"])
            new, changed = listed(work.count("new")), listed(work.count("changed"))
            done = " ".join(filter(None, [new and f"Added {new}.", changed and f"Updated {changed}."])) or "Everything was here already."
            if kind == "orders" and any(table == "orders" and became != "new" for (table, _), became in work.became.items()):
                # The same list came before. What is open here and no longer in it has left or was called off there: a person knows which.
                named = {v["order"].lower() for _, v in read["rows"] if v.get("order")}
                gone = [o["reference"] for o in rows(db, "SELECT reference FROM orders WHERE status='open' AND reference<>'' ORDER BY due, id") if named and o["reference"].lower() not in named]
            if kind == "orders" and new:
                fresh = [ident for (table, ident), became in work.became.items() if table == "orders" and became == "new"]
                open_ = sum(o["status"] == "open" for ident in fresh for o in rows(db, "SELECT status FROM orders WHERE id=?", ident))
                if open_ < len(fresh):
                    done += f" {open_:,} of the orders {'is' if open_ == 1 else 'are'} open, and the others have left or were called off." if open_ else " None of the orders is open any more."
            seen, change = before.touched(db), None
            if keep and seen:
                change = store.note(db, "person", f"import_{kind}", {"rows": len(read["rows"]) - len(wrong), "left out": len(wrong)}, done)
                before.keep(db, change, seen)
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT" if keep else "ROLLBACK")
    return {"done": done, "new": new, "changed": changed, "wrong": wrong, "unpriced": len(work.unpriced), "gone": gone, "change": change}
