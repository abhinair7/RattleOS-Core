"""A person's inventory of managed business data. No tool exposes this inventory to a model."""
from pathlib import Path
import re

from apps import store
from apps.figures import FIGURES

# A role here describes responsibility, not an access grant or a named employee.
TABLES = {
    "company": ("Company settings", "Administration", "Currency and tax rate"),
    "customers": ("Customer contacts", "Sales", "Customers"),
    "products": ("Finished goods, prices and counts", "Stock", "Pieces and money"),
    "orders": ("Sales orders and dispatch state", "Sales", "Orders"),
    "lines": ("Products promised on each order", "Sales", "Pieces and money"),
    "invoices": ("Bills, due dates and payments", "Finance", "Money"),
    "machines": ("Equipment and current stops", "Production", "Machines"),
    "stops": ("Downtime and reasons", "Production", "Start and end times"),
    "jobs": ("Work orders, output and scrap", "Production", "Pieces"),
    "shifts": ("When the company works", "Production", "Days and times"),
    "closed": ("Days on which nobody works", "Production", "Days"),
    "steps": ("How each product is made", "Engineering", "Minutes to set up, seconds for one piece"),
    "runs": ("Every step that ran on a machine", "Production", "Pieces and minutes"),
    "faults": ("Pieces that turned out wrong, and why", "Quality", "Pieces and money"),
    "measures": ("What is measured, and its limits", "Quality", "In the unit of each measurement"),
    "readings": ("Measured values", "Quality", "In the unit of each measurement"),
    "suppliers": ("Supplier contacts", "Purchasing", "Suppliers"),
    "materials": ("Material counts and costs", "Stock", "Unit on each material and money"),
    "recipes": ("Material needed per product", "Engineering", "Material units per piece"),
    "offers": ("Supplier terms", "Purchasing", "Money per material unit and days"),
    "purchases": ("Orders placed with suppliers", "Purchasing", "Orders"),
    "purchase_lines": ("Amounts and promised dates", "Purchasing", "Material units and money"),
    "receipts": ("Accepted and rejected receipts", "Quality", "Material units"),
    "uses": ("Material consumed", "Production", "Material units"),
    "planning": ("Reordering assumptions", "Purchasing", "Rates and money"),
    "made": ("Finished parts, day by day", "Production", "Pieces"),
    "moves": ("Every change of a count", "Stock", "Pieces and material units"),
    "changes": ("Who changed the records and when", "Administration", "Changes"),
    "ways_back": ("Earlier values for undo", "Administration", "Changes"),
    "decisions": ("What was decided, why, what was expected and what came", "Management", "In the unit of its figure"),
    "calls": ("Numbers of calls that were carried out, so none is done twice", "Administration", "Calls"),
    "facts": ("What people asked Mellobell to remember", "Management", "Sentences"),
    "kept": ("Customers and suppliers kept here", "Administration", "Records"),
}

DEFINITIONS = {
    "On time and complete": ("Group by supplier, purchase and promised day. Count completed deliveries and those past due. "
                             "Divide deliveries completed by the promised day by that count. Leave out cancelled purchases. "
                             "With no deliveries to judge the rate is unknown.", "engine/src/supply.rs"),
    **{f.name: (f"Counted by the week from the records, for all or for one {f.of}.", "apps/figures.py") for i, f in FIGURES.items() if i != "on_time"},
    "Overdue": ("Sum unpaid invoice totals with a due date before today.", "apps/business.py · summary"),
    "Running low": ("Count products whose stock is at or below their reorder level.", "apps/business.py · products"),
}


def modified(file):
    # A file date is not a promise that every row was checked on that date.
    return max((p.stat().st_mtime_ns // 1000000 for p in (file, Path(str(file) + "-wal")) if p.is_file()), default=None)


def view(desk):
    rows = []

    def add(kind, name, meaning, owner, unit, at, access, **more):
        rows.append(dict(kind=kind, name=name, meaning=meaning, owner=owner, unit=unit,
                         at=at, access=access, **more))

    company = desk.ready()
    if company:
        stamp = modified(desk.file)
        access = "Desktop user. AI reads through permitted tools and record rules."
        add("File", desk.file.name, "Company records", company["name"], "Bytes", stamp, access, count=desk.file.stat().st_size)
        for table in desk.bench.schema()["tables"]:
            name = table["name"]
            meaning, owner, unit = TABLES.get(name, ("Company table", "Unassigned", "Unspecified"))
            unit = unit.replace("Money", "money").replace("money", company["currency"] + " in hundredths")
            add("Table", name, meaning, owner, unit, stamp,
                "Desktop user. Internal controls." if name in ("kept", "ways_back", "changes", "calls") else access,
                count=table["rows"], fields=table["columns"])
        for copy in store.backups(desk.file):
            add("Backup", copy["name"], "Company snapshot", "Administration", "Bytes",
                modified(store.folder(desk.file) / copy["name"]), "Local file permissions", count=copy["size"])
    for doc in desk.documents.view()["rows"]:
        apps = ", ".join(doc["apps"]) or "no apps"
        access = "Desktop user and " + apps + (". Local only." if doc["stays"] else ". Remote use needs clearance.")
        add("Document", doc["name"], doc["kind"][1:].upper() + " document", "Unassigned", "Pages",
            doc["added"], access, count=doc["pages"], document=doc["id"])
    for base in desk.bases.view()["bases"]:
        file = desk.bases.file(base["id"])
        stamp = modified(file)
        access = "Desktop user. Keys and per-run table permissions apply."
        if base.get("server"):
            access += f" Lives on {base['server']['host']}, where that server's own rights apply too."
        add("File", base["name"], "Database" if "error" not in base else "Database unavailable",
            "Unassigned", "Bytes", stamp, access, count=file.stat().st_size if file.is_file() else None)
        for table in base["tables"]:
            fields = [c["name"] for c in table["columns"]]
            units = [u for f in fields for u in re.findall(r"\(([^()]+)\)$", f)]
            add("Table", base["name"] + " / " + table["name"], "User table", "Unassigned",
                ", ".join(units) or "Unspecified", stamp, access, count=table["rows"], fields=fields)
    for file in sorted(desk.bases.exports.rglob("*")):
        if not file.is_symlink() and file.is_file():
            add("Export", str(file.relative_to(desk.bases.exports)), "Exported file", "Unassigned",
                "Bytes", modified(file), "Local file permissions", count=file.stat().st_size)
    return {"items": rows, "definitions": DEFINITIONS}
