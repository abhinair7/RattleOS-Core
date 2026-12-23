"""Compare two paths on the same desktop. Run from the checkout with python3 ci/keystrokes.py."""
import atexit
from pathlib import Path
from statistics import median
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps import business
from launcher import gateway
from launcher.desk import Desk
from launcher.policy import Policy

# Task, record, offer, direct operation, additional form fields, old operators.
# C combines pointing and a click. T expands to one K per character.
TASKS = [
    ("Ship order", "order", 1, "Ship it", "ship_order", {}, "MCC"),
    ("Cancel order", "order", 2, "Cancel it", "cancel_order", {}, "MCC"),
    ("Issue invoice", "order", 3, "Invoice it", "create_invoice", {}, "MCC"),
    ("Record payment", "invoice", 1, "It was paid", "mark_paid", {}, "MCC"),
    ("Keep customer local", "customer", 1, "Keep it on this computer", "keep_here", {"stays": True}, "MCC"),
    ("Change phone", "customer", 1, "Change the phone", "update_customer", {"phone": "5550100"}, "MCCCHMTK"),
    ("Change email", "customer", 1, "Change the email", "update_customer", {"email": "a@example.org"}, "MCCCHMTK"),
    ("Count stock", "product", 1, "Count it", "set_stock", {"stock": 17}, "MCCHMKKTK"),
    ("Log machine stop", "machine", 1, "It stopped", "stop_machine", {"reason": "belt"}, "MCHMTK"),
    ("Log restart", "machine", 1, "It’s running", "restart_machine", {}, "MC"),
]


def run(desk, point):
    desk.start({"name": "Test works"})
    def seed(operation, **args):
        business.run(desk.file, operation, args)
    seed("add_customer", name="Test buyer")
    seed("add_product", name="Pin", price="2", stock=20)
    seed("add_machine", name="Mill")
    for _ in range(4):
        seed("create_order", customer=1, lines=[{"product": 1, "quantity": 1}])
    seed("create_invoice", order=4)
    rows = []
    for task, kind, ident, way, op, extra, old in TASKS:
        answer = str(next(iter(extra.values()))) if "T" in old else ""
        actions = ("MCC" + ("HMTK" if answer else "")) if point else old
        on = {"kind": kind, "id": ident}
        args = {kind: ident, **extra}
        if op == "set_stock":
            args = {"product": "Pin", "stock": answer}
        if op == "update_customer":
            c = business.run(desk.file, "customers", {})[0]
            args = {"customer": c["name"], **{k: c[k] for k in ("contact", "phone", "email")}, **extra}
        def post(route, **body):
            return desk.post("/api/desk/" + route, body)
        start = time.perf_counter()
        if point:
            if way not in post("point", on=on)["ways"]:
                raise ValueError(task)
            shown = post("point", on=dict(on, way=way))
            if answer:
                shown = post("point", on=on, into=shown["into"], text=answer)
        else:
            shown = post("do", changes=[dict(name=op, arguments=args)])
        change, = shown["changes"]
        if change["name"] != op:
            raise ValueError(task)
        if change["final"]:
            actions += "MC"
        post("confirm", id=shown["id"], yes=True)
        state = desk.get("/api/desk")
        elapsed = time.perf_counter() - start
        record = next(r for r in state[kind + "s"] if r["id"] == ident)
        checks = {"ship_order": {"status": "shipped"}, "cancel_order": {"status": "cancelled"},
                  "create_invoice": {"invoice": 2}, "mark_paid": {"status": "paid"},
                  "stop_machine": {"stopped": "belt"}, "restart_machine": {"stopped": ""},
                  "keep_here": {}}
        if (any(record[k] != v for k, v in checks.get(op, extra).items())
                or op == "keep_here" and ident not in state["kept"]["customer"]):
            raise ValueError((task, record))
        rows.append((actions.replace("T", "K" * len(answer)), elapsed))
    return rows


def main():
    samples = [[], []]
    with tempfile.TemporaryDirectory() as folder, patch.object(gateway, "PROFILES", Path(folder) / "profiles"):
        for i in range(7):
            for route in (i % 2, 1 - i % 2):
                desk = Desk(Path(folder) / f"{i}-{route}", Policy(True), list, None)
                try:
                    samples[route].append(run(desk, route))
                finally:
                    desk.close()
                    atexit.unregister(desk.close)
    print("""# Ten desktop tasks

These are predictions for practiced users, not times taken from people.
Run `python3 ci/keystrokes.py` with the local policy host built.
Old uses the ordinary record buttons and forms. New right-clicks the same visible
record and picks an offer. Both paths exist in this version. Start with a hand
on the mouse, the record in view and contact fields initially empty.

Card, Moran and Newell's Keystroke-Level Model with these assumed seconds per
operator: M prepare 1.35, C point and click 1.10 + 0.20, H switch hands 0.40,
K type a character or Enter 0.20. One M per goal, value and final approval.
Forms assume focus on the first field and Enter to submit. Contact edits click
the field. Stock uses two keys to select the previous count. Machine rows already have action buttons. The invoice needs a yes.
Both totals include R, the median of seven local service runs per path, alternating
which went first. Each run uses a fresh synthetic company. R covers preparation
(including offers and any follow-up), confirmation and state refresh, without
HTTP, rendering, incidental typing previews or network time.

| Task | Old actions | New actions | Old R ms | New R ms | Old predicted s | New predicted s |
|---|---|---|---:|---:|---:|---:|""")
    for i, (name, *_) in enumerate(TASKS):
        actions, waits, totals = [], [], []
        for runs in samples:
            a = runs[0][i][0]
            r = median(run[i][1] for run in runs)
            actions.append(a)
            waits.append(f"{r*1000:.2f}")
            totals.append(f"{r + sum(dict(M=1.35, C=1.30, H=.40, K=.20)[c] for c in a):.2f}")
        print("| " + " | ".join([name, *actions, *waits, *totals]) + " |")
    print("""
The script checks the requested operation and saved values. It cannot measure
human mistakes or establish a usability win. Keep both routes available pending
a user test. Small differences in service time can change sign between runs.""")


if __name__ == "__main__":
    main()
