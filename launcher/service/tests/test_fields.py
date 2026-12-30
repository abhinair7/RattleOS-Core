import sqlite3

from service.fields import fields, sql


def test_what_was_invented_is_counted_by_itself():
    said = fields([{"total": "$1,200.00", "due": "2027-01-05", "tax": "19", "id": "007"}, {"total": "90", "due": None, "tax": None, "id": "7"}],
                  [{"total": 1200, "due": "2027-01-06", "tax": None, "id": "007"}, {"total": 90, "due": "2027-02-01", "tax": None, "id": "007"}])
    assert said["total"] == {"right": 2, "wrong": 0, "missing": 0, "invented": 0}
    assert said["due"] == {"right": 0, "wrong": 1, "missing": 1, "invented": 0}
    assert said["tax"] == {"right": 1, "wrong": 0, "missing": 0, "invented": 1}
    assert said["id"] == {"right": 1, "wrong": 1, "missing": 0, "invented": 0}


def test_sql_is_judged_by_its_rows(tmp_path):
    file = tmp_path / "shop.sqlite"
    with sqlite3.connect(file) as db:
        db.executescript("CREATE TABLE orders(id INTEGER, shop TEXT, total INTEGER); INSERT INTO orders VALUES (1, 'north', 5), (2, 'south', 7), (3, 'north', 9);")
    right = "SELECT shop, sum(total) FROM orders GROUP BY shop"
    assert sql(file, "SELECT o.shop, total(o.total) AS t FROM orders o GROUP BY 1 ORDER BY 2 DESC", right) == ""
    assert "1 rows instead of 2" in sql(file, "SELECT shop, sum(total) FROM orders", right) and "other values" in sql(file, "SELECT shop, max(total) FROM orders GROUP BY shop", right)
    assert "no such column" in sql(file, "SELECT town FROM orders", right) and sql(file, right + " ORDER BY 2", right + " ORDER BY 2 DESC", ordered=True) != ""
    assert all("not authorized" in sql(file, query, right) for query in (f"ATTACH DATABASE '{file}' AS other", "PRAGMA query_only = 0", "CREATE TEMP TABLE x(a)"))
    assert sql(file, "DELETE FROM orders", right).startswith("It fails") and "interrupted" in sql(file, "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT max(x) FROM n", right)
    assert sqlite3.connect(file).execute("SELECT count(*) FROM orders").fetchone() == (3,)
