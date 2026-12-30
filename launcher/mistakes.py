"""What can be wrong in records that are intact. It needs nothing but the records."""

from contextlib import closing
from datetime import datetime, timedelta
import re

from apps.store import reading

FIRM = re.compile(r"\b(inc|incorporated|ltd|limited|llc|gmbh|corp|corporation|co|company|ag|sa|bv|plc)\b|[^\w]+")

# What can be wrong in records that are intact: [name, what to do, app, where in it, SQL that lists the records].
RULES = (
    ("Shipped without an invoice", "Nobody was billed for these.", "orders", "Shipped", "SELECT 'Order ' || id FROM orders WHERE status='shipped' AND EXISTS(SELECT 1 FROM invoices) AND id NOT IN (SELECT sale FROM invoices)"),
    ("Orders open for over 30 days", "Ship or cancel them.", "orders", "To ship", "SELECT 'Order ' || id FROM orders WHERE status='open' AND day<:month"),
    ("Invoices over 30 days late", "Call the customer.", "invoices", "Overdue", "SELECT 'Invoice ' || id FROM invoices WHERE paid IS NULL AND due<:month"),
    ("Stops that began over a day ago", "Is the machine really still down?", "production", None, "SELECT m.name FROM stops s JOIN machines m ON m.id=s.machine WHERE s.ended IS NULL AND s.began<:yesterday"),
    ("Late jobs", "Move the date or the machine.", "production", None, "SELECT 'Job ' || id FROM jobs WHERE finished IS NULL AND due<:today"),
    ("Jobs that wait for a stopped machine", "They can't go on until it runs.", "production", None, "SELECT 'Job ' || j.id FROM jobs j JOIN machines m ON m.id=j.machine WHERE j.finished IS NULL AND m.stopped<>''"),
    ("Products that cost nothing", "Set a price.", "stock", None, "SELECT name FROM products WHERE price=0"),
    ("Customers without an email address", "Invoices can't be sent to them.", "customers", None, "SELECT name FROM customers WHERE email=''"),
)


def findings(records, now=None):
    now = now or datetime.now()
    times = {"today": now.date().isoformat(), "month": (now.date() - timedelta(days=30)).isoformat(), "yesterday": (now - timedelta(days=1)).isoformat(timespec="minutes")}
    out = []
    with closing(reading(records, 5)) as db:
        for name, advice, app, where, text in RULES:
            rows = [r[0] for r in db.execute(text, {k: v for k, v in times.items() if f":{k}" in text})]
            if rows:
                out.append({"name": name, "advice": advice, "app": app, "go": where, "count": len(rows), "which": rows[:5]})
        alike = {}
        for name, in db.execute("SELECT name FROM customers ORDER BY name"):
            alike.setdefault(FIRM.sub("", name.casefold()) or name, []).append(name)
    twice = [" and ".join(names) for names in alike.values() if len(names) > 1]
    if twice:
        out.append({"name": "Customers that look the same", "advice": "Their orders may be split between two entries.", "app": "customers", "go": None, "count": len(twice), "which": twice[:5]})
    return out
