import json
import sqlite3

import pytest

from service.metrics import Asked, Metrics

AGREED = [{"name": "Revenue", "means": "Paid invoices without tax, by the day of payment.", "sql": "SELECT coalesce(sum(net), 0) FROM invoices WHERE paid BETWEEN :since AND :until", "unit": "USD", "owner": "Ana", "also": ["Turnover"]},
          {"name": "Invoices", "means": "All that were written, paid or not.", "sql": "SELECT count(*) FROM invoices", "unit": "invoices", "owner": "Ben"}]


def metrics(folder, agreed):
    with sqlite3.connect(folder / "shop.sqlite") as db:
        db.executescript("CREATE TABLE IF NOT EXISTS invoices(net INTEGER, paid TEXT); DELETE FROM invoices; INSERT INTO invoices VALUES (100, '2026-11-02'), (50, '2026-12-02'), (70, NULL);")
    (folder / "metrics.json").write_text(json.dumps(agreed))
    return Metrics(folder / "metrics.json", folder / "shop.sqlite")


def test_the_same_number_under_each_of_its_names(tmp_path):
    held = metrics(tmp_path, AGREED)
    assert held.value(Asked(name="revenue"))["value"] == held.tool().run(Asked(name=" Turnover "))["value"] == 150
    assert held.value(Asked(name="Revenue", since="2026-12-01"))["value"] == 50
    with pytest.raises(LookupError) as said:
        held.value(Asked(name="profit"))
    assert "Revenue, Invoices" in str(said.value)


def test_what_is_wrong_is_found_at_the_start(tmp_path):
    for wrong in ({"also": ["Invoices"]}, {"sql": "SELECT net FROM invoices"}, {"sql": "SELECT count(*) FROM orders"}, {"sql": "DELETE FROM invoices"}):
        with pytest.raises((ValueError, sqlite3.Error)):
            metrics(tmp_path, [{**AGREED[0], **wrong}, AGREED[1]])


def test_the_words_go_to_other_programs(tmp_path):
    said = metrics(tmp_path, [{**AGREED[0], "means": 'What is "paid".'}]).turtle()
    assert '<urn:company:metric:revenue> a skos:Concept' in said and 'skos:altLabel "Turnover"' in said and 'skos:definition "What is \\"paid\\"."' in said
