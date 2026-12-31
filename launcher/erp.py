"""The company's own ERP with one key: read every quarter of an hour, never written to.

What it holds goes the way of any file from another program (launcher/bring.py): read, shown, and added after a yes. After that yes it stays up to date by
itself. The key lies in this computer's keychain and is sent to that one address only. Only the reading requests stand in this file, but whoever has
the key could do more with it, so the page asks for a key of somebody there who may only read.
"""

import csv
import io
import json
import re
import threading
import time
from urllib.parse import quote, urlsplit

from infra import fence, vault
from infra.web import Call, Failed, place

from . import bring
from .workbench import replace

NOTHING = re.compile(r"Everything was here already|Added 0 [a-z ]+\.(?! More)")
PAGE, MOST, EVERY = 500, 100_000, 900
CALLED = {"customers": "customers", "suppliers": "suppliers", "products": "products", "orders": "order lines", "purchases": "purchase lines"}
ORDER = tuple(CALLED)  # Whoever orders has to be known before the order.
KINDS = {
    "odoo": {"name": "Odoo", "about": "Version 19 or newer, on a plan with access from outside", "key": "API key", "example": "https://company.odoo.com",
             "where": "In Odoo, open your profile, then Account Security, then New API Key. Best as somebody who may only read."},
    "erpnext": {"name": "ERPNext", "about": "Your own server or Frappe Cloud", "key": "API key and secret, with a colon between them", "example": "https://company.erpnext.com",
                "where": "In ERPNext, open the user, then Settings, then API Access, then Generate Keys. Best a user who may only read."},
}


def day(v):
    return str(v)[:10] if v else ""


def arrived(there, ident):
    """What came of a line until now, and the last day that something came."""
    all_ = there.get(ident) or []
    return {"Received Qty": sum(n for n, _ in all_) or "", "Received Date": max((d for _, d in all_), default="")}


def second(v):
    """Odoo names another record as [number, name]."""
    return v[1] if isinstance(v, list) and len(v) > 1 else v or ""


class Reads:
    """One ERP at one address."""

    def __init__(self, kind, address, key):
        self.kind, self.address, self.key = kind, address, key

    def ask(self, method, path, body=None):
        head = {"Accept": "application/json", "Authorization": f"bearer {self.key}" if self.kind == "odoo" else f"token {self.key}"}
        if body is not None:
            head["Content-Type"] = "application/json"
        with fence.way(urlsplit(self.address).hostname), Call(method, self.address + path, head, None if body is None else json.dumps(body).encode(), 60) as call:
            if call.status in (401, 403):
                raise ValueError(f"{KINDS[self.kind]['name']} didn’t take this key, or it may not read this.")
            if call.status == 404:
                raise ValueError(f"There is no {KINDS[self.kind]['name']} at this address" + (", or it is older than version 19." if self.kind == "odoo" else "."))
            try:
                return json.loads(call.check().read(50_000_000))
            except ValueError:
                raise ValueError(f"{KINDS[self.kind]['name']} gave an answer that I can’t read. Check the address.") from None

    def pages(self, one):
        """Everything there, page by page. `one(start)` reads a page."""
        out = []
        while len(out) < MOST:
            got = one(len(out))
            if not isinstance(got, list) or not all(isinstance(r, dict) for r in got):
                raise ValueError(f"{KINDS[self.kind]['name']} gave an answer that I can’t read. Check the address.")
            out += got
            if len(got) < PAGE:
                return out
        raise ValueError(f"That is more than {MOST:,} rows. I can’t look after that many yet.")

    def odoo(self, model, fields, domain):
        return self.pages(lambda at: self.ask("POST", f"/json/2/{model}/search_read", {"domain": domain, "fields": fields, "limit": PAGE, "offset": at, "order": "id"}))

    def frappe(self, kind, fields, filters=()):
        def one(at):
            found = self.ask("GET", f"/api/resource/{quote(kind)}?fields={quote(json.dumps(fields))}&filters={quote(json.dumps(list(filters)))}&limit_start={at}&limit_page_length={PAGE}&order_by={quote('creation asc')}")
            return found.get("data") if isinstance(found, dict) else None
        return self.pages(one)

    def tables(self):
        """{kind: rows with the headings that the reader of files knows}."""
        return self.from_odoo() if self.kind == "odoo" else self.from_erpnext()

    def from_odoo(self):
        person = lambda who, r: {who: r["name"], "Email": r.get("email") or "", "Phone": r.get("phone") or ""}  # noqa: E731
        sales = {r["id"]: r for r in self.odoo("sale.order", ["name", "date_order", "commitment_date", "delivery_status"], [["state", "in", ["sale", "done", "cancel"]]])}
        products = self.odoo("product.product", ["default_code", "name", "list_price", "qty_available"], [["sale_ok", "=", True]])
        code = {r["id"]: r.get("default_code") or f"ODOO-{r['id']}" for r in products}
        named = {r["id"]: r["name"] for r in products}
        of = lambda r: r["product_id"][0] if isinstance(r.get("product_id"), list) else None  # noqa: E731
        came = {}
        for r in self.odoo("stock.move", ["purchase_line_id", "quantity", "date"], [["purchase_line_id", "!=", False], ["state", "=", "done"], ["location_dest_id.usage", "=", "internal"]]):
            came.setdefault(r["purchase_line_id"][0], []).append((r["quantity"], day(r["date"])))
        lines, bought = (self.odoo(m, f, d) for m, f, d in (
            ("sale.order.line", ["order_id", "order_partner_id", "product_id", "product_uom_qty", "price_unit", "state"], [["state", "in", ["sale", "done", "cancel"]], ["display_type", "=", False]]),
            ("purchase.order.line", ["partner_id", "product_id", "product_qty", "price_unit", "date_order", "date_planned"], [["state", "in", ["purchase", "done"]], ["display_type", "=", False]])))
        out = []
        for r in lines:
            sale = sales.get(r["order_id"][0]) if isinstance(r.get("order_id"), list) else None
            if sale and of(r) in code:
                out.append({"Order No": sale["name"], "Customer": second(r["order_partner_id"]), "Part No": code[of(r)], "Description": named[of(r)], "Qty": r["product_uom_qty"], "Unit Price": r["price_unit"], "Order Date": day(sale["date_order"]),
                            "Due Date": day(sale.get("commitment_date")), "Status": "Cancelled" if r["state"] == "cancel" else "Shipped" if sale.get("delivery_status") == "full" else "Open"})
        return {"customers": [person("Customer", r) for r in self.odoo("res.partner", ["name", "email", "phone"], [["customer_rank", ">", 0]])],
                "suppliers": [person("Supplier", r) for r in self.odoo("res.partner", ["name", "email", "phone"], [["supplier_rank", ">", 0]])],
                "products": [{"Part No": code[r["id"]], "Description": r["name"], "Price": r["list_price"], "Stock": r.get("qty_available") or 0} for r in products], "orders": out,
                "purchases": [{"Supplier": second(r["partner_id"]), "Description": second(r["product_id"]), "Qty": r["product_qty"], "Price": r["price_unit"], "Order Date": day(r["date_order"]), "Due Date": day(r["date_planned"]), **arrived(came, r["id"])} for r in bought if r.get("product_id")]}

    def from_erpnext(self):
        of = lambda table, *names: [f"`tab{table}`.{n}" for n in names]  # noqa: E731
        stock = {}
        for r in self.frappe("Bin", ["item_code", "actual_qty"]):
            stock[r["item_code"]] = stock.get(r["item_code"], 0) + (r["actual_qty"] or 0)
        came = {}
        for r in self.frappe("Purchase Receipt", ["posting_date", *of("Purchase Receipt Item", "purchase_order_item", "qty")], [["docstatus", "=", 1]]):
            came.setdefault(r["purchase_order_item"], []).append((r["qty"], day(r["posting_date"])))
        contact = lambda who, r: {who: r[f"{who.lower()}_name"], "Email": r.get("email_id") or "", "Phone": r.get("mobile_no") or ""}  # noqa: E731
        state = {"Completed": "Shipped", "Cancelled": "Cancelled", "Closed": "Shipped", "To Bill": "Shipped"}  # What is only still to be billed has left.
        return {"customers": [contact("Customer", r) for r in self.frappe("Customer", ["customer_name", "email_id", "mobile_no"])],
                "suppliers": [contact("Supplier", r) for r in self.frappe("Supplier", ["supplier_name", "email_id", "mobile_no"])],
                "products": [{"Part No": r["item_code"], "Description": r["item_name"], "Price": r.get("standard_rate") or 0, "Stock": stock.get(r["item_code"], 0)} for r in self.frappe("Item", ["item_code", "item_name", "standard_rate"], [["is_sales_item", "=", 1], ["disabled", "=", 0]])],
                "orders": [{"Order No": r["name"], "Customer": r["customer_name"], "Part No": r["item_code"], "Description": r["item_name"], "Qty": r["qty"], "Unit Price": r["rate"], "Order Date": day(r["transaction_date"]), "Due Date": day(r["delivery_date"]), "Status": state.get(r["status"], "Open")}
                           for r in self.frappe("Sales Order", ["name", "customer_name", "transaction_date", "status", *of("Sales Order Item", "item_code", "item_name", "qty", "rate", "delivery_date")], [["docstatus", "!=", 0]])],
                "purchases": [{"Supplier": r["supplier_name"], "Description": r["item_name"], "Qty": r["qty"], "Price": r["rate"], "Order Date": day(r["transaction_date"]), "Due Date": day(r["schedule_date"]), **arrived(came, r["line"])}
                              for r in self.frappe("Purchase Order", ["supplier_name", "transaction_date", "`tabPurchase Order Item`.name as line", *of("Purchase Order Item", "item_name", "qty", "rate", "schedule_date")], [["docstatus", "=", 1]])]}


ASKED = re.compile(r"(?i)^(?:please )?(?:connect|sign (?:me )?in (?:to|with)|log (?:me )?in (?:to|with)|link|hook up)(?: (?:me )?(?:to|with))? (?:my |our |the )?(?P<what>erp(?: system)?|odoo|erp ?next|sap|netsuite|dynamics|epicor|infor)[.!]?$")


def asked(text):
    """"Connect our ERP", said in one sentence."""
    if not (m := ASKED.match(" ".join(str(text).split()))):
        return None
    what, base = m["what"].lower().replace(" ", ""), {"id": "erp", "drawer": None, "rows": [], "how": "", "asks": []}
    if what in ("sap", "netsuite", "dynamics", "epicor", "infor"):
        return {**base, "say": f"I can’t read {m['what'] if what != 'sap' else 'SAP'} by itself yet.", "more": "Hand me its lists as Excel or CSV files, or connect the database behind it. I read those today."}
    return {**base, "say": "I need its address and one key.", "more": "A key of somebody who may only read is best. I keep it in this computer’s keychain, send it to that address only, and never write there.", "erp": what if what in KINDS else ""}


def sheet(rows):
    out = io.StringIO()
    write = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
    write.writeheader()
    write.writerows(rows)
    return out.getvalue()


class Erp:
    def __init__(self, desk):
        self.desk, self.file, self.lock, self.stop = desk, desk.home / "erp.json", threading.Lock(), threading.Event()

    def load(self):
        try:
            held = json.loads(self.file.read_text())
            return held if held["kind"] in KINDS and place(held["address"]) in (0, 1) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def view(self):
        held = self.load()
        return {"kinds": [{"id": k, **v} for k, v in KINDS.items()], "keeper": vault.keeper(), "held": held and {k: v for k, v in held.items() if k != "key"} | {"name": KINDS[held["kind"]]["name"]}}

    def do(self, body):
        what = body.get("do", "view")
        if what == "connect":
            return self.connect(body)
        if what == "add":
            return self.fresh(True)
        if what == "forget":
            if held := self.load():
                vault.drop(held["key"])
                self.file.unlink()
        elif what != "view":
            raise ValueError("Unknown action")
        return self.view()

    def connect(self, body):
        """Try the key by reading once. Only if that works is it kept, and nothing is in the records before the next yes."""
        kind, key = body.get("kind"), str(body.get("key") or "").strip()
        if kind not in KINDS:
            raise ValueError("Pick your ERP.")
        address = str(body.get("address") or "").strip().rstrip("/")
        address = address if "://" in address else f"https://{address}"
        place(address)
        if urlsplit(address).path or urlsplit(address).query:
            address = "{0.scheme}://{0.netloc}".format(urlsplit(address))  # Most people copy the address of the page they are on.
        if not key or kind == "erpnext" and key.count(":") != 1:
            raise ValueError(f"I need the {KINDS[kind]['key']}.")
        found = self.read(Reads(kind, address, key).tables)
        reference = f"{self.desk.links.tag}/erp/KEY"
        vault.put(reference, key)
        replace(self.file, {"kind": kind, "address": address, "key": reference, "since": int(time.time()), "on": False, "last": None, "said": ""})
        said = self.take(found, False)
        return {**self.view(), "found": {CALLED[k]: len(v) for k, v in found.items() if v}, **said}

    @staticmethod
    def read(work):
        try:
            return work()
        except Failed as error:
            raise ValueError(str(error)) from None
        except (KeyError, TypeError, IndexError):
            raise ValueError("The ERP names its fields differently from what I know. I took nothing.") from None

    def take(self, tables, keep):
        """Add or show what is new. The rows that don't fit stay out, and are named."""
        done, out = [], []
        for kind in ORDER:
            if rows := tables.get(kind):
                said = bring.do(self.desk, {"do": "see", "text": sheet(rows), "kind": kind})
                if keep and said.get("done") and not NOTHING.match(said["done"]):
                    said = bring.do(self.desk, {"do": "add", "text": sheet(rows), "kind": kind, "seen": said["done"]})
                    done.append(said["done"])
                if said.get("trouble") or said.get("lacks"):
                    out.append({"kind": CALLED[kind], "why": said.get("trouble") or "A column is missing."})
                out += [{"kind": CALLED[kind], "why": w["why"]} for w in said.get("wrong", [])[:20]]
        return {"done": " ".join(done), "out": out[:40]}

    def fresh(self, first=False):
        """Read it again and take in what changed there. The first time is the owner's yes to all that follow."""
        with self.lock:
            held = self.load()
            if not held or not (held["on"] or first):
                return None
            said = self.take(self.read(Reads(held["kind"], held["address"], vault.get(held["key"])).tables), True)
            replace(self.file, {**held, "on": True, "last": int(time.time()), "said": ""})
            return {**self.view(), **said}

    def keep(self):
        while not self.stop.wait(EVERY):
            try:
                self.fresh()
            except (OSError, ValueError) as error:  # It says so where the ERP stands, and tries again.
                if held := self.load():
                    replace(self.file, {**held, "said": str(error)[:300]})
