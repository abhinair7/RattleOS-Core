"""Supply chain: what to order, when each delivery will really come, and what waits for it.

The records are in `apps/supply.py` and the sums in `engine/src/supply.rs`. This only brings the two together, and keeps the last
answer until a record changes. Nothing is ordered here: a person writes a purchase order down, or an AI that the gate allows.
"""

from contextlib import closing
from datetime import date
import hashlib
import json
import subprocess
import threading

from apps import business, recall, store, supply
from .bases import ENGINE


class Supply:
    def __init__(self, file):
        self.file, self.key, self.said, self.lock = file, None, None, threading.Lock()

    def view(self):
        with closing(business.connect(self.file)) as db:
            given = supply.everything(db)
            given["orders"] = [{"order": o["order"], "total": o["total"], "jobs": sorted({job["work_order"] for wait in o["waits"] for job in wait["coming"]})} for o in business.pegged(db) if o["waits"]]
        asked = json.dumps(given)
        key = hashlib.sha256(asked.encode()).digest()
        with self.lock:
            if key != self.key:
                done = subprocess.run([str(ENGINE), "supply"], input=asked, capture_output=True, text=True, timeout=120)
                said = json.loads(done.stdout or '{"error": "The engine gave no answer."}')
                if "error" in said:
                    raise ValueError(said["error"])
                self.key, self.said = key, said
            return self.said

    def recall(self, body):
        """What came of a material, or who has something from one delivery or batch."""
        with closing(business.connect(self.file)) as db:
            if "came" in body:
                return {"came": recall.deliveries(db, body["came"])}
            return recall.trace(db, batch=body.get("batch", ""), delivery=body.get("delivery"))

    def example(self, body=None):
        """Suppliers and two years of buying for a made-up company that was set up before RattleOS kept any."""
        with closing(business.connect(self.file)) as db:
            if not business.company(db)["sample"] or db.execute("SELECT (SELECT count(*) FROM materials) + (SELECT count(*) FROM suppliers)").fetchone()[0]:
                raise ValueError("Example records only go into the example company, and only while it has no suppliers.")
            db.execute("BEGIN IMMEDIATE")
            try:
                supply.invent(db, date.today())
                recall.invent(db, date.today())
                store.note(db, "person", "example_supply", {}, "Added made-up suppliers and two years of buying.")
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        return {"done": "Added seven made-up suppliers and two years of buying."}
