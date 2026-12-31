"""Production, Planning and Quality: what to run next, whether a date can be promised, where the time goes, and what goes wrong.

The records are in `apps/making.py`, and the sums in the engine: `schedule.rs`, `shop.rs` and `quality.rs`. This only brings the two
together, and keeps the last answer until a record changes. No model is asked, and nothing here controls a machine.
"""

from contextlib import closing
from datetime import date, datetime, time, timedelta
import hashlib
import json
import subprocess
import threading

from apps import business, making, store
from apps.records import day, find, rows, whole
from .bases import ENGINE

AHEAD = 180  # Days of working hours that a plan can use.
PAST = 180  # Days of runs that say how long work takes.
SPAN = 28  # Days over which time and faults are counted.
WEEKS = 13  # Weeks in which causes are looked for. A machine that went wrong a month ago still shows.


class Making:
    def __init__(self, file, supply_):
        self.file, self.supply, self.kept, self.lock = file, supply_, {}, threading.Lock()

    def engine(self, name, given, slot=None):
        """The engine's answer. The same question gets the answer that was worked out before."""
        asked = json.dumps(given, sort_keys=True)
        key = hashlib.sha256(asked.encode()).digest()
        with self.lock:
            held = self.kept.get(slot or name)
            if not held or held[0] != key:
                done = subprocess.run([str(ENGINE), name], input=asked, capture_output=True, text=True, timeout=120)
                said = json.loads(done.stdout or '{"error": "The engine gave no answer."}')
                if "error" in said:
                    raise ValueError(said["error"])
                held = self.kept[slot or name] = (key, said)
            return json.loads(json.dumps(held[1]))

    def example(self):
        """Steps and half a year of runs for a made-up company that was set up before Rattle OS kept any."""
        with closing(business.connect(self.file)) as db:
            jobs = [tuple(r) for r in db.execute("SELECT j.id, j.product, j.machine, j.good FROM jobs j WHERE j.id<8 AND j.finished IS NULL ORDER BY j.id")]
            if not business.company(db)["sample"] or db.execute("SELECT (SELECT count(*) FROM steps) + (SELECT count(*) FROM shifts)").fetchone()[0]:
                raise ValueError("Example records only go into the example company, and only while it has no steps.")
            if jobs != making.NOW or db.execute("SELECT count(*) FROM products").fetchone()[0] < len(making.ROUTES):
                raise ValueError("This example company has changed since it was set up, so they no longer fit it. Set up a new example company to see them.")
            db.execute("BEGIN IMMEDIATE")
            try:
                making.invent(db, date.today(), False)
                store.note(db, "person", "example_making", {}, "Added made-up steps and half a year of runs.")
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        return {"done": "Added how twelve products are made, and half a year of runs."}

    # Planning

    def waiting(self):
        """For each work order the materials that it lacks: when they will likely come, or that nobody ordered them."""
        try:
            said = self.supply.view()
        except (ValueError, OSError, subprocess.TimeoutExpired):  # The plan is still worth something without it.
            return {}
        comes, out = {a["line"]: a for a in said["arriving"]}, {}
        for one in said["waits"]:
            lines = [comes[x["line"]] for x in one["lines"] if x["line"] in comes]
            out.setdefault(one["job"], []).append({"material": one["material"], "when": max((a["when"] for a in lines if a["when"]), default=None), "purchase": lines[0]["purchase"] if lines else None, "missing": one["missing"]})
        with closing(business.connect(self.file)) as db:
            at = {(r["id"], r["material"]): r["step"] for r in rows(db, "SELECT j.id, r.material, r.step FROM jobs j JOIN recipes r ON r.product=j.product WHERE j.finished IS NULL")}
        for job, lacks in out.items():
            for lack in lacks:
                lack["step"] = at.get((job, lack["material"]))
        return out

    def work(self, db, now, waits):
        """What the planner gets: hours, machines, open work with its steps, and how long such work took. Also what it can't plan."""
        hours = making.open_hours(db, now, datetime.combine(now.date() + timedelta(days=AHEAD), time(23, 59)))
        if not hours:
            return None, [], {}
        since = lambda moment: round((moment - now).total_seconds() / 60)  # noqa: E731
        past = making.open_hours(db, now - timedelta(days=PAST), now) or []
        inside = lambda a, b: sum(max(0, (min(b, y) - max(a, x)).total_seconds()) for x, y in past) / 60  # noqa: E731
        machines = rows(db, "SELECT id, kind, stopped, since FROM machines ORDER BY id")
        given = {"open": [[since(a), since(b)] for a, b in hours], "past": [], "machines": [], "jobs": []}
        for r in rows(db, "SELECT r.*, s.each FROM runs r JOIN steps s ON s.id=r.step WHERE r.ended IS NOT NULL AND r.began>=? ORDER BY r.began, r.id", (now - timedelta(days=PAST)).isoformat(timespec="minutes")):
            planned, lasted = r["each"] * (r["good"] + r["rework"] + r["scrap"]) / 60, inside(datetime.fromisoformat(r["began"]), datetime.fromisoformat(r["ended"])) - r["setup"]
            if planned and lasted > 0:
                given["past"].append({"key": r["step"], "machine": r["machine"], "plan": planned, "took": lasted})
        last = dict(db.execute("SELECT machine, step FROM runs r WHERE id=(SELECT id FROM runs WHERE machine=r.machine ORDER BY began DESC, id DESC LIMIT 1)").fetchall())
        for m in machines:
            lengths = [inside(datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in db.execute("SELECT began, ended FROM stops WHERE machine=? AND ended IS NOT NULL", (m["id"],))]
            given["machines"].append({"id": m["id"], "last": last.get(m["id"], -1), "stops": [x for x in lengths if x > 0], **({"down": inside(datetime.fromisoformat(m["since"]), now)} if m["stopped"] else {})})
        held = {}
        for order in business.pegged(db):
            for wait in order["waits"]:
                for job in wait["coming"]:
                    held.setdefault(job["work_order"], {})[order["order"]] = order["total"]
        without, about = [], {}
        for job in rows(db, "SELECT j.*, p.name, p.price FROM jobs j JOIN products p ON p.id=j.product WHERE j.finished IS NULL ORDER BY j.due, j.id"):
            todo, going = making.to_do(db, job), {r["step"]: r for r in rows(db, "SELECT * FROM runs WHERE job=? AND ended IS NULL", job["id"])}
            if not todo:
                without.append({"id": job["id"], "product": job["name"]})
                continue
            lacks, steps = waits.get(job["id"], []), []
            for step in todo:
                lack = [w for w in lacks if w["step"] == step["id"] or w["step"] is None and step is todo[0]]
                run, left = going.get(step["id"]), step["left"] * step["each"] / 60
                if run:  # What was done since it began counts too, but nobody knows how much until it is reported, so a tenth stays.
                    left = max(left * 0.1, left - inside(datetime.fromisoformat(run["began"]), now))
                if step["left"]:
                    # A step waits until all of its material is there. What already runs has it.
                    steps.append({"key": step["id"], "on": [run["machine"]] if run else self.on(machines, step), "setup": 0 if run else step["setup"], "time": left, "from": 0 if run else since(max((self.comes(db, w, now) for w in lack), default=now))})
                lacks = [w for w in lacks if step["left"] and not run or w not in lack]
            orders = held.get(job["id"], {})
            about[job["id"]] = {"product": job["name"], "quantity": job["quantity"], "good": job["good"], "due": job["due"], "orders": sorted(orders), "money": sum(orders.values()), "waits": self.named(db, lacks)}
            if steps:
                given["jobs"].append({"id": job["id"], "from": 0, "due": max(0, since(datetime.combine(date.fromisoformat(job["due"]), time(23, 59)))),
                                      "weight": sum(orders.values()) or job["price"] * (job["quantity"] - job["good"]) / 10, "steps": steps})  # Work for the shelf counts a tenth of work that a customer waits for.
        return given, without, about

    @staticmethod
    def on(machines, step):
        """The usual machine of a step, and the others that can do it."""
        kind = next(m["kind"] for m in machines if m["id"] == step["machine"]).lower()
        return [step["machine"], *(m["id"] for m in machines if step["alike"] and m["id"] != step["machine"] and kind and m["kind"].lower() == kind)]

    @staticmethod
    def comes(db, lack, now):
        """When a missing material can be there: the morning after its delivery, or after the usual time if nobody ordered it."""
        if lack["missing"] or not lack["when"]:
            days = db.execute("SELECT min(days) FROM offers WHERE material=?", (lack["material"],)).fetchone()[0]
            return datetime.combine(now.date() + timedelta(days=(days or 28) + 1), time(0))
        return max(now, datetime.combine(date.fromisoformat(lack["when"]) + timedelta(days=1), time(0)))

    @staticmethod
    def named(db, lacks):
        return [{**w, "material": db.execute("SELECT name FROM materials WHERE id=?", (w["material"],)).fetchone()[0]} for w in lacks]

    def promise(self, db, body, now):
        """One more job, as the planner gets it, and what is said about it."""
        product, many, until = find(db, "products", body.get("product"), "Product"), whole(body.get("quantity"), "Quantity", 1), day(body.get("day"))
        needed = db.execute("SELECT coalesce(sum(l.quantity), 0) FROM lines l JOIN orders o ON o.id=l.sale WHERE o.status='open' AND l.product=?", (product["id"],)).fetchone()[0]
        free = max(0, product["stock"] - needed)
        make = max(0, many - free)
        said = {"product": product["name"], "quantity": many, "day": until, "free": min(many, free), "make": make, "money": many * product["price"], "waits": []}
        if not make:
            return None, said
        machines = rows(db, "SELECT id, kind FROM machines ORDER BY id")
        steps = rows(db, "SELECT * FROM steps WHERE product=? AND gone='' ORDER BY place, id", product["id"])
        if not steps:
            raise ValueError(f"Nobody has written down yet how {product['name']} is made, so nobody knows how long it takes.")
        # What open work takes from the shelf isn't there for this.
        for part in rows(db, """SELECT r.material, r.step, r.quantity * ? need, m.stock - coalesce((SELECT sum(x.quantity * (j.quantity - j.good)) FROM jobs j JOIN recipes x ON x.product=j.product
                WHERE j.finished IS NULL AND x.material=r.material), 0) free FROM recipes r JOIN materials m ON m.id=r.material WHERE r.product=?""", make, product["id"]):
            if part["need"] > max(0, part["free"]):
                said["waits"].append({"material": part["material"], "step": part["step"] or steps[0]["id"], "missing": part["need"] - max(0, part["free"]), "when": self.comes(db, {"missing": 1, "material": part["material"]}, now).date().isoformat()})
        since = lambda moment: round((moment - now).total_seconds() / 60)  # noqa: E731
        job = {"id": -1, "from": 0, "due": max(0, since(datetime.combine(date.fromisoformat(until), time(23, 59)))), "weight": said["money"],
               "steps": [{"key": s["id"], "on": self.on(machines, s), "setup": s["setup"], "time": s["each"] * make / 60, "from": max((since(self.comes(db, w, now)) for w in said["waits"] if w["step"] == s["id"]), default=0)} for s in steps]}
        said["waits"] = self.named(db, said["waits"])
        return job, said

    def plan(self, body=None):
        """What runs next where, when each job is done and how sure that is. With `body`, what one more promise would do to the others."""
        now = datetime.now().replace(second=0, microsecond=0)
        now -= timedelta(minutes=now.minute % 10)  # A plan stands for ten minutes, so a window that looks again costs nothing.
        waits = self.waiting()
        with closing(business.connect(self.file)) as db:
            given, without, about = self.work(db, now, waits)
            names = {k: dict(db.execute(f"SELECT id, name FROM {k}").fetchall()) for k in ("machines", "steps")}
            stands = {m["id"]: m for m in rows(db, "SELECT id, kind, stopped FROM machines")}
            hours, asked, off = making.shifts(db), None, making.closed(db)
            unmade = [r[0] for r in db.execute("SELECT name FROM products WHERE id NOT IN (SELECT product FROM steps WHERE gone='') ORDER BY name")]
            if body is not None:
                if not given:
                    raise ValueError("Say first when the company works.")
                job, asked = self.promise(db, body, now)
                if not job:
                    return {"asked": asked, "ask": []}
                given["ask"] = job
        out = {"now": now.isoformat(timespec="minutes"), "hours": hours, "without": without, "unmade": unmade}
        if not given:
            return {**out, "jobs": [], "steps": [], "machines": [], "week": 0}
        said = self.engine("schedule", given, "ask" if asked else "plan")
        at = lambda minutes: (now + timedelta(minutes=minutes)).isoformat(timespec="minutes")  # noqa: E731
        for job in said["jobs"]:
            job.update(about[job["id"]], **{k: job[k] and at(job[k]) for k in ("safe",)}, **{k: at(job[k]) for k in ("begin", "end", "rule")})
        for step in said["steps"]:
            step.update(name=names["steps"][step["key"]], on=names["machines"][step["machine"]], product=about[step["job"]]["product"], begin=at(step["begin"]), end=at(step["end"]))
        for m in said["machines"]:
            m.update(name=names["machines"][m["id"]], until=at(m["until"]), kind=stands[m["id"]]["kind"], stopped=stands[m["id"]]["stopped"])
        if not asked:
            return {**said, **out, "open": [[at(a), at(b)] for a, b in given["open"] if a < 60 * 1440], "week": sum(min(b, 7 * 1440) - a for a, b in given["open"] if a < 7 * 1440)}
        for way in said["ask"]:
            way.update(end=at(way["end"]), safe=way["safe"] and at(way["safe"]))
            way["others"] = [{**o, **{k: about[o["id"]][k] for k in ("product", "due", "orders", "money")}, "end": at(o["end"])} for o in way["others"]]
            way["sets"] = [{"what": s["what"], "machine": names["machines"][s["machine"]], "stopped": stands[s["machine"]]["stopped"], "time": s["time"], "until": at(s["until"]),
                            "material": [w["material"] for w in asked["waits"] if w["step"] == s["key"]] if s["what"] == "material" else []} for s in way["sets"]]
        asked["off"] = [d for d in off if d["last"] >= now.date().isoformat() and d["first"] <= max(w["end"] for w in said["ask"])]
        return {"asked": asked, "ask": said["ask"], "sure": said["sure"], "check": said["check"]}

    # Where the time goes, and what a piece costs

    def time(self, body=None):
        days = (body or {}).get("days", SPAN)
        if days not in (7, SPAN, 91):
            raise ValueError("Time is counted over 7, 28 or 91 days.")
        now = datetime.now().replace(second=0, microsecond=0)
        with closing(business.connect(self.file)) as db:
            out = {"days": days, "hours": making.shifts(db)}
            if not out["hours"]:
                return {**out, "machines": [], "losses": [], "products": []}
            said, was = (self.engine("shop", self.counted(db, end - timedelta(days=days), end), slot) for end, slot in ((now, f"time{days}"), (now - timedelta(days=days), f"was{days}")))
            wanted = self.priced(db, now)
            products, material = self.engine("shop", {"products": wanted}, "cost")["products"], {p["id"]: p["material"] for p in wanted}
            names = {k: dict(db.execute(f"SELECT id, name FROM {k}").fetchall()) for k in ("machines", "products")}
            rates = dict(db.execute("SELECT id, rate FROM machines").fetchall())
            prices = dict(db.execute("SELECT id, price FROM products").fetchall())
        before_ = {m["id"]: m for m in was["machines"]}
        for m in said["machines"]:
            m.update(name=names["machines"][m["id"]], rate=rates[m["id"]], before=before_[m["id"]]["oee"])
        for loss in said["losses"]:
            loss.update(name=names["machines"][loss["machine"]])
        for p in products:
            p.update(name=names["products"][p["id"]], price=prices[p["id"]], material=material[p["id"]], hours=[[names["machines"][m], h] for m, h in p["hours"]], brings=[[names["machines"][m], c] for m, c in p["brings"]])
        return {**out, "machines": said["machines"], "losses": said["losses"], "products": products, "unpriced": [names["machines"][m] for m, r in rates.items() if r is None]}

    @staticmethod
    def counted(db, start, end):
        """The hours, runs and stops between two moments, in minutes from the first."""
        since = lambda text: (datetime.fromisoformat(text) - start).total_seconds() / 60  # noqa: E731
        whole_ = (end - start).total_seconds() / 60
        given = {"open": [[(a - start).total_seconds() / 60, (b - start).total_seconds() / 60] for a, b in making.open_hours(db, start, end)], "machines": rows(db, "SELECT id, rate FROM machines ORDER BY name"), "runs": [], "stops": []}
        first, last = start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")
        for r in rows(db, "SELECT r.*, s.each FROM runs r JOIN steps s ON s.id=r.step WHERE r.ended>? AND r.ended<=?", first, last):
            # A run that began earlier counts with the part of its pieces that fell into this stretch.
            a, b = since(r["began"]), since(r["ended"])
            part = 1 if a >= 0 or b <= a else b / (b - a)
            given["runs"].append({"machine": r["machine"], "from": max(0, a), "to": b, "each": r["each"], "setup": r["setup"] if a >= 0 else 0, **{k: r[k] * part for k in ("good", "rework", "scrap")}})
        for s in rows(db, "SELECT machine, reason, began, ended FROM stops WHERE began<? AND coalesce(ended, '9')>?", last, first):
            given["stops"].append({"machine": s["machine"], "reason": s["reason"], "from": max(0, since(s["began"])), "to": min(whole_, since(s["ended"])) if s["ended"] else whole_})
        return given

    @staticmethod
    def priced(db, now):
        """What each product takes: its material, and its steps with what an hour costs, the usual lot, and the share that is scrapped."""
        out, since = [], (now - timedelta(days=PAST)).isoformat(timespec="minutes")
        material = {r["product"]: r for r in rows(db, "SELECT r.product, sum(r.quantity*m.cost) cents, sum(m.cost=0) free FROM recipes r JOIN materials m ON m.id=r.material GROUP BY r.product")}
        for p in rows(db, "SELECT id, price FROM products ORDER BY name"):
            steps = []
            for s in rows(db, "SELECT s.*, m.rate FROM steps s JOIN machines m ON m.id=s.machine WHERE s.product=? AND s.gone='' ORDER BY s.place", p["id"]):
                ran = rows(db, "SELECT count(*) n, coalesce(sum(good+rework+scrap), 0) pieces, coalesce(sum(scrap), 0) scrap FROM runs WHERE step=? AND ended IS NOT NULL AND began>=?", s["id"], since)[0]
                steps.append({"machine": s["machine"], "setup": s["setup"], "each": s["each"], "rate": s["rate"], "scrapped": ran["scrap"] / ran["pieces"] if ran["pieces"] else 0, "lot": ran["pieces"] / ran["n"] if ran["n"] else 0})
            lots = [s.pop("lot") for s in steps]
            some = material.get(p["id"])
            out.append({"id": p["id"], "price": p["price"], "material": some["cents"] if some and not some["free"] else None, "batch": max(1, sum(lots) / len(lots)) if lots else 1, "steps": steps})
        return out

    # Quality

    def quality(self):
        now = datetime.now()
        start, lately = (now - timedelta(days=7 * WEEKS)).isoformat(timespec="minutes"), (now.date() - timedelta(days=SPAN)).isoformat()
        with closing(business.connect(self.file)) as db:
            shifts = rows(db, "SELECT * FROM shifts")
            gauges = rows(db, "SELECT g.*, s.name step, p.name product, m.name machine FROM measures g JOIN steps s ON s.id=g.step JOIN products p ON p.id=s.product JOIN machines m ON m.id=s.machine ORDER BY g.name")
            for g in gauges:
                g["samples"] = [{"at": r["at"], "found": json.loads(r["found"]), "on": r["name"]} for r in rows(db, "SELECT r.at, r.found, m.name FROM readings r LEFT JOIN machines m ON m.id=r.machine WHERE r.measure=? AND r.at>=? ORDER BY r.at, r.id", g["id"], g["since"])][-400:]
            steps = rows(db, """SELECT s.id step, s.product, s.name, p.name made, m.name machine, coalesce(sum(r.good), 0) "right", coalesce(sum(r.good+r.rework+r.scrap), 0) "all" FROM steps s JOIN products p ON p.id=s.product
                JOIN machines m ON m.id=s.machine LEFT JOIN runs r ON r.step=s.id AND r.ended IS NOT NULL AND r.began>=? WHERE s.gone='' GROUP BY s.id ORDER BY p.name, s.place""", start)
            runs = rows(db, "SELECT r.id, r.step, m.name machine, r.began, r.good+r.rework+r.scrap pieces FROM runs r JOIN machines m ON m.id=r.machine WHERE r.ended IS NOT NULL AND r.began>=?", start)
            faults = rows(db, "SELECT f.*, p.name made, s.name step_name FROM faults f JOIN products p ON p.id=f.product LEFT JOIN steps s ON s.id=f.step WHERE f.day>=? ORDER BY f.day DESC, f.id DESC", start[:10])
            wasted = self.wasted(db, now)
            shipped = db.execute("SELECT coalesce(sum(l.quantity*l.price), 0) FROM orders o JOIN lines l ON l.sale=o.id WHERE o.status='shipped' AND o.shipped>=?", (lately,)).fetchone()[0]
        kinds, wrong = {}, {}
        for f in faults:
            f["money"] = f["cost"] if f["cost"] is not None else wasted.get((f["step"], f["outcome"])) and round(wasted[f["step"], f["outcome"]] * f["pieces"])
            one = kinds.setdefault(f["kind"], {"kind": f["kind"], "pieces": 0, "lately": 0, "money": 0, "unpriced": 0, "rework": 0, "scrap": 0, "customer": 0, "last": f["day"]})
            one["pieces"], one["lately"], one[f["outcome"]] = one["pieces"] + f["pieces"], one["lately"] + f["pieces"] * (f["day"] >= lately), one[f["outcome"]] + f["pieces"]
            one["money"], one["unpriced"] = one["money"] + (f["money"] or 0), one["unpriced"] + (f["pieces"] if f["money"] is None else 0)
            if f["run"]:
                wrong.setdefault(f["kind"], {})[f["run"]] = wrong.get(f["kind"], {}).get(f["run"], 0) + f["pieces"]
        marks = {r["id"]: {"machine": r["machine"], **({"shift": s} if (s := making.shift_at(shifts, r["began"])) else {})} for r in runs}
        steps_of = {kind: {r["step"] for r in runs if r["id"] in by} for kind, by in wrong.items()}
        every = {}  # All faults together first: a machine that does everything a little worse shows there.
        for by in wrong.values():
            for run, n in by.items():
                every[run] = every.get(run, 0) + n
        groups = [(None, every, {r["step"] for r in runs})] + [(kind, by, steps_of[kind]) for kind, by in wrong.items()]
        said = self.engine("quality", {
            "gauges": [{"id": g["id"], "low": g["low"], "high": g["high"], "samples": [s["found"] for s in g["samples"]]} for g in gauges],
            "steps": [{k: s[k] for k in ("product", "step", "right", "all")} for s in steps],
            "faults": [{"kind": kind, "runs": [{"step": r["step"], "bad": by.get(r["id"], 0), "pieces": r["pieces"], "marks": marks[r["id"]]} for r in runs if r["step"] in only]} for kind, by, only in groups],
        })
        charts, about, causes = {g["id"]: g for g in said["gauges"]}, {s["step"]: s for s in steps}, {f["kind"]: f["causes"] for f in said["faults"]}
        for g in gauges:
            chart = charts[g["id"]]
            for point, sample in zip(chart.get("points", []), g["samples"]):
                point.update(at=sample["at"], on=sample["on"])
            if chart.get("signal"):
                chart["signal"].update(since=g["samples"][chart["signal"]["from"]]["at"], seen=g["samples"][chart["signal"]["at"]]["at"])
            g["latest"] = g["samples"][-1] if g["samples"] else None
            g["samples"] = chart["samples"]
            g.update({k: v for k, v in chart.items() if k not in ("id", "samples")})
        for y in said["yields"]:
            y["name"] = next(s["made"] for s in steps if s["product"] == y["product"])
            y["steps"] = [{**s, "name": about[s["step"]]["name"], "machine": about[s["step"]]["machine"]} for s in y["steps"]]
        right, all_ = sum(s["right"] for s in steps), sum(s["all"] for s in steps)
        late = [f for f in faults if f["day"] >= lately]
        return {"weeks": WEEKS, "days": SPAN, "measures": gauges, "yields": said["yields"], "kinds": sorted(({**k, "causes": causes.get(k["kind"], [])} for k in kinds.values()), key=lambda k: (-k["money"], -k["pieces"])),
                "causes": causes.get(None, []), "right": right, "all": all_, "lost": sum(f["money"] or 0 for f in late), "shipped": shipped, "unpriced": sum(f["money"] is None for f in late),
                "faults": [{k: f[k] for k in ("id", "day", "kind", "made", "step_name", "pieces", "outcome", "money")} for f in faults[:100]]}

    def wasted(self, db, now):
        """What one bad piece costs at each step: scrap costs its material and all work until then, rework that step once more."""
        out = {}
        for p in self.priced(db, now):
            ids, so_far = [r[0] for r in db.execute("SELECT id FROM steps WHERE product=? AND gone='' ORDER BY place", (p["id"],))], p["material"]
            for ident, s in zip(ids, p["steps"]):
                work = None if s["rate"] is None else s["each"] / 3600 * s["rate"]
                so_far = None if so_far is None or work is None else so_far + work
                out[ident, "scrap"], out[ident, "rework"] = so_far, work
            out[None, "customer"] = None
        return out
