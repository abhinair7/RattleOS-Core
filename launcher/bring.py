"""A file from another program, on its way into the records: read, shown, and added after a yes."""

import csv
import io
import re

from apps import business, edi
from apps.records import Refused

from . import sheets

KINDS = {"orders": "orders", "steps": "production", "purchases": "supply", "products": "stock", "customers": "customers", "suppliers": "supply", "machines": "production", "invoices": "invoices"}  # And the window that shows them.
SHOWN = 200


def read(engine, body):
    """What the engine makes of the file. A person may have said what it holds and what each column means."""
    given = {"csv": body["text"], "raw": True, **{k: body[k] for k in ("kind", "means", "dates") if body.get(k)}}
    return engine("intake", given)


def do(desk, body):
    from .bases import ask as engine
    what = body.get("do")
    if what == "open":  # An Excel file, which the page can't read itself.
        name, text, others = sheets.opened(body.get("file"))
        return {"name": name, "text": text, "others": others}
    if not isinstance(body.get("text"), str) or not body["text"].strip():
        raise ValueError("The file is empty.")
    if what == "edi":  # What companies and insurers send each other.
        return edi.any_(body["text"])
    seen = read(engine, body)
    raw = seen.pop("raw")
    if what == "faults":  # The rows that stay out, as they were, each with its reason: to put right in the other program or by hand.
        said = business.bring_in(desk.file, seen, False)
        out = io.StringIO()
        write = csv.writer(out, lineterminator="\n")
        safe = lambda v: "'" + v if v[:1] in ("=", "@") or re.match(r"[+-](?![\d\s().,-]*$)", v) else v  # noqa: E731  A sheet would run it as a formula.
        write.writerow([safe(c) for c in raw[0]] + ["What is wrong"])
        write.writerows([safe(c) for c in raw[w["row"] - 1]] + [w["why"]] for w in said["wrong"])
        return {"csv": out.getvalue()}
    shown = {k: seen[k] for k in ("kind", "lacks", "can", "columns", "total", "untold")} | {"window": KINDS.get(seen["kind"])}
    if not seen["kind"] or seen["lacks"]:
        return shown
    try:
        said = business.bring_in(desk.file, seen, False)
        if what == "add":
            # What is added is what the person saw. If the records changed since, they see it again first.
            if body.get("seen") != said["done"]:
                return {**shown, **said, "wrong": said["wrong"][:SHOWN], "out": len(said["wrong"]), "again": True}
            said = {**business.bring_in(desk.file, seen, True), "added": True}
    except Refused as error:
        return {**shown, "trouble": str(error)}
    return {**shown, **said, "wrong": said["wrong"][:SHOWN], "out": len(said["wrong"]), "gone": said["gone"][:SHOWN], "missing": len(said["gone"])}
