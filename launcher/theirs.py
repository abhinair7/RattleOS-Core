"""A company's own database, asked where it is. The rows stay there. Mello sends questions that only count and add up, and shows the few rows that need somebody.

It opens the database only for reading, twice over: see engine/src/theirs.rs. The password goes into the keychain and never into a file or a pin."""

from datetime import datetime
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, unquote, urlsplit

from . import causes, given
from .bases import ask as engine
from .servers import Servers, name as server_name

FRESH, SAMPLE, FIRST = 300, 300, 8  # Seconds that an answer on the start page holds, rows that show what a column is, and tables that are looked at unasked.
held = {}


def place(body):
    """({"file"} or a server, password, authority) from one line, as the people who run a database hand it out."""
    text, word = str(body.get("address") or "").strip().strip("'\""), str(body.get("password") or "")
    if re.match(r"(?i)postgres(?:ql)?://", text):
        try:
            at = urlsplit(text)
            port, asked = at.port or 5432, parse_qs(at.query)
        except ValueError:
            raise ValueError("I can’t read that address. It looks like postgresql://name@server/database.") from None
        server = {"host": at.hostname or "", "port": port, "user": unquote(at.username or ""), "database": unquote(at.path.strip("/"))}
        return Servers.place({"server": server}, "public"), word or unquote(at.password or ""), (asked.get("sslrootcert") or [None])[0]
    if re.match(r"[A-Za-z][\w+.-]*://", text):
        raise ValueError(f"I can’t ask {text.split(':')[0]} yet, only PostgreSQL and SQLite. Export the list you care about and drop it here.")
    file = Path(text).expanduser()
    try:
        with file.open("rb") as f:
            real = f.read(16) == b"SQLite format 3\0"
    except (OSError, ValueError):
        raise ValueError("Give me the address of the database, like postgresql://name@server/database, or the path of an SQLite file.") from None
    if not real:
        raise ValueError(f"{file.name} isn’t an SQLite database. If it is a list, drop it here.")
    return {"file": str(file.resolve())}, "", None


class Table:
    """One table there, with what its columns hold."""

    def __init__(self, desk, at, schema, name):
        self.desk, self.at, self.of = desk, at, {"table": name, "schema": schema}
        self.columns = said(desk, at, {**self.of, "asks": []})["columns"]
        self.kinds, self.name = {c["name"]: c["kind"] for c in self.columns}, name

    def ask(self, *asks):
        return said(self.desk, self.at, {**self.of, "asks": list(asks)})["said"]


def said(desk, at, body):
    body = {"do": "theirs", "minutes": int(datetime.now().astimezone().utcoffset().total_seconds() // 60), **body}
    if "file" in at:
        return engine(at["file"], body, 60)
    return desk.bases.ask("-", {**body, "server": at}, at, 90)


# A password in quotes or brackets may hold them doubled, and one without may hold spaces, "&" and ";". It ends where the next "name=" begins, and
# a quote that never closes takes the rest of the line. Better a word too many than half a password.
NEXT = r"[&;]\s{0,9}[\w .-]{1,40}="
SAID = re.compile(rf"""(?i)((?:password|passwd|pwd)\s{{0,9}}=(?!=)\s{{0,9}})(?:(?:'(?:\\.|''|[^'\\])*'|"(?:\\.|""|[^"\\])*"|\{{(?:\}}\}}|[^}}])*\}})(?:(?!{NEXT})\S)*|['"{{][^\n]*|[^;\n]{{1,200}}(?=;\s{{0,9}}[\w .-]{{1,40}}=)|(?:(?!{NEXT})\S)+)""")


def hushed(said):
    """The same without the passwords in it, as they stand in an address or in "password=...". Also in what lies deeper."""
    if isinstance(said, dict):
        return {k: hushed(v) for k, v in said.items()}
    if isinstance(said, list):
        return [hushed(v) for v in said]
    if not isinstance(said, str) or "://" not in said and "=" not in said:
        return said
    said = re.sub(r"(?i)\b((?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|rediss?|mssql|sqlserver|amqps?)://[^\s:@/]{0,200}):\S{0,400}@", r"\1:…@", said)
    said = re.sub(r"(?i)\b([a-z][a-z0-9+.-]{0,20}://[^\s:@/]{0,200}):[^\s/]{0,400}@", r"\1:…@", said)
    return SAID.sub(r"\1…", said)


def words(name):
    """What one row of a table is called: "tbl_customer_invoices" holds customer invoices."""
    text = re.sub(r"^(?:tbl|dim|fact|stg|t) ", "", causes.plain(name))
    return text[:-3] + "y" if text.endswith("ies") else text[:-2] if re.search(r"(?:ss|x|ch|sh)es$", text) else text[:-1] if re.search(r"[^s]s$", text) else text


def answer(desk, at, schema, name, money, now=None):
    """What in this table needs somebody, or None if it shows neither a day by which something is due, nor what failed, nor a stock."""
    now, table = now or datetime.now(), Table(desk, at, schema, name)
    head, kinds = [c["name"] for c in table.columns][:60], table.kinds
    fast = next((c["name"] for c in table.columns if c["indexed"] and c["kind"] in ("time", "day")), None)
    rows = [["" if c is None else str(c) for c in r] for r in table.ask({"cells": head, "top": SAMPLE, **({"order": fast, "down": True} if fast else {})})[0]]
    if not rows:
        return None
    role, thing = given.columns(head, rows, {}), words(name)
    of = lambda key, *kind: next((head[i] for i in role.get(key, []) if not kind or kinds[head[i]] in kind), None)  # noqa: E731
    state, due, worth_ = of("state", "text", "yes"), of("due", "time", "day") or next((head[i] for i in role.get("due", []) if given.dated([r[i] for r in rows]) and re.match(r"\d{4}-\d\d-\d\d", next(r[i] for r in rows if r[i]))), None), of("money", "number")
    coins = next((i for i, h in enumerate(head) if given.CURRENCY.search(causes.plain(h))), None)
    kinds_ = {r[coins] for r in rows if r[coins]} if coins is not None else set()
    if mixed := bool(worth_) and len(kinds_) > 1:
        worth_ = None  # Euros and dollars don't add up.
    small = 100 if worth_ and re.search(r"(?i)cents?|minor|pence", worth_) else 1
    coin = next(iter(kinds_), "")
    worth = lambda v: f"{ {'EUR': '€', 'USD': '$', 'GBP': '£', 'INR': '₹'}.get(coin.upper(), coin.upper() + ' ')}{v / small:,.0f}" if coin else money(round(v * 100 / small))  # noqa: E731
    who, times = of("who"), [h for h in head if kinds[h] == "time" or kinds[h] == "text" and re.match(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d", next((r[head.index(h)] for r in rows if r[head.index(h)]), ""))]
    names = causes.looks(head, rows, {i for i, h in enumerate(head) if h in (state, due, worth_, *times) or kinds[h] == "day" or h == head[0] or re.search(r"(?i)currency|(?:^|_)id$", h)})
    out = None
    if due:
        where = [[head[i], "blank"] for i in role.get("over", [])]
        if state:
            done = [s for s, *_ in table.ask({"by": state, "top": 100})[0] if s and given.DONE.search(s) and not given.STILL.search(s)]
            where += [[state, "not", done]] if done else []
        if worth_ and given.OWED.search(causes.plain(worth_)):
            where.append([worth_, "not", ["0"]])
        key = next((h for i, h in enumerate(head) if kinds[h] in ("text", "number") and len({r[i] for r in rows}) >= .9 * len(rows) and h not in (worth_, due)), head[0])
        out = causes.late(table, due, where, [key, *([who] if who and who != key else [])], [n for n in names if n != key], worth_, worth, now.date(), thing, "overdue" if re.search(r"(?i)due|pay|deadline", due) else "past their date")
        if not where:
            out["more"] += " No column says what is done already, so all of them count as open."
    if state and (not out or out["calm"]):
        at_ = next((h for h in times if table.kinds[h] and any(c["name"] == h and c["indexed"] for c in table.columns)), None) or next((h for h in times if re.search(r"(?i)creat|time|at$|date", h)), next(iter(times), None))
        day = None if at_ else next((h for h in head if kinds[h] == "day" and h != due), None)
        first = next((r[head.index(at_ or day)] for r in rows if (at_ or day) and r[head.index(at_ or day)]), "")
        out = causes.failing(table, state, at_ or day, first, names, worth_, worth, now, thing, bool(at_)) or out
    stock, least = of("stock", "number"), of("least", "number")
    if not out and stock and least:
        what = of("item") or who or head[0]
        low, top = table.ask({"bad": [[stock, "under", least]]}, {"cells": [what, stock, least], "where": [[stock, "under", least]], "order": stock, "top": 6})
        n, bad = (low[0][1], low[0][2]) if low else (0, 0)
        out = {"say": f"{bad:,} of {n:,} {causes.count(2, thing)[2:]} are at or below the level at which you want a warning." if bad else "Nothing runs low.", "more": f"Start with {top[0][0]}: {top[0][1]} left, and you want a warning at {top[0][2]}." if bad else f"I compared “{stock}” with “{least}”.",
               "rows": [[r[0], f"{r[1]} left, warning at {r[2]}"] for r in top], "how": f"I compared “{stock}” with “{least}” in {n:,} rows.", "calm": not bad}
    return out and {"id": "theirs", "drawer": None, "asks": [], **out, "more": out["more"] + given.MIXED * (mixed and not out["calm"]), "how": out["how"] + f" The database did the counting. I read {len(rows)} rows to see what the columns hold, and kept none."}


def where(at):
    return Path(at["file"]).name if "file" in at else at["database"]


def look(desk, body, money):
    """Sign in, find the table that has the most to say, and say it."""
    if body.get("place"):
        at = known(body["place"])
    else:
        at, password, authority = place(body)
        if "file" not in at:
            before = desk.bases.servers.held.get(server_name(at))
            if password or not before:
                desk.bases.servers.sign_in(at, password, authority)
            try:
                all_ = said(desk, at, {"tables": True})
            except ValueError:
                if not before:
                    desk.bases.servers.forget(at)
                raise
    all_ = said(desk, at, {"tables": True})
    tables = all_["tables"]
    if not tables and all_["others"] + all_["ruled"]:
        raise ValueError("You signed in as the administrator, and the tables belong to somebody else, whose code could then run with your rights. Sign in as a user who may only read." if all_["others"] else
                         "Rules on the server decide which rows this sign-in sees, and they are somebody’s code. Sign in as the owner of the tables.")
    if not tables:
        raise ValueError("This sign-in may read no table there. Whoever runs the database can allow it: GRANT SELECT.")
    picked = [t for t in tables if t["table"] == body["table"] and t["schema"] == body.get("schema", "")] if body.get("table") else tables[:FIRST]
    calm, best = None, None
    for t in picked:
        if out := answer(desk, at, t["schema"], t["table"], money):
            calm, best = (calm, (t, out)) if not out["calm"] else (calm or (t, out), None)
            if best:
                break
    t, out = best or calm or (picked[0] if picked else tables[0], {"id": "theirs", "drawer": None, "asks": [], "rows": [], "say": "I don’t see what would need you in it.", "more": "I looked for a day by which something is due, for something that failed, and for a stock that runs low.", "how": "I kept none of the rows.", "calm": True, "lost": True})
    others = [{"table": o["table"], "schema": o["schema"]} for o in tables if o is not t][:6]
    note = "This sign-in could also change things there. I never do, but one that can only read is safer. " if all_["writes"] else ""
    if left := all_["others"] + all_["ruled"]:
        note += f"I left out {left} table{'s' * (left != 1)} because somebody else’s code could run with your rights there. "
    return {**out, "how": f"From {t['table']} in {where(at)}, about {t['rows']:,} rows. " + out["how"] + (f" {note}".rstrip()), "place": at, "table": t["table"], "schema": t["schema"], "others": others, "room": None}


def known(at):
    """A place that came back from the page. It is checked like one that was typed."""
    if isinstance(at, dict) and isinstance(at.get("file"), str):
        return place({"address": at["file"]})[0]
    return Servers.place({"server": at}, "public")


def pin(desk, body):
    at, name = known(body["place"]), str(body["table"])[:200]
    said(desk, at, {"table": name, "schema": str(body.get("schema") or "")[:200], "asks": []})  # The engine refuses what it wouldn't read.
    question = f"What in {name} needs me?"
    desk.pins.do({"question": question, "place": at, "table": name, "schema": str(body.get("schema") or "")[:200]})
    return {"say": f"I look at {name} again each time you come back.", "ask": question}


def again(desk, one, money):
    """What stands on the start page. The database is asked at most once in five minutes, however often somebody opens the page."""
    key = repr((one["place"], one["schema"], one["table"], str(desk.home)))
    at, out = held.get(key, (0, None))
    if time.monotonic() - at > FRESH or out is None:
        try:
            from . import owed
            out = answer(desk, known(one["place"]), one["schema"], one["table"], money) or {"say": f"I don’t see any more what in {one['table']} would need you.", "more": "", "rows": [], "how": "", "calm": True}
            out = owed.named(desk, one, out)
        except (ValueError, RuntimeError, OSError) as error:  # Nobody should take silence for good news.
            out = {"say": f"I can’t look into {one['table']} now.", "more": str(error), "rows": [], "how": "", "calm": False}
        held[key] = (time.monotonic(), out)
    return {"id": "theirs", "drawer": None, "asks": [], **out}
