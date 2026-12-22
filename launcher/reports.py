"""What the records say over time: the factory, the money and the AI, each beside the same stretch of time before it.

A figure that wasn't measured is None and never 0, and the earlier figure is None when the records don't reach that far back.
Money stays in cents. Days are calendar days on this computer's clock, also when that clock changes.
"""

from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3

from .traces import rank, total

DAYS = (7, 30, 90, 365)
ENOUGH = 20  # Fewer answers than this have no 95th percentile that means anything.
AGES = ((0, "Not due yet"), (30, "1 to 30 days late"), (60, "31 to 60 days late"), (90, "61 to 90 days late"), (None, "Over 90 days late"))


def figure(ident, value, before, kind, better=None, **more):
    return {"id": ident, "value": value, "before": before, "kind": kind, "better": better, **more}


def merged(spans):
    """Stretches of time without their overlaps, so that no minute counts twice."""
    out = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return out


def minutes(spans):
    return round(sum(end - start for start, end in merged(spans)) / 60)


def clip(spans, start, end):
    return [(max(a, start), min(b, end)) for a, b in spans if min(b, end) > max(a, start)]


def midnight(day):
    return datetime(day.year, day.month, day.day).timestamp()


class Reports:
    def __init__(self, records, traces):
        self.records, self.traces = Path(records), Path(traces)

    def rows(self, file, text, *values):
        with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(text, values)]

    def view(self, body, now=None):
        name, days = body.get("report"), body.get("days", 30)
        work = {"factory": self.factory, "money": self.money, "ai": self.ai}.get(name)
        if not work:
            raise ValueError("The reports are factory, money and ai.")
        if type(days) is not int or days not in DAYS:
            raise ValueError("A report covers 7, 30, 90 or 365 days.")
        if name != "ai" and not self.records.is_file():
            raise ValueError("Set up the company first.")
        now = now or datetime.now()
        first = now.date() - timedelta(days=days - 1)
        return {"report": name, "days": days, "from": first.isoformat(), "to": now.date().isoformat(), **work(first, now, days)}

    def factory(self, first, now, days):
        stops = self.rows(self.records, "SELECT m.name machine, s.reason, s.began, s.ended FROM stops s JOIN machines m ON m.id=s.machine ORDER BY s.began")
        machines = [r["name"] for r in self.rows(self.records, "SELECT name FROM machines ORDER BY name")]
        jobs = self.rows(self.records, "SELECT j.*, p.name made, m.name station FROM jobs j JOIN products p ON p.id=j.product JOIN machines m ON m.id=j.machine")
        end, start = now.timestamp(), midnight(first)
        earlier, until = midnight(first - timedelta(days=days)), (now - timedelta(days=days)).timestamp()
        for s in stops:
            s["span"] = (datetime.fromisoformat(s["began"]).timestamp(), datetime.fromisoformat(s["ended"]).timestamp() if s["ended"] else end)
        reaches = stops[0]["began"][:10] if stops else None
        covered = bool(stops) and midnight(date.fromisoformat(reaches)) <= earlier

        def lost(rows, a, b):
            """Machines can stop at the same time, and then each one's time is lost."""
            by = {}
            for s in rows:
                by.setdefault(s["machine"], []).append(s["span"])
            return sum(minutes(clip(spans, a, b)) for spans in by.values())

        inside = [s for s in stops if clip([s["span"]], start, end)]
        groups = {}
        for s in inside:
            groups.setdefault(" ".join(s["reason"].split()).casefold(), []).append(s)
        whole = lost(inside, start, end)
        reasons = [{"reason": " ".join(rows[-1]["reason"].split()).capitalize(), "minutes": lost(rows, start, end), "stops": len(rows), "machines": sorted({s["machine"] for s in rows})} for rows in groups.values()]
        by_machine = [{"machine": m, "minutes": lost([s for s in inside if s["machine"] == m], start, end), "stops": sum(s["machine"] == m for s in inside)} for m in machines]
        for row in reasons:
            row["share"] = row["minutes"] / whole if whole else None
        per_day, day = [], first
        while day <= now.date():
            per_day.append({"day": day.isoformat(), "minutes": lost(inside, midnight(day), min(midnight(day + timedelta(days=1)), end)) if reaches and day.isoformat() >= reaches else None})
            day += timedelta(days=1)
        good, scrap = sum(j["good"] for j in jobs), sum(j["scrap"] for j in jobs)
        late = [j for j in jobs if not j["finished"] and j["due"] < now.date().isoformat()]
        return {
            "reaches": reaches,
            "figures": [
                figure("lost", whole, lost(stops, earlier, until) if covered else None, "minutes", "down"),
                figure("stops", len(inside), sum(bool(clip([s["span"]], earlier, until)) for s in stops) if covered else None, "count", "down"),
                figure("scrap", scrap / (good + scrap) if good + scrap else None, None, "percent", "down", whole=True),
                figure("late", len(late), None, "count", "down", now=True),
            ],
            "reasons": sorted(reasons, key=lambda r: (-r["minutes"], r["reason"])),
            "machines": sorted(by_machine, key=lambda r: (-r["minutes"], r["machine"])),
            "days_lost": per_day,
            "timeline": [{"machine": s["machine"], "reason": s["reason"], "open": not s["ended"], "from": int(max(s["span"][0], start) * 1000), "to": int(min(s["span"][1], end) * 1000)} for s in inside[-500:]],
            "late": [{"id": j["id"], "product": j["made"], "machine": j["station"], "due": j["due"], "good": j["good"], "quantity": j["quantity"]} for j in sorted(late, key=lambda j: j["due"])],
        }

    def money(self, first, now, days):
        today = now.date()
        invoices = self.rows(self.records, "SELECT i.*, c.id customer, c.name FROM invoices i JOIN orders o ON o.id=i.sale JOIN customers c ON c.id=o.customer")
        lines = self.rows(self.records, "SELECT o.day, p.name product, l.quantity, l.price FROM lines l JOIN orders o ON o.id=l.sale JOIN products p ON p.id=l.product WHERE o.status<>'cancelled'")
        a, b = first.isoformat(), today.isoformat()
        c, d = (first - timedelta(days=days)).isoformat(), (first - timedelta(days=1)).isoformat()
        reaches = min((i["day"] for i in invoices), default=None)
        covered = reaches is not None and reaches <= c
        billed = lambda x, y: sum(i["total"] for i in invoices if x <= i["day"] <= y)
        received = lambda x, y: sum(i["total"] for i in invoices if i["paid"] and x <= i["paid"][:10] <= y)
        waited = lambda x, y: rank([(date.fromisoformat(i["paid"][:10]) - date.fromisoformat(i["day"])).days for i in invoices if i["paid"] and x <= i["paid"][:10] <= y], .5)
        unpaid = [dict(i, late=max(0, (today - date.fromisoformat(i["due"])).days)) for i in invoices if not i["paid"]]
        ages = [{"label": label, "amount": 0, "count": 0} for _, label in AGES]
        for i in unpaid:
            row = ages[next(n for n, (most, _) in enumerate(AGES) if most is None or i["late"] <= most)]
            row["amount"], row["count"] = row["amount"] + i["total"], row["count"] + 1
        buckets, day = [], first
        while day <= today:
            if days > 90:
                last = (day.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
                begin = day.replace(day=1)
            else:
                begin = day - timedelta(days=day.weekday())
                last = begin + timedelta(days=6)
            x, y = max(day, begin).isoformat(), min(last, today).isoformat()
            buckets.append({"from": x, "to": y, "invoiced": billed(x, y), "received": received(x, y), "partial": x != begin.isoformat() or y != last.isoformat()})
            day = last + timedelta(days=1)
        names, products = {}, {}
        for i in invoices:
            row = names.setdefault(i["customer"], {"customer": i["name"], "invoiced": 0, "unpaid": 0, "overdue": 0})
            row["invoiced"] += i["total"] if a <= i["day"] <= b else 0
            row["unpaid"] += 0 if i["paid"] else i["total"]
            row["overdue"] += i["total"] if not i["paid"] and i["due"] < b else 0
        for l in lines:
            if a <= l["day"] <= b:
                row = products.setdefault(l["product"], {"product": l["product"], "quantity": 0, "revenue": 0})
                row["quantity"], row["revenue"] = row["quantity"] + l["quantity"], row["revenue"] + l["quantity"] * l["price"]
        return {
            "reaches": reaches,
            "figures": [
                figure("invoiced", billed(a, b), billed(c, d) if covered else None, "money", "up"),
                figure("received", received(a, b), received(c, d) if covered else None, "money", "up"),
                figure("overdue", sum(i["total"] for i in unpaid if i["late"]), None, "money", "down", now=True),
                figure("waited", waited(a, b), waited(c, d) if covered else None, "days", "down"),
            ],
            "unpaid": sum(i["total"] for i in unpaid), "buckets": buckets, "by": "month" if days > 90 else "week", "aging": ages,
            "customers": sorted((r for r in names.values() if r["invoiced"] or r["unpaid"]), key=lambda r: (-r["invoiced"], r["customer"])),
            "products": sorted(products.values(), key=lambda r: (-r["revenue"], r["product"])),
        }

    def ai(self, first, now, days):
        rows = self.rows(self.traces, "SELECT at, model, place, state, total, first, input, output, cost, good FROM traces ORDER BY at") if self.traces.is_file() else []
        for r in rows:
            r["day"] = datetime.fromtimestamp(r["at"] / 1000).date()
        reaches = rows[0]["day"] if rows else None
        before = first - timedelta(days=days)
        inside = [r for r in rows if first <= r["day"] <= now.date()]
        old = [r for r in rows if before <= r["day"] and r["at"] <= (now - timedelta(days=days)).timestamp() * 1000] if rows and reaches <= before else None

        def sums(found):
            done, rated = [r["total"] for r in found if r["state"] == "done"], [r["good"] for r in found if r["good"] is not None]
            return {"answers": len(found), "failed": sum(r["state"] == "failed" for r in found), "half": rank(done, .5), "most": rank(done, .95) if len(done) >= ENOUGH else None,
                    "cost": total(found, "cost"), "uncosted": sum(r["cost"] is None for r in found), "right": sum(rated), "rated": len(rated), "share": sum(rated) / len(rated) if rated else None,
                    "input": total(found, "input"), "output": total(found, "output")}
        s, o, groups, per_day = sums(inside), sums(old) if old is not None else {}, {}, []
        for r in inside:
            groups.setdefault((r["model"], r["place"]), []).append(r)
        for n in range(days):
            day = first + timedelta(days=n)
            found = [r for r in inside if r["day"] == day]
            per_day.append({"day": day.isoformat(), "answers": len(found) if reaches and day >= reaches else None, "failed": sum(r["state"] == "failed" for r in found), "cost": total(found, "cost")})
        return {
            "reaches": reaches.isoformat() if reaches else None,
            "figures": [
                figure("answers", s["answers"], o.get("answers"), "count", failed=s["failed"]),
                figure("half", s["half"], o.get("half"), "ms", "down", most=s["most"]),
                figure("cost", s["cost"], o.get("cost"), "dollars", "down", uncosted=s["uncosted"]),
                figure("right", s["share"], o.get("share"), "percent", "up", rated=s["rated"]),
            ],
            "answers": per_day,
            "models": sorted(({"model": m, "place": p, **sums(found)} for (m, p), found in groups.items()), key=lambda r: (-r["answers"], r["model"])),
        }
