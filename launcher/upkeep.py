"""Maintenance: what the stops say about each machine and each kind of breakdown. The sums are in engine/src/upkeep.rs, without a model.

Hours are hours in which a machine could run: the shifts, without the time that it stood. A stop such as "Setup" or "Waiting for material"
is no breakdown. The first guess goes by the words, and a person can change it."""

from contextlib import closing
from datetime import datetime
import json
import re

from apps import business, making
from apps.records import rows
from .workbench import replace

NO_FAULT = re.compile(r"set.?up|tool change|change.?over|waiting|material|no (order|work)|clean|maintenance|service|planned|\bbreak\b|lunch|shift|staff|operator|training|inspection|holiday", re.I)
WEEKS = 104  # How far back it looks.


class Upkeep:
    def __init__(self, file, engine):
        self.file, self.engine, self.beside = file, engine, file.with_name("upkeep.json")

    def held(self):
        """What a person said: which stops are breakdowns, and what a change in time and a breakdown cost."""
        try:
            said = json.loads(self.beside.read_text())
            return {"counts": dict(said["counts"]), "costs": dict(said["costs"])}
        except (OSError, ValueError, KeyError, TypeError):
            return {"counts": {}, "costs": {}}

    def view(self):
        now, held = datetime.now().replace(microsecond=0), self.held()
        with closing(business.connect(self.file)) as db:
            names = {m["id"]: m["name"] for m in rows(db, "SELECT id, name FROM machines ORDER BY id")}
            stops = [{**s, "began": datetime.fromisoformat(s["began"]), "ended": datetime.fromisoformat(s["ended"]) if s["ended"] else now} for s in rows(db, "SELECT machine, reason, began, ended FROM stops ORDER BY began")]
            stops = [s for s in stops if (now - s["began"]).days < 7 * WEEKS and s["began"] <= now]
            if not stops:
                return {"machines": [], "kinds": [], "since": None, "shifts": True}
            first = stops[0]["began"]
            stretches = making.open_hours(db, first, now)
        shifts, stretches = stretches is not None, stretches or [(first, now)]

        def worked(a, b):
            """Hours between two moments in which the company works."""
            return sum(max(0.0, (min(b, t) - max(a, f)).total_seconds()) for f, t in stretches) / 3600

        for s in stops:
            s["lost"], s["fault"] = worked(s["began"], s["ended"]), held["counts"].get(s["reason"], not NO_FAULT.search(s["reason"]))
        ran, kinds = {}, {}
        for ident in names:
            stood = 0.0
            for s in (s for s in stops if s["machine"] == ident):
                s["at"] = max(0.0, worked(first, s["began"]) - stood)
                stood += s["lost"]
            ran[ident] = max(0.0, worked(first, now) - stood)
        for s in stops:
            kinds.setdefault(s["reason"], []).append(s)
        faults = {reason: some for reason, some in kinds.items() if some[0]["fault"]}
        of = lambda some: {ident: [min(s["at"], ran[ident]) for s in some if s["machine"] == ident] for ident in {s["machine"] for s in some}}
        costs = lambda reason: held["costs"].get(reason) or [1, 1]
        said = self.engine("upkeep", {
            "parts": [{"id": r, "planned": costs(r)[0], "broken": costs(r)[1], "places": [{"hours": ran[i], "changes": [[a, True] for a in at]} for i, at in sorted(of(some).items())]} for r, some in faults.items()],
            "stops": [{"id": r, "machines": [{"hours": ran[i], "at": at} for i, at in sorted(of(some).items())]} for r, some in faults.items()],
            "machines": [{"id": i, "hours": ran[i] + sum(s["lost"] for some in faults.values() for s in some if s["machine"] == i), "down": sum(s["lost"] for some in faults.values() for s in some if s["machine"] == i),
                          "fell": sum(s["machine"] == i for some in faults.values() for s in some)} for i in names],
            "spares": []})
        parts, more = {p["id"]: p for p in said["parts"]}, {s["id"]: s["more"] for s in said["stops"]}
        out = []
        for reason, some in kinds.items():
            p, priced = parts.get(reason, {}), reason in held["costs"]
            out.append({"reason": reason, "fault": some[0]["fault"], "times": len(some), "lost": sum(s["lost"] for s in some), "on": sorted({names[s["machine"]] for s in some}), "last": some[-1]["began"].isoformat(timespec="minutes"),
                        "state": p.get("state"), "half": p.get("half"), "more": more.get(reason, False), "costs": held["costs"].get(reason), "change": p.get("change") if priced else None})
        return {"machines": [{**m, "name": names[m["id"]], "times": sum(s["machine"] == m["id"] and s["fault"] for s in stops), "stands": next((s["reason"] for s in reversed(stops) if s["machine"] == m["id"] and s["ended"] == now), "")} for m in said["machines"]],
                "kinds": sorted(out, key=lambda k: (not k["fault"], -k["lost"])), "since": first.date().isoformat(), "shifts": shifts}

    def do(self, body):
        number = lambda k, most=1e9: float(body[k]) if isinstance(body.get(k), (int, float)) and not isinstance(body[k], bool) and 0 <= body[k] <= most else self.wrong()
        if "needed" in body:  # How many of a spare to keep.
            if number("wait") <= 0 or number("days") <= 0:
                self.wrong()
            return self.engine("upkeep", {"parts": [], "stops": [], "machines": [], "spares": [{"id": "it", "needed": number("needed", 10_000), "days": number("days", 36_500), "wait": number("wait", 3650), "price": number("price"), "hold": .2, "down": number("down")}]}, "spare")["spares"][0]
        with closing(business.connect(self.file)) as db:
            if not db.execute("SELECT 1 FROM stops WHERE reason=?", (body.get("reason"),)).fetchone():
                raise ValueError("No stop has that reason.")
        held = self.held()
        if type(body.get("fault")) is bool:
            held["counts"][body["reason"]] = body["fault"]
        else:
            held["costs"][body["reason"]] = [number("planned"), number("broken")]
        replace(self.beside, held)
        return self.view()

    @staticmethod
    def wrong():
        raise ValueError("A number is missing or too large.")
