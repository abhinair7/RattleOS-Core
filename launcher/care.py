"""Look after the data without being asked: is every file still whole, is it still fresh, and does every copy still open?

A damaged file is found within a day, and a changed one within minutes. Records that are whole but no longer look like the company's
own are found in the same round, before the next copy is made (apps/clean.py). Nothing is repaired without a person, since a repair
puts back an earlier copy. The newest copy that still opens is found first, and what it would lose is listed.
"""

from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import statistics
import threading
import time

from apps import business, clean, store
from .workbench import replace

SOON, DAY, WEEK = 600, 86400, 7 * 86400
SHARE = 200  # A check that took a second is made again after 200 at the earliest, so checking takes at most half a percent of the time.
# When something was last written, for the parts of a company's records that come in by themselves.
RHYTHMS = (
    ("Orders", "orders", "SELECT day FROM orders ORDER BY id DESC LIMIT 60"),
    ("Invoices", "invoices", "SELECT day FROM invoices ORDER BY id DESC LIMIT 60"),
    ("Payments", "invoices", "SELECT paid FROM invoices WHERE paid IS NOT NULL ORDER BY paid DESC LIMIT 60"),
    ("Machine stops", "production", "SELECT began FROM stops ORDER BY began DESC LIMIT 60"),
)


def rhythm(times, now):
    """Is it quiet for longer than usual? Compares the wait since the newest entry with nine tenths of the earlier waits.

    Says nothing until there were eight waits. Three times the usual is late enough to be worth a look, not proof of a fault.
    """
    days = sorted({t.date() for t in times})
    if not days:
        return None
    since, waits = (now.date() - days[-1]).days, [(b - a).days for a, b in zip(days, days[1:])]
    if len(waits) < 8:
        return {"newest": days[-1].isoformat(), "days": since, "usual": None, "late": False}
    usual = max(1, statistics.quantiles(waits, n=10, method="inclusive")[8])
    return {"newest": days[-1].isoformat(), "days": since, "usual": round(usual, 1), "late": since > 3 * usual}


class Care:
    def __init__(self, home, records, bases):
        self.home, self.records, self.bases, self.file = Path(home), Path(records), bases, Path(home) / "care.json"
        self.lock, self.busy = threading.Lock(), threading.Lock()
        try:
            self.held = json.loads(self.file.read_text())
        except (OSError, ValueError):
            self.held = {}

    def stores(self):
        """Every file that holds data, as [id, name, file, if it has copies]."""
        out = [("company", "Company records", self.records, True), ("staff", "People and pay", self.home / "staff" / "staff.sqlite", True), ("heads", "What people told Mello", self.home / "heads.sqlite", True), ("documents", "Documents", self.home / "documents.sqlite", False), ("traces", "AI answers", self.home / "traces.sqlite", False), ("prompts", "Prompt tests", self.home / "prompts.sqlite", False)]
        names = {b["id"]: b["name"] for b in self.bases.view()["bases"]}
        # One that lives on a server is checked whenever a backup of it is made. Its file here only says where it is.
        out += [(f"base:{f.parent.name}", names.get(f.parent.name, f.parent.name), f, True) for f in sorted(self.bases.folder.glob("[!.]*/data.sqlite")) if not self.bases.away(f)]
        return [s for s in out if s[2].is_file()]

    @staticmethod
    def stamp(file):
        """Changes when the file or its write-ahead log does."""
        return max(p.stat().st_mtime for p in (file, file.with_name(file.name + "-wal")) if p.exists())

    def keep(self):
        while True:
            try:
                self.round()
            except Exception as error:  # Care goes on, whatever one round ran into.
                self.trouble = str(error)
            time.sleep(60)

    def round(self, everything=False):
        """Check what is due: a file that changed or wasn't looked at for a day, and one copy that wasn't opened for a week."""
        with self.busy:
            now = time.time()
            for ident, _, file, copied in self.stores():
                if ident == "heads" and ((made := store.backups(file)[:1]) == [] or now - datetime.fromisoformat(made[0]["at"]).timestamp() > DAY):
                    store.due(file)
                seen = self.held.get(ident, {})
                if ident == "heads" and seen.get("against") != str(store.folder(file)):  # Before, it was compared with a copy of the records.
                    seen = {}
                    self.held[ident] = {"against": str(store.folder(file))}
                passed = now - seen.get("checked", 0)
                if everything or passed > DAY or (passed > max(SOON, SHARE * seen.get("seconds", 0)) and seen.get("stamp") != self.stamp(file)):
                    self.check(ident, file, copied)
                if not copied:
                    continue
                opened = self.held.get(ident, {}).get("copies", {})
                names = [c["name"] for c in store.backups(file)]
                due = [n for n in names if everything or now - opened.get(n, {}).get("checked", 0) > WEEK]
                fresh = [n for n in due if n not in opened]
                for name in due if everything else fresh or due[:1]:
                    self.open_copy(ident, file, name)
                self.note(ident, copies={n: c for n, c in self.held.get(ident, {}).get("copies", {}).items() if n in names})

    def note(self, ident, **more):
        with self.lock:
            self.held[ident] = {**self.held.get(ident, {}), **more}
            replace(self.file, self.held)

    def check(self, ident, file, copied):
        began, stamp, odd = time.perf_counter(), self.stamp(file), []
        try:
            counts, trouble = store.verify(file), None
            odd = clean.judge(store.folder(file), file) if copied else []  # The others have no copies of their own to be compared with.
        except (store.Damaged, sqlite3.Error, OSError) as error:
            counts, trouble = {}, str(error)
        self.note(ident, checked=time.time(), seconds=time.perf_counter() - began, stamp=stamp, trouble=trouble, odd=odd, **({} if trouble else {"rows": sum(counts.values()), "whole": time.time()}))

    def open_copy(self, ident, file, name):
        try:
            store.verify(store.folder(file) / name)
            trouble = None
        except (store.Damaged, sqlite3.Error, OSError) as error:
            trouble = str(error)
        self.note(ident, copies={**self.held.get(ident, {}).get("copies", {}), name: {"checked": time.time(), "trouble": trouble}})

    def view(self):
        out, now = [], datetime.now()
        for ident, name, file, copied in self.stores():
            seen, copies = self.held.get(ident, {}), store.backups(file) if copied else []
            opened = seen.get("copies", {})
            out.append({
                "id": ident, "name": name, "size": file.stat().st_size, "changed": self.stamp(file), "checked": seen.get("checked"), "rows": seen.get("rows"), "trouble": seen.get("trouble"), "odd": seen.get("odd") or [], "clean": next((c["at"] for c in copies if c["clean"]), None), "whole": seen.get("whole"),
                "copied": copied, "copies": len(copies), "newest": copies[0]["at"] if copies else None, "opened": sum(c["name"] in opened and not opened[c["name"]]["trouble"] for c in copies),
                "broken": [c["name"] for c in copies if opened.get(c["name"], {}).get("trouble")],
            })
        return {"stores": out, "rhythms": self.rhythms(now)}

    def rhythms(self, now):
        out = []
        if self.records.is_file():
            try:
                with closing(store.reading(self.records, 5)) as db:
                    for name, app, text in RHYTHMS:
                        said = rhythm([datetime.fromisoformat(t) for t, in db.execute(text)], now)
                        if said:
                            out.append({"name": name, "app": app, **said})
            except (sqlite3.Error, ValueError):
                pass  # The check of the whole file says what is wrong with it.
        for file in (f for f in sorted(self.bases.folder.glob("[!.]*/data.sqlite")) if not self.bases.away(f)):
            try:
                with closing(store.reading(file, 5)) as db:
                    said = rhythm([datetime.fromisoformat(t[:10]) for t, in db.execute("SELECT at FROM changes ORDER BY id DESC LIMIT 400")], now)
            except (sqlite3.Error, ValueError):
                continue
            if said and said["usual"]:
                out.append({"name": next((s[1] for s in self.stores() if s[2] == file), file.parent.name), "app": "bases", **said})
        return out

    def do(self, body):
        what = body.get("do")
        if what == "check":
            self.round(everything=True)
            return self.view()
        ident, _, file, copied = next((s for s in self.stores() if s[0] == body.get("id")), (None, None, None, False))
        if not copied:
            raise ValueError("That has no copies to go back to.")
        if what == "plan":
            return self.plan(file)
        if what == "repair":
            plan = self.plan(file)
            if not plan["copy"] or plan["copy"] != body.get("copy"):
                raise ValueError("The copies changed. Look at the repair again.")
            said = self.bases.go_back(file, plan["copy"]) if ident.startswith("base:") else business.restore(file, plan["copy"])
            self.check(ident, file, copied)
            return {**self.view(), "kept": said["kept"], "closed": said.get("closed", False)}
        raise ValueError("Unknown action")

    @staticmethod
    def plan(file):
        """The newest copy that opens now, and the changes that were made after it, as far as they can still be read."""
        for copy in store.backups(file):
            place = store.folder(file) / copy["name"]
            try:
                store.verify(place)
                with closing(store.reading(place)) as db:
                    last = db.execute("SELECT coalesce(max(id),0) FROM changes").fetchone()[0]
            except (store.Damaged, sqlite3.Error, OSError):
                continue
            try:
                with closing(store.reading(file, 5)) as db:
                    lost = [{"at": at, "who": who, "result": result} for at, who, result in db.execute("SELECT at, who, result FROM changes WHERE id>? ORDER BY id", (last,))]
            except sqlite3.Error:
                lost = None
            return {"copy": copy["name"], "at": copy["at"], "lost": lost}
        return {"copy": None, "at": None, "lost": None}
