"""Read-only checks on four Messy ERP exports. No database, SQL, file paths or model required."""
from collections import defaultdict
from datetime import date
from pathlib import Path
import re

from apps.predictions import table

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "messy-erp"
COLUMNS = {
    "parts": "part_id sku description uom reorder_point active",
    "inventory": "part_id on_hand_qty uom",
    "purchase_orders": "po_id part_id qty_each status received_date order_date due_date",
    "sales": "sale_id part_id qty_each sale_date",
}


def integer(value, minimum=1):
    if not re.fullmatch(r"-?[0-9]{1,12}", value) or int(value) < minimum or value != str(int(value)):
        raise ValueError("Check the ERP identifiers and quantities. Use whole numbers without leading zeros.")
    return int(value)


def day(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    except ValueError:
        pass
    raise ValueError("Use YYYY-MM-DD dates in ERP exports.")


def read_tables(body):
    if not isinstance(body, dict) or set(body) - {"tables", "example", "part_id"}:
        raise ValueError("Choose the ERP example or supply the four CSV tables.")
    if body.get("example") is True and "tables" not in body:
        tables = {k: (EXAMPLE / (k + ".csv")).read_text(encoding="utf-8") for k in COLUMNS}
    else:
        tables = body.get("tables")
        if body.get("example", False) is not False or not isinstance(tables, dict) or set(tables) != set(COLUMNS):
            raise ValueError("Supply parts, inventory, purchase_orders and sales together.")
    result = {}
    for name, fields in COLUMNS.items():
        columns, rows = table(tables[name])
        required = fields.split()
        if not set(required).issubset(columns):
            raise ValueError(f"Check the headings in {name}. Expected {fields}.")
        keyed = {}
        for row in rows:
            key = row[required[0]]
            integer(key)
            integer(row["part_id"])
            if key in keyed:
                raise ValueError(f"Duplicate record identifier in {name}.")
            keyed[key] = row
        result[name] = dict(sorted(keyed.items(), key=lambda item: int(item[0])))
    return result


def audit(body):
    tables = read_tables(body)
    parts, inventory = tables["parts"], tables["inventory"]
    issues, blocked = [], set()

    def flag(kind, name, key, reason):
        issues.append(dict(kind=kind, table=name, key=key, reason=reason))
        blocked.add(tables[name][key]["part_id"])

    if set(parts) != set(inventory):
        raise ValueError("Match each part to one inventory record. Check for missing or unknown part IDs.")
    seen = {}
    for pid, part in parts.items():
        stock = inventory[pid]
        if any(not value or len(value) > 160 or not value.isprintable()
               for value in (part["sku"], part["description"], part["uom"], stock["uom"])):
            raise ValueError("Check the SKU, description and units for each part.")
        if part["active"] not in ("0", "1"):
            raise ValueError("Use 1 for active parts and 0 for inactive parts.")
        if part["reorder_point"]:
            integer(part["reorder_point"], 0)
        elif part["active"] == "1":
            flag("missing_reorder_point", "parts", pid, "Set a reorder point for this active part.")
        matches = set()
        for field in ("sku", "description"):
            normalized = " ".join(part[field].casefold().split())
            previous = seen.setdefault((field, normalized), pid)
            if previous != pid:
                matches.add(previous)
        if matches:
            blocked.update(matches)
            flag("duplicate_part", "parts", pid, "Check possible duplicates with part " + " and ".join(sorted(matches)) + ".")
        if stock["uom"].casefold() != part["uom"].casefold():
            flag("uom_mismatch", "inventory", pid, "Reconcile inventory and part units before counting stock.")
        if integer(stock["on_hand_qty"], -10**12) < 0:
            flag("negative_on_hand", "inventory", pid, "Recount negative on-hand inventory.")

    for key, po in tables["purchase_orders"].items():
        integer(po["qty_each"])
        ordered = day(po["order_date"])
        received = day(po["received_date"]) if po["received_date"] else None
        if ordered > day(po["due_date"]) or (received and ordered > received):
            raise ValueError("Check the order, due and receipt dates.")
        state = po["status"].casefold()
        if state not in ("open", "received", "cancelled") or (state == "received" and not received):
            raise ValueError("Check purchase order status and receipt dates.")
        if po["part_id"] not in parts:
            flag("orphan_po", "purchase_orders", key, "The order references a missing part.")
        if received and state == "open":
            flag("received_but_open", "purchase_orders", key, "Reconcile the receipt before counting this open order.")

    sales = defaultdict(lambda: defaultdict(int))
    dates = set()
    for row in tables["sales"].values():
        pid = row["part_id"]
        if pid not in parts:
            raise ValueError("A sale references an unknown part. Check the parts export.")
        when = day(row["sale_date"])
        dates.add(when)
        sales[pid][when] += integer(row["qty_each"], 0)
        if sales[pid][when] > 10**12:
            raise ValueError("Check the daily quantity sold.")
    # An absent date could mean either a quiet day or a truncated export.
    # Require an observation (including an explicit zero) on every day.
    span = (max(dates) - min(dates)).days + 1
    eligible = [dict(part_id=pid, sku=p["sku"], description=p["description"], days=span)
                for pid, p in parts.items() if pid not in blocked and p["active"] == "1"
                and p["uom"].casefold() == "each" and span >= 30 and len(sales[pid]) == span]
    answer = dict(issues=issues, records=sum(map(len, tables.values())),
                  eligible=eligible, excluded=len(parts)-len(eligible))
    if "part_id" in body:
        selected = body["part_id"]
        if not any(selected == p["part_id"] for p in eligible):
            raise ValueError("Choose a checked part with complete daily sales for at least 30 days.")
        answer["csv"] = "date,demand\n" + "".join(f"{d},{qty}\n" for d, qty in sorted(sales[selected].items()))
    return answer
