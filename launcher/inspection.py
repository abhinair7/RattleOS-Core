"""Is what the Builder made what was agreed? The table is read back from its file, beside what the app says about it.

A workflow is only compared with the plan here. It never runs to be checked, since it may change something.
"""

import csv
import io
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from apps.store import reading


@dataclass(frozen=True)
class Acceptance:
    name: str
    columns: tuple
    count: int
    workflow: str

    @classmethod
    def before(cls, table, data, flow, there=None):
        """`there` is how many rows a table has that was here before."""
        count = there or 0
        if data:
            data = data.lstrip("\ufeff")
            first = data.split("\n", 1)[0]
            # The same rule as in engine/src/base.rs: the separator that the first line uses most.
            csv.field_size_limit(2 ** 31 - 1)
            records = csv.reader(io.StringIO(data, newline=""), delimiter=max(",;\t", key=first.count))
            next(records, None)
            count = sum(any(cell.strip() for cell in row) for row in records)
        return cls(table["name"] if table else "", tuple(c["name"] for c in table["columns"]) if table else (),
                   count, json.dumps(flow, sort_keys=True))

    def inspect(self, desk, made):
        base = made["base"] or {}
        expected = json.loads(self.workflow.replace('"$BASE"', json.dumps(base.get("id"))))
        if made["flow"] != expected:
            return "The workflow differs from the agreed steps. Compare the plan with the workflow."
        if not self.name:
            return ""
        if base.get("table") != self.name:
            return "The table name differs from the plan. Open Databases to check it."
        try:
            file = desk.bases.file(base["id"])
            if desk.bases.away(file):
                return "The database moved during inspection. Check its current location."
            # Open the new file independently, without trusting the builder's row count.
            with closing(reading(file, 3)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("BEGIN")
                if json.loads(db.execute("SELECT held FROM about").fetchone()[0]).get("moved"):
                    return "The database moved during inspection. Check its current location."
                table = '"' + self.name.replace('"', '""') + '"'
                rows = db.execute(f"SELECT * FROM {table} ORDER BY id LIMIT 1")
                if tuple(c[0] for c in rows.description[1:]) != self.columns:
                    return "The saved columns differ from the plan. Compare the table headings."
                first = rows.fetchone()
                count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            read = desk.bases.do({"do": "rows", "id": base["id"], "table": self.name, "limit": 1})
            if count != self.count or count != read["total"] or count != base.get("rows"):
                return f"Expected {self.count} rows. The database has {count} and the app reports {read['total']}. Check the import."
            if [row[0] for row in read["rows"]] != ([first[0]] if first else []):
                return "The first row in the app differs from the saved table. Open Databases and check the row IDs."
        except (sqlite3.Error, ValueError, KeyError, TypeError, IndexError, RuntimeError, OSError):
            return "The saved table could not be checked. Open it in Databases before continuing."
        return ""
