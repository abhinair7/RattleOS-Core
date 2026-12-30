"""Is everything working, and are the records in order? One answer for the Health screen, `rattleos health` and a company's own monitoring."""

from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sqlite3
import time
import urllib.request

from apps.store import reading
from . import placement, proofs

AREAS_OF = {"Kernel answers": "AI safety", "Decision time": "AI safety", "Proof checker": "AI safety", "Company records": "Records", "Backups": "Records", "Disk space": "This computer"}
ORDER = ("Records", "AI", "AI safety", "This computer")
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


class Health:
    def __init__(self, policy, records, offsite, links, traces):
        self.policy, self.records, self.offsite, self.links, self.traces, self.care = policy, Path(records), offsite, links, traces, None
        self.meter = None  # What counts the calls to models. The desk sets it.
        self.spare = None  # When the spare of a company on a stick was last brought up to date. None if it isn't on one.

    def view(self):
        checks = [{**c, "area": AREAS_OF[c["name"]], "app": "data" if c["name"] == "Backups" else "proof" if AREAS_OF[c["name"]] == "AI safety" else None, "go": "backups" if c["name"] == "Backups" else None} for c in proofs.health(self.policy, self.records)]

        def check(area, name, work, app=None, go=None):
            try:
                state, detail = work()
            except Exception as error:  # A check that breaks is a failed check.
                state, detail = "bad", str(error)[:200] or type(error).__name__
            checks.append({"area": area, "name": name, "state": state, "detail": detail, "app": app, "go": go})

        def copies():
            if self.spare:
                spare = self.spare()
                if not spare:
                    return "warn", "Half is on the stick, and there is no spare. A stick that breaks takes the records with it"
                days = (time.time() - spare["at"]) / 86400
                return ("warn" if days > 7 and not spare["same"] else "ok"), "On the stick and on a spare, which has " + ("everything" if spare["same"] else f"what there was {round(days)} days ago" if days >= 2 else "all but the newest changes")
            seen = self.offsite.view()
            place = seen["place"]
            if not place:
                return "warn", "None. A lost or stolen computer takes the backups with it"
            if seen["trouble"] or place["same"]:
                return "bad" if seen["trouble"] else "warn", seen["trouble"] or "They are on the same disk as the records"
            return ("ok", f"The newest was fetched back and opened on {place['checked'][:10]}") if place["checked"] else ("warn", "Nothing copied yet")

        def models():
            try:
                with urllib.request.urlopen(f"{placement.OLLAMA}/api/tags", timeout=2) as answer:
                    count = len(json.loads(answer.read(4_000_000)).get("models") or [])
            except (OSError, ValueError):
                count = None
            # Nothing needs a model. It is worth a word only where a person chose that an app asks one on this computer.
            wants = any((rule or {}).get("place") == "here" for rule in (self.links.view().get("apps") or {}).values())
            if count is None and wants:
                return "warn", "Ollama isn't running, so no model answers on this computer"
            return ("warn" if wants and not count else "ok"), f"{count or 'None'} on this computer"

        def connections():
            held = self.links.view()
            if held.get("error"):
                return "bad", str(held["error"])[:200]
            broken = [c["name"] for c in held["connections"] if c["state"] == "failed"]
            return ("bad", f"{', '.join(broken)} didn't answer") if broken else ("ok", f"{len(held['connections'])} connected" if held["connections"] else "None yet")

        def answers():
            since = (time.time() - 86400) * 1000
            rows = [r for r in self.traces.view()["rows"] if r["at"] >= since]
            failed = sum(r["state"] == "failed" for r in rows)
            if not rows:
                return "ok", "None in the last 24 hours"
            return ("bad" if failed * 2 > len(rows) else "warn" if failed else "ok"), f"{failed} of {len(rows)} failed in the last 24 hours"

        check("Records", "Copies in another place", copies, "stick" if self.spare else "data", "spare" if self.spare else "backups")
        def whole():
            seen = self.care.view()["stores"] if self.care else []
            bad = [s for s in seen if s["trouble"]]
            if bad:
                return "bad", "; ".join(f"{s['name']}: {s['trouble']}" for s in bad)[:300]
            odd = [s for s in seen if s["odd"]]
            if odd:
                return "bad", "; ".join(f"{s['name']}: {s['odd'][0]}" for s in odd)[:300]
            broken = sum(len(s["broken"]) for s in seen)
            if broken:
                return "warn", f"{broken} of the copies don't open any more"
            waiting = sum(not s["checked"] for s in seen)
            return "ok", f"{len(seen) - waiting} of {len(seen)} files were checked" if waiting else f"All {len(seen)} files are whole"

        check("Records", "Your data", whole, "data", "backups")
        check("AI", "Local models", models, "connections", {"at": "here"})
        check("AI", "Connections", connections, "connections")
        check("AI", "Assistant answers", answers, "traces", {"at": "answers"})
        if self.meter:
            check("AI", "AI cost and speed", lambda: ("bad", self.meter.trouble or self.meter.shut) if self.meter.trouble or self.meter.shut else ("ok", "Every call to a model is counted"), "traces")
        found, trouble = [], None
        if self.records.is_file():
            try:
                found = findings(self.records)
            except sqlite3.Error as error:
                trouble = str(error)
        return {
            "state": "bad" if trouble or any(c["state"] == "bad" for c in checks) else "warn" if any(c["state"] == "warn" for c in checks) else "ok",
            "checks": sorted(checks, key=lambda c: ORDER.index(c["area"])), "findings": found, "trouble": trouble, "checked": datetime.now().isoformat(timespec="seconds"),
        }
