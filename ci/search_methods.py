"""Offline comparison of first-page retrieval on the existing shop fixtures."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps import search
from launcher.evals import fair


def compare(db, documents, cases):
    questions = [{"id": i, "from": case[1]} for i, case in enumerate(cases)]
    methods = []
    for method in ("current", "bm25", "likelihood"):
        answers = []
        for query, document, page, *required in cases:
            hits = search.search(db, query, documents, limit=1, method=method)
            right = bool(hits and (hits[0]["document"], hits[0]["page"]) == (document, page)
                         and all(text in hits[0]["text"] for text in required))
            answers.append({"right": right, "silent": not hits})
        methods.append({"name": method, "answers": answers})
    return fair(questions, methods, cost=1)


if __name__ == "__main__":
    data = json.loads((ROOT / "tests/search_cases.json").read_text())
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("CREATE TABLE pages(document INTEGER, page INTEGER, text TEXT);" + search.SCHEMA)
        visible = []
        for ident, name, pages in data["documents"]:
            db.executemany("INSERT INTO pages VALUES(?,?,?)", [(ident, n, t) for n, t in enumerate(pages, 1)])
            search.index(db, ident)
            visible.append(ident)
        result = compare(db, visible, data["holdout"] + data["field_holdout"])
        if result is None:
            raise SystemExit("Build the local engine first.")
        print(json.dumps(result, indent=2))
