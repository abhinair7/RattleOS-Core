"""Questions that the company's own records answer, without any AI model. The reading and the sums are in engine/src/ask.rs.

A person asks this in the search field. It isn't a tool for an AI: one question can touch every kind of record, and an AI is allowed
or refused each kind by itself."""

from contextlib import closing
from datetime import datetime
import json
import re
import subprocess

from .figures import ENGINE
from .records import Refused, rows, text


def gather(db):
    """What the records say, as they are for whoever asks: on a veiled connection these are the veiled rows."""
    from . import business  # Machines and their state are defined there.
    table = lambda name, columns: rows(db, f"SELECT {columns} FROM {name}")  # noqa: E731
    return {
        "customers": table("customers", "id,name,contact,email,phone"), "products": table("products", "id,sku,name,price,stock,reorder,counted"), "orders": table("orders", "id,customer,day,status,shipped,due,reference"),
        "lines": table("lines", "id,sale,product,quantity,price"), "invoices": table("invoices", "id,sale,day,due,tax,total,paid"), "machines": business.OPERATIONS["machines"][0](db), "jobs": table("jobs", "id,product,machine,quantity,good,scrap,due,finished"),
        "stops": table("stops", "id,machine,reason,began,ended"), "made": table("made", "id,product,day,good,scrap"), "suppliers": table("suppliers", "id,name,contact,email,phone"), "materials": table("materials", "id,code,name,unit,cost,stock,reorder,counted"),
        "offers": table("offers", "supplier,material,price,days,least,pack"), "recipes": table("recipes", "product,material,quantity"), "purchases": table("purchases", "id,supplier,day,status"), "purchase_lines": table("purchase_lines", "id,purchase,material,quantity,price,due"),
        "receipts": rows(db, "SELECT line, sum(good) good, sum(bad) bad, max(day) last FROM receipts GROUP BY line"),
        "decisions": business.OPERATIONS["decisions"][0](db), "steps": rows(db, "SELECT id, product, place, name, machine, each FROM steps WHERE gone=''"),
        "faults": rows(db, "SELECT f.id, f.kind, f.product, f.day, f.pieces, f.outcome, r.machine FROM faults f LEFT JOIN runs r ON r.id=f.run"),
        "currency": (db.execute("SELECT currency FROM company").fetchone() or ["USD"])[0], "now": datetime.now().isoformat(timespec="minutes"),
    }


def ask(db, question):
    """The answer, how it was found, and the records behind it. No answer says which words the records don't know."""
    return read(gather(db), question)


def read(records, question):
    """The same for records that were gathered already, so that many questions need them read only once."""
    given = dict(records, question=text(question, "Question", 1000))
    done = subprocess.run([str(ENGINE), "ask"], input=json.dumps(given), capture_output=True, text=True, timeout=20)
    said = json.loads(done.stdout or "{}")
    if "answers" not in said:
        raise Refused(said.get("error") or "The question couldn't be read.")
    return said


QUESTION = re.compile(r"(who|whom|whose|what|which|when|where|why|how|is|are|was|were|do|does|did|has|have|can|may|must|should)\b|.*\?$", re.I)


def everywhere(file, near, question, tables=lambda text: []):
    """What the records and the documents say. The question picks the way: the records answer if they know every word of it, then the
    tables that people made, the documents show the places that come closest, and if none has anything, that is said. `near` finds those
    places, and `tables` asks the tables."""
    from . import business
    if not isinstance(question, str) or not question.strip() or len(question) > 1000:
        raise ValueError("Ask a question of at most 1,000 characters.")
    question = " ".join(question.split())
    with closing(business.connect(file)) as db:
        said = ask(db, question)
    places = near(question) if " " in question else []
    if not any(a["of"] or a["value"] is not None for a in said["answers"]):  # Nothing of the kind was entered here. A table of their own may hold it.
        said["answers"] = tables(question) or said["answers"]
    if said["answers"]:  # Then the documents only add what has all of the question, and two words are too few to tell.
        places = [p for p in places if not p["missing"] and p["of"] > 2]
    return {"text": question, "records": said["answers"], "read": said.get("read", []), "unknown": said["missed"], "documents": places, "question": bool(QUESTION.match(question))}
