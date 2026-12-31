#!/usr/bin/env python3
"""How well questions are answered that reach across several tables, beside the usual way: a model writes the SQL.

    python3 ci/tables.py                 Rattle OS, without any model
    python3 ci/tables.py -v              and what it understood
    python3 ci/tables.py qwen2.5:7b      Rattle OS, and where it doesn't know a word, the model writes SQL, which Rattle OS reads, checks and writes anew
    python3 ci/tables.py usual qwen2.5:7b  the usual way: the same model's SQL is simply run
    python3 ci/tables.py check           mistakes planted in queries that are right, and what becomes of them
    python3 ci/tables.py building …      only one company: building, fresh, third to sixth, or the unseen seventh and eighth

tests/linked.json holds made-up companies. Others wrote all but the first, without seeing this program. Each question has its answer,
worked out by a query that was written by hand. The last questions of each company can't be answered from its tables. There, the right
answer is to say so. All six were looked at while this was built; docs/TABLES.md has two more that nobody had seen, and what came out the first time.
"""

import csv
import io
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from launcher.asking import read
from launcher.bases import ask

HELD = json.loads((ROOT / "tests/linked.json").read_text())


def made(company, folder):
    file = Path(folder) / "data.sqlite"
    ask(file, {"do": "create", "name": company["name"], "tables": [{"name": t["name"], "columns": t["columns"]} for t in company["tables"]]})
    for t in company["tables"]:
        out = io.StringIO()
        csv.writer(out).writerows([[c["name"] for c in t["columns"]], *[["yes" if v is True else "no" if v is False else "" if v is None else v for v in r] for r in t["rows"]]])
        ask(file, {"do": "import", "table": t["name"], "csv": out.getvalue()})
    return file


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
MONTH = re.compile(rf"^({'|'.join(MONTHS)})[a-z]*(?:,? (\d{{4}}))?$", re.I)  # "November 2026" is 2026-11.


def same(a, b):
    """Figures may differ by how they were rounded."""
    if all(isinstance(v, (int, float)) for v in (a, b)):
        return abs(a - b) <= 0.051 + 1e-9 * abs(b)
    a, b = (MONTH.sub(lambda m: f"{m[2] or HELD['today'][:4]}-{MONTHS.index(m[1].lower()[:3]) + 1:02}", str(v).strip().lower()) for v in (a, b))
    return a == b


def answered(file, question):
    """What Rattle OS answers, as rows, or nothing where it says that it doesn't know a word."""
    [a] = ask(file, {"do": "asked", "question": question, "at": HELD["today"] + "T09:00:00Z"})["answers"][:1] or [None]
    if a is None or a["unknown"]:
        return None, a
    return rows_of(file, a), a


def rows_of(file, a):
    if a.get("versus"):
        v = a["versus"]
        if v["more"] is None:  # Two figures, one for each time.
            return [[v["first"][0][:7], v["groups"][0][1]], [v["then"][0][:7], v["groups"][0][2]]]
        if not a["by"]:
            return [[(v["groups"][0][1] or 0) - (v["groups"][0][2] or 0)]]
        return [[g[0]] for g in v["groups"]]
    if a.get("groups"):
        value = 2 if a["what"] not in ("rows", "count") else 1
        if a["rank"]:
            best = a["groups"][0][value]
            return [[g[0]] for g in a["groups"] if g[value] == best]
        return [[g[0], g[value]] for g in a["groups"]]
    if a["what"] == "count":
        return [[a["different"] if a.get("distinct") else a["count"]]]
    if a["what"] != "rows":
        return [[a["sum"]["value"]]]
    rows = ask(file, {"do": "rows", "table": a["table"], "where": a["where"], "sort": a["sort"], "down": a["down"], "limit": a["few"] or 200})["rows"]
    return [r[1:] for r in rows]


def right(got, wanted):
    """The same rows in any order. A list of whole rows has what was asked for in one of its columns."""
    if got is None:
        return False
    if len(got) == 1 < len(wanted) and all(len(r) == 2 for r in wanted) and len(got[0]) in (len(wanted), 2 * len(wanted)):  # October and November beside each other, and not below.
        got = [[w[0], g] for w, g in zip(wanted, got[0][-len(wanted):])]
    if len(got) != len(wanted):
        return False
    width = len(wanted[0]) if wanted else 1

    def all_there(k):
        left = [r[k:k + width] for r in got]
        for w in wanted:
            i = next((i for i, r in enumerate(left) if len(r) == len(w) and all(same(a, b) for a, b in zip(r, w))), None)
            if i is None:
                return False
            left.pop(i)
        return True
    return any(all_there(k) for k in range(max((len(r) for r in got), default=1) if width == 1 else 1))


def say(model, request):
    body = json.dumps({"model": model, "stream": False, **request}).encode()
    with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/chat", body, {"Content-Type": "application/json"}), timeout=300) as r:
        return json.loads(r.read())["message"]["content"]


def asked(file, model, question):
    """Rattle OS by itself where it knows every word, else by the query that a model writes and Rattle OS checks."""
    got, more = answered(file, question)
    if got is not None:
        return got, more, "alone"
    try:
        said = read(lambda request: say(model, request), lambda given: ask(file, given, seconds=20), question, HELD["today"] + "T09:00:00Z")
    except (ValueError, OSError) as error:
        return None, {"sql": str(error), "form": getattr(error, "sql", None)}, "model"
    if "missing" in said:
        return None, {"sql": f"missing: {said['missing']}"}, "model"
    return said["answer"]["rows"], {**said["answer"], "form": said["sql"]}, "model"


def usual(company, model, question):
    """What tutorials do: the tables' CREATE statements, three rows of each and the question go to a model, and what it writes is run. An
    error goes back to it twice. The names are made easy for it, as tutorials have them: load_board for "Load Board" and truck_no for
    "Truck #", since a small model forgets the quotes."""
    easy = lambda name: re.sub(r"\W+", "_", name.replace("#", "no").replace("$", "usd")).strip("_").lower()
    kind = {"text": "TEXT", "whole": "INTEGER", "number": "REAL", "yes": "INTEGER", "date": "TEXT"}
    tables = "\n".join(f'CREATE TABLE {easy(t["name"])} (' + ", ".join(f'{easy(c["name"])} {kind[c["kind"]]}' for c in t["columns"]) + ");\n/* 3 rows:\n" + "\n".join("\t".join(str(v) for v in r) for r in t["rows"][:3]) + "\n*/" for t in company["tables"])
    asked = f"Given these SQLite tables:\n\n{tables}\n\nToday is {HELD['today']}. Write one SQLite query that answers the question. If the tables can't answer it, say CANNOT ANSWER. Return only the SQL.\n\nQuestion: {question}"
    db = sqlite3.connect(":memory:")
    for t in company["tables"]:
        db.execute(f'CREATE TABLE "{easy(t["name"])}"({",".join(chr(34) + easy(c["name"]) + chr(34) for c in t["columns"])})')
        db.executemany(f'INSERT INTO "{easy(t["name"])}" VALUES({",".join("?" * len(t["columns"]))})', t["rows"])
    talk = [{"role": "user", "content": asked}]
    for turn in range(3):
        text = say(model, {"messages": talk, "options": {"temperature": 0, "num_predict": 300, "num_ctx": 8192}})
        if "cannot answer" in text.lower():
            return None, text
        block = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S)
        try:
            return [list(r) for r in db.execute((block[1] if block else text).strip())], text
        except (sqlite3.Error, sqlite3.Warning) as error:
            wrong = str(error)
            talk += [{"role": "assistant", "content": text}, {"role": "user", "content": f"That query failed: {wrong}. Write it again. Return only the SQL."}]
    return wrong, text


def planted(sql, company):
    """The mistakes that small models make, one at a time, in a query that is right."""
    kinds = {t["name"]: {c["name"]: c["kind"] for c in t["columns"]} for t in company["tables"]}
    values = [sorted({r[i] for r in t["rows"] if isinstance(r[i], str)}) for t in company["tables"] for i, c in enumerate(t["columns"]) if c["kind"] in ("text", "choice")]
    called = {a: t for t, a in re.findall(r'(?:FROM|JOIN) "([^"]+)" (?!ON|WHERE|GROUP|JOIN|LEFT|ORDER)(\w+)', sql)}
    if "DISTINCT " in sql:
        yield "a row more than once", sql.replace("SELECT DISTINCT ", "SELECT ")
    if " LIMIT " not in sql:
        yield "only the first row", sql.rstrip() + " LIMIT 1"
    for m in re.finditer(r"'2026-\d\d-\d\d'", sql):
        yield "another year", sql[:m.start()] + m[0].replace("2026", "2027") + sql[m.end():]
    for m in re.finditer(r"'([^']+)'", sql):
        held = next((v for v in values if m[1] in v and len(v) > 1), None)
        if held:
            yield "another value", sql[:m.start()] + f"'{held[held.index(m[1]) - 1]}'" + sql[m.end():]
    for m in re.finditer(r"""(?: AND )(?:\w+\.)?"[^"]+"(?:=|<>|<=|>=|<|>)(?:'[^']*'|\d+)(?= AND |\)|\s*$| GROUP| ORDER)|(?<=WHERE )(?:\w+\.)?"[^"]+"(?:=|<>|<=|>=|<|>)(?:'[^']*'|\d+) AND """, sql):
        if not re.search(r"BETWEEN \S+$", sql[:m.start()]):
            yield "a condition left out", sql[:m.start()] + sql[m.end():]
    for m in re.finditer(r'(\w+)\."([^"]+)"=(\w+)\."([^"]+)"', sql):
        table = kinds.get(called.get(m[1]), {})
        other = next((c for c in table if c != m[2] and table[c] in ("text", "whole") and table[c] == table.get(m[2])), None)
        if other and m[1] != m[3]:
            yield "tables joined by the wrong column", sql[:m.start()] + f'{m[1]}."{other}"={m[3]}."{m[4]}"' + sql[m.end():]
    for m in re.finditer(r"(?<=[\)\"])(?:>=|<=|>|<)(\d+)\b", sql):
        yield "another number", sql[:m.start(1)] + str(int(m[1]) + 3) + sql[m.end(1):]
    for m in re.finditer(r'COUNT\(DISTINCT ', sql):
        yield "a row more than once", sql[:m.start()] + "COUNT(" + sql[m.end():]


def check(loud, halves):
    """How many of the mistakes that are planted in right queries come through to a person."""
    found, fine, of = {}, 0, 0
    for company in HELD["companies"]:
        if halves and company["half"] not in halves:
            continue
        with tempfile.TemporaryDirectory() as folder:
            file = made(company, folder)
            raw = sqlite3.connect(f"file:{file}?mode=ro", uri=True)
            for q in company["questions"]:
                if q["sql"] is None:
                    continue
                look = lambda sql: ask(file, {"do": "query", "sql": sql, "question": q["ask"], "strict": True, "at": HELD["today"] + "T09:00:00Z"}, seconds=20)  # noqa: B023, E731
                of += 1
                try:
                    whole = look(q["sql"])
                    fine += right(whole["rows"], q["answer"])
                except ValueError:
                    whole = {"left": []}
                for kind, sql in planted(q["sql"], company):
                    try:
                        if right([list(r) for r in raw.execute(sql).fetchmany(5000)], q["answer"]):
                            continue  # It makes no difference here.
                    except sqlite3.Error:
                        continue
                    n = found.setdefault(kind, dict.fromkeys(("put right", "stopped", "named", "through"), 0))
                    try:
                        a = look(sql)
                        how = "put right" if right(a["rows"], q["answer"]) else "named" if set(a["left"]) - set(whole["left"]) else "through"
                    except ValueError:
                        how = "stopped"
                    n[how] += 1
                    if loud and how == "through":
                        print("  ", kind, "|", q["ask"], "|", sql)
    print(f"{fine} of {of} right queries are read and give the right answer.")
    for kind, n in [*sorted(found.items()), ("all", {k: sum(n[k] for n in found.values()) for k in ("put right", "stopped", "named", "through")})]:
        print(f"  {kind}: {sum(n.values())} planted, {n['put right']} put right, {n['stopped']} stopped with the reason, {n['named']} let through with the missing word named, {n['through']} let through")


def main(words):
    if "check" in words:
        return check("-v" in words, [w for w in words if w in {c["half"] for c in HELD["companies"]}])
    loud = "-v" in words
    halves = [w for w in words if w in {c["half"] for c in HELD["companies"]}]
    model = next((w for w in words if ":" in w), None)
    for company in HELD["companies"]:
        if halves and company["half"] not in halves:
            continue
        with tempfile.TemporaryDirectory() as folder:
            file = made(company, folder)
            good = wrong = silent = refused = 0
            asks = company["questions"]
            began, doubts = time.time(), [0, 0]
            for q in asks:
                who = "alone"
                if model and "usual" in words:
                    got, more = usual(company, model, q["ask"])
                elif model:
                    got, more, who = asked(file, model, q["ask"])
                else:
                    got, more = answered(file, q["ask"])
                failed = isinstance(got, str)
                if q["sql"] is None:
                    ok = got is None or failed
                    refused += ok
                else:
                    ok = not failed and right(got, q["answer"])
                    good += ok
                    silent += not ok and (got is None or failed)
                if not ok and got is not None and not failed:
                    wrong += 1
                if who == "model" and got is not None and more.get("left"):
                    doubts[ok] += 1
                if loud:
                    said = more if not isinstance(more, dict) else (more.get("unknown") and f"doesn't know {more['unknown']}") or f"{more['sql']} left: {more.get('left')} {json.dumps(more.get('form'))}"
                    print("ok   " if ok else "WRONG" if got is not None and not failed else "no   ", q["ask"], "" if ok and not "-vv" in words else f"\n        got {str(got)[:160]}\n        for {str(q.get('answer'))[:160]}\n        {str(said)[:700]}")
            known = sum(q["sql"] is not None for q in asks)
            print(f"{company['name']} ({company['half']}): {good} of {known} right, {silent} not answered, {wrong} wrong. {refused} of {len(asks) - known} that can't be answered are refused. {(time.time() - began) / len(asks) * 1000:.0f} ms each"
                  + (f". Words that it had no use for were named beside {doubts[0]} of the wrong and {doubts[1]} of the right answers" if model and "usual" not in words else ""))


if __name__ == "__main__":
    main(sys.argv[1:])
