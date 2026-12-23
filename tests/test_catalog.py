"""Human catalog, independently of a model, under an isolated company home."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from apps import business, store
from launcher import gateway
from launcher.desk import Desk
from launcher.policy import Policy


class Catalog(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name).resolve()
        profiles = patch.object(gateway, "PROFILES", home / "profiles")
        profiles.start()
        self.addCleanup(profiles.stop)
        self.d = Desk(home, Policy(True), list, None)
        self.addCleanup(self.d.close)
        self.d.start({"name": "Mill", "currency": "EUR"})

    def view(self):
        return self.d.get("/api/desk/catalog")

    def test_tables_and_freshness(self):
        data = self.view()
        tables = {r["name"]: r for r in data["items"] if r["kind"] == "Table"}
        self.assertEqual(set(tables), {t["name"] for t in self.d.bench.schema()["tables"]})
        for row in tables.values():
            self.assertTrue(all(row[k] for k in ("meaning", "owner", "at", "unit", "access", "fields")))
            self.assertNotEqual(row["meaning"], "Company table")
        self.assertIn("EUR", tables["invoices"]["unit"])
        self.assertIn("On time and complete", data["definitions"])
        business.run(self.d.file, "add_customer", {"name": "Private customer"})
        copy = store.backup(self.d.file)
        latest = self.view()
        self.assertNotIn("Private customer", str(latest))
        self.assertIn(copy.name, str(latest))
        self.assertEqual(next(r["count"] for r in latest["items"] if r["name"] == "customers"), 1)

    def test_documents_and_permissions(self):
        docs = self.d.documents
        text = b"Do not index this secret in the catalog."
        ident = docs.add("Process.txt", BytesIO(text), len(text))["added"]
        def row():
            return next(r for r in self.view()["items"] if r.get("document") == ident)
        self.assertIn("assistant", row()["access"])
        self.assertNotIn("secret", str(self.view()))
        docs.govern({"id": ident, "stays": True, "apps": []})
        self.assertIn("no apps", row()["access"])
        self.assertNotIn("catalog", business.OPERATIONS)
        docs.remove({"id": ident})
        self.assertNotIn("Process.txt", str(self.view()))

    def test_personal_tables_and_exports(self):
        bases = self.d.bases
        made = bases.create({"name": "Inspection", "tables": [{"name": "Parts", "columns": [{"name": "Length (mm)", "kind": "number"}]}]})
        bases.do({"id": made["id"], "do": "export", "format": "csv"})
        rows = self.view()["items"]
        self.assertEqual(next(r["unit"] for r in rows if r["name"] == "Inspection / Parts"), "mm")
        self.assertTrue(any(r["kind"] == "Export" for r in rows))
