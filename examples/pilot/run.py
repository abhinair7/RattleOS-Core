#!/usr/bin/env python3
"""Run a synthetic evaluation using the same retrieval code as the RattleOS desktop."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
from contextlib import closing

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from apps import pilot, search  # noqa: E402


def run():
    data = json.loads((HERE / "cases.json").read_text())
    reports = []
    for domain in data["domains"]:
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                CREATE TABLE documents(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
                CREATE TABLE pages(document INTEGER NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY(document,page));
            """ + search.SCHEMA)
            names = {}
            for doc in domain["documents"]:
                names[doc["id"]] = doc["name"]
                db.execute("INSERT INTO documents VALUES (?,?)", (doc["id"], doc["name"]))
                db.execute("INSERT INTO pages VALUES (?,1,?)", (doc["id"], doc["text"]))
                search.index(db, doc["id"])
            reports.append({"domain": domain["name"], **pilot.evaluate(db, names, domain["cases"])})
    return {"description": data["description"], "domains": reports}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print complete per-case evidence as JSON")
    args = parser.parse_args()
    result = run()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(result["description"])
        for r in result["domains"]:
            print(f'{r["domain"]}: top 3 RattleOS {r["retrieval_hits"]}/{r["answerable"]}, BM25 {r["bm25_hits"]}/{r["answerable"]}; supported {r["supported"]}/{r["answerable"]}; abstained {r["abstained"]}/{r["unanswerable"]}; review {r["review"]}; extraction P95 {r["p95_ms"]["answer_ms"]} ms')
