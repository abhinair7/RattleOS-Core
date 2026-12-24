"""A backup is worth something only if what went into it was still the company's own."""

import base64
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

from apps import business, clean, store


class CleanTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "company.sqlite"
        business.start(self.file, "Test", sample=True)
        self.first = store.backup(self.file).name

    def straight(self, *statements):
        """Write to the file as another program would, past RattleOS."""
        with closing(sqlite3.connect(self.file)) as db:
            db.create_function("lock", 1, lambda v: v if v is None else base64.b64encode(os.urandom(max(12, len(str(v))))).decode())
            for s in statements:
                db.execute(s)
            db.commit()

    def copy(self):
        name = store.backup(self.file).name
        return next(c for c in store.backups(self.file) if c["name"] == name)

    def test_a_normal_day_is_clean(self):
        business.run(self.file, "add_customer", {"name": "Ada"})
        now = self.copy()
        self.assertEqual((now["odd"], now["clean"]), (None, True))

    def test_what_was_written_past_rattleos_is_certain(self):
        self.straight("UPDATE customers SET phone='1' WHERE id=1")
        said = self.copy()["odd"]
        self.assertEqual(said, ["1 row changed in customers, and the change log has no entry for it. Something other than RattleOS wrote to the file."])
        self.assertEqual(store.verify(self.file)["customers"], store.verify(store.folder(self.file) / self.first)["customers"])  # The file itself is whole, so only this check sees it.

    def test_encrypted_records_are_seen_among_normal_work(self):
        self.straight("UPDATE orders SET day=lock(day)", "UPDATE customers SET name=lock(name), email=lock(email)")
        business.run(self.file, "add_customer", {"name": "Ada"})
        said = " ".join(self.copy()["odd"])
        self.assertIn("The text in customers no longer reads like yours. It looks encrypted.", said)
        self.assertIn("The text in orders", said)

    def test_a_table_that_was_emptied_is_seen(self):
        self.straight("DELETE FROM readings WHERE id>5")
        business.run(self.file, "add_customer", {"name": "Ada"})
        self.assertRegex(self.copy()["odd"][0], r"rows are gone from measurements\.")

    def test_a_rewritten_log_is_seen(self):
        other = self.file.with_name("other.sqlite")
        business.start(other, "Test", sample=True)
        os.replace(other, self.file)
        store.verify(self.file)  # Whole, with a log that adds up. It is just not this company's.
        self.assertIn("isn't the one that the last clean copy had", self.copy()["odd"][0])

    def test_the_clean_copy_stays_however_many_follow(self):
        self.straight("DELETE FROM readings WHERE id>5")
        for _ in range(store.RECENT + 5):
            store.backup(self.file)
        held = store.backups(self.file)
        self.assertEqual([c["name"] for c in held if c["clean"]], [self.first])
        self.assertTrue(all(c["odd"] for c in held if not c["clean"]))
        store.restore(self.file, self.first)
        self.assertIsNone(self.copy()["odd"])
        self.assertGreater(store.verify(self.file)["readings"], 5)

    def test_a_person_can_say_that_it_was_them(self):
        def dearer():
            self.straight("UPDATE materials SET stock=stock+1")
            business.run(self.file, "add_customer", {"name": f"Firm {time.time_ns()}"})
        dearer()
        now = self.copy()
        self.assertRegex(now["odd"][0], r"rows in materials changed at once, with 1 entry by people\.")
        clean.agree(store.folder(self.file), now["name"])
        self.assertIsNone(next(c for c in store.backups(self.file) if c["name"] == now["name"])["odd"])
        dearer()
        self.assertIsNone(self.copy()["odd"])  # What happened once with a person's yes isn't asked again.

    def test_what_is_found_reaches_a_person(self):
        """Within minutes, before the next copy, and only for files that have copies of their own."""
        from launcher.care import Care
        from launcher import bases
        home = self.file.parent
        business.run(self.file, "add_customer", {"name": "Ada"})
        with closing(sqlite3.connect(home / "documents.sqlite")) as db:
            db.execute("CREATE TABLE changes(id INTEGER PRIMARY KEY, at, who, operation, arguments, result, hash)")
            db.commit()
        care = Care(home, self.file, bases.Bases(home, None))
        care.round(everything=True)
        self.assertEqual([s["odd"] for s in care.view()["stores"]], [[], []])
        self.straight("UPDATE customers SET email=lock(email)")
        care.round(everything=True)
        self.assertEqual([bool(s["odd"]) for s in care.view()["stores"]], [True, False])

    def test_it_is_quick(self):
        began = time.perf_counter()
        clean.judge(store.folder(self.file), self.file)
        self.assertLess(time.perf_counter() - began, 1)


if __name__ == "__main__":
    unittest.main()
