"""What the Rattle kernel decided, with the numbers it decided on, so that anyone can ask it the same question again.

Each line of the journal holds the exact arguments of its call to the kernel. Asking again must give the same answer, and the
proof checker compares that answer with the specification. The proofs cover the rule. That the numbers describe the world
rightly, such as who called, is the work of the gate around it, which is tested and not proven.
"""

from contextlib import closing
import json
import sqlite3
import time

from apps import business
from infra.stdio_gate import CHECKER, LIMIT, chain, check_antt
from .connections import APPS
from .proofs import MEANS

# The tools that touch what a window shows.
WINDOWS = {
    "overview": ("summary",),
    "customers": ("customers", "add_customer", "update_customer"),
    "orders": ("orders", "create_order", "ship_order", "cancel_order"),
    "stock": ("products", "add_product", "set_stock", "set_reorder"),
    "invoices": ("invoices", "create_invoice", "mark_paid"),
    "supply": ("suppliers", "materials", "purchases", "planning", "add_supplier", "add_material", "count_material", "set_level", "set_offer", "set_recipe", "create_purchase", "receive", "cancel_purchase", "set_planning", "trace_delivery"),
    "reports": ("decisions", "follow_figure", "write_decision", "check_decision"),
    "memory": ("facts", "remember", "correct_fact", "forget"),
    "production": ("machines", "work_orders", "stops", "add_machine", "stop_machine", "restart_machine", "create_work_order", "report_output", "steps", "runs", "shifts", "set_step", "remove_step", "start_step", "finish_step", "set_hours", "remove_hours", "closed", "set_closed", "remove_closed", "set_rate"),
    "planning": ("work_orders", "steps", "runs", "shifts", "closed", "machines", "create_work_order", "start_step", "finish_step"),
    "quality": ("faults", "measures", "note_fault", "add_measure", "note_measure", "renew_measure"),
}
# Each part of the rule, as [what must be true, how the arguments show it, what to say when it isn't].
PARTS = (
    ("It comes from an app, not from the system itself", lambda a: a[0] == 3, "The system itself asked, and only apps may."),
    ("This app was let in to the connection", lambda a: a[1] == a[2], "This app was never let in to the connection."),
    ("The tool is one that a person looked at", lambda a: a[3] == 1, "No person ever looked at this tool."),
    ("Its permission is still valid", lambda a: a[4] == 1, "Its permission had run out."),
    ("It is allowed, by a setting or by a person", lambda a: a[5] == 1, "Neither a setting nor a person allowed it."),
    ("It isn't empty, and fits the size limit", lambda a: 0 < a[6] <= a[7], "It was empty, or larger than the limit."),
)
WHY = {
    "stopped": "A person had stopped all AI.", "pace": "The kernel allowed it, and the gate stopped it for coming too fast.", "app": "This app isn't allowed to use this connection.", "expired": "The key of the connection had run out.",
    "unsure": "An earlier call of this kind got no answer, and nobody had said yet if it happened.",
    "steered": "The conversation held text from outside, so each change needs a person.", "mixed": "The conversation held company records and text from outside, so sending needs a person.",
    "private": "This app's data has to stay on this computer.", "tool": "The connection has no such tool, or it changed since a person looked at it.", "permission": "Nobody allowed this call.",
}


class Kernel:
    def __init__(self, desk):
        self.desk, self.seen = desk, None

    def whole(self):
        """Follow the journal from its first decision to its last. Each carries the fingerprint of the one before, so one that was
        changed, added in between or taken out shows. Someone who can write the file could also build the whole chain anew."""
        journal = self.desk.profile / "audit.sqlite"
        if not journal.is_file():
            return {"decisions": 0, "before": 0, "broken": None}
        files = [p.stat() for p in (journal, journal.with_name(journal.name + "-wal")) if p.exists()]
        now = [(f.st_ino, f.st_size, f.st_mtime_ns, f.st_ctime_ns) for f in files]
        if not self.seen or self.seen[0] != now:  # An older row may have changed as well as a new one.
            self.seen = now, self.follow(journal)
        return self.seen[1]

    @staticmethod
    def follow(journal):
        with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            if "link" not in {row[1] for row in db.execute("PRAGMA table_info(gateway_calls)")}:
                return {"decisions": 0, "before": db.execute("SELECT count(*) FROM gateway_calls").fetchone()[0], "broken": None}
            db.execute("BEGIN")  # Everything below looks at the same moment.
            counted = (db.execute("SELECT value FROM counters WHERE domain='decisions'").fetchone() or [0])[0]
            last, number, before, broken = None, 0, 0, None
            for started, link, *row in db.execute("SELECT started, link, uid, started, server, tool, source, admitted, app, run, facts FROM gateway_calls ORDER BY rowid"):
                if link is None and not number:  # From before decisions were linked.
                    before += 1
                    continue
                if link != chain(last, *row):
                    broken = {"at": started, "why": "This decision, or the one before it, was changed or taken out."}
                    break
                last, number = link, number + 1
            if not broken and number != counted:
                broken = {"at": None, "why": f"{counted - number:,} decisions are missing at the end." if counted > number else "The count of decisions was changed."}
            return {"decisions": number, "before": before, "broken": broken}

    @staticmethod
    def stamp(journal):
        """Changes with each decision, which the journal's log gets first."""
        return max(p.stat().st_mtime_ns for p in (journal, journal.with_name(journal.name + "-wal")) if p.exists() or p == journal)

    def rows(self, where="1", values=(), limit=60):
        journal = self.desk.profile / "audit.sqlite"
        if not journal.is_file():
            return []
        with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            has = {row[1] for row in db.execute("PRAGMA table_info(gateway_calls)")}
            if not has:
                return []
            facts, app = "c.facts" if "facts" in has else "NULL", "c.app" if "app" in has else "NULL"
            return db.execute(f"""SELECT c.uid, c.started, c.server, c.tool, c.admitted, i.phase, {app}, {facts} FROM gateway_calls AS c
                JOIN intents AS i ON c.uid=i.id WHERE {where} ORDER BY c.rowid DESC LIMIT ?""", (*values, limit)).fetchall()

    def line(self, row):
        uid, when, server, tool, admitted, phase, app, facts = row
        names = {n: a for a, n in APPS.items()}
        label = business.OPERATIONS[tool][2] if server == "business" and tool in business.OPERATIONS else tool if server == "business" else f"{self.desk.named(server)}: {tool}"
        held = json.loads(facts) if facts else {}
        return {"id": uid, "when": when, "app": names.get(app), "label": label, "outcome": "blocked" if not admitted else "done" if phase == 3 else "failed" if phase in (4, 5) else "unsure" if phase == 6 else "running",
                "why": None if admitted else WHY.get(held.get("why")), "exact": bool(facts)}

    def view(self, body):
        """For one window: what AI may do with its records, and what the kernel decided about that. Without a window, everything."""
        window = body.get("window")
        tools = WINDOWS.get(window, ())
        if window in WINDOWS:
            rows = self.rows(f"c.server='business' AND c.tool IN ({','.join('?' * len(tools))})", tools, 12)
        elif window in APPS:
            rows = self.rows("c.app=?", (APPS[window],), 12)
        else:
            rows = self.rows()
        began = time.perf_counter()
        may = [p for p in self.desk.permissions() if p["name"] in tools] if tools else []
        return {"may": may, "asked": (time.perf_counter() - began) * 1000 if tools else None, "recent": [self.line(r) for r in rows], "stopped": self.desk.halted(), "counts": self.counts(tools) if not window or tools else None,
                "engine": self.desk.policy.mode, "projection": self.desk.policy.projection, "checker": CHECKER.is_file()}

    def counts(self, tools):
        week = int((time.time() - 7 * 86400) * 1000)
        where, values = ("c.started>? AND c.server='business' AND c.tool IN (%s)" % ",".join("?" * len(tools)), (week, *tools)) if tools else ("c.started>?", (week,))
        rows = self.rows(where, values, 100000)
        return {"allowed": sum(r[4] == 1 for r in rows), "refused": sum(r[4] != 1 for r in rows)}

    def judge(self, args, flow=None):
        """Ask the running kernel, and compare its answer with the specification."""
        began = time.perf_counter()
        with self.desk.policy.port() as port:
            ready = time.perf_counter()
            release = port.call("release_data", *flow) if flow else None
            said = port.call("sys_mcp_call", *args)
            took = (time.perf_counter() - ready) * 1e6
        checked = None
        if CHECKER.is_file():
            if flow:
                check_antt(flow, release, "release_data")
            check_antt(args, said)
            checked = (time.perf_counter() - began) * 1000 - took / 1000
        return {"said": said, "released": release, "micros": took, "checked": checked, "parts": [{"what": what, "held": holds(args), "else": otherwise} for what, holds, otherwise in PARTS]}

    def again(self, body):
        """Put a decision to the kernel again, with the same numbers."""
        rows = self.rows("c.uid=?", (body.get("id"),), 1)
        if not rows:
            raise ValueError("That decision isn't in the journal.")
        line, facts = self.line(rows[0]), rows[0][7]
        if not facts:
            return {**line, "parts": None}
        held = json.loads(facts)
        now = self.judge(held["call"], held["flow"])
        now["same"] = now["said"] == held["said"] and now["released"] == held["released"]
        return {**line, **now, "call": held["call"], "flow": held["flow"], "theorem": "authorized_queue", "means": MEANS["authorized_queue"], "rule": self.desk.policy.rule()}

    def ask(self, body):
        """What would it say? Every part of the question can be changed. Nothing is called, whatever the answer."""
        on = lambda name: int(body.get(name) is not False)
        size = body.get("size", 512)
        if type(size) is not int or not 0 <= size <= 2**40:
            raise ValueError("Enter a size in bytes.")
        flow = (int(body.get("private") is True), int(body.get("remote") is True), int(body.get("consent") is True))
        with self.desk.policy.port() as port:
            released = port.call("release_data", *flow)
        args = (3 if on("caller") else 0, 1, 1 if on("app") else 2, on("tool"), on("valid"), on("approved") & released, size, LIMIT)
        return {**self.judge(args, flow), "call": args, "flow": flow, "limit": LIMIT}
