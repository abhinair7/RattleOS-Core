"""Export the small public benchmark from a local install of abhinair7/messy-erp."""
import csv
from pathlib import Path
import sqlite3
import tempfile


def export(folder, generator):
    with tempfile.TemporaryDirectory() as scratch:
        path = generator.generate(Path(scratch) / "test.db",
                                  generator.Config(seed=7, n_parts=40, history_days=60, rate=.1))
        con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            for name in ("parts", "inventory", "purchase_orders", "sales"):
                result = con.execute("SELECT * FROM " + name + " ORDER BY 1")
                with (folder / (name + ".csv")).open("x", newline="", encoding="utf-8") as output:
                    writer = csv.writer(output, lineterminator="\n")
                    writer.writerow(c[0] for c in result.description)
                    writer.writerows(result)
            return con.execute("SELECT kind, table_name, record_key FROM _truth_issues").fetchall()
        finally:
            con.close()


if __name__ == "__main__":
    import importlib
    # Do not write an answer key into the exported tables.
    export(Path.cwd(), importlib.import_module("messyerp.generate"))
