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
        """Write to the file as another program would, past Rattle OS."""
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
        self.assertEqual(said, ["1 row changed in customers, and the change log has no entry for it. Something other than Mello wrote to the file."])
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

    def test_a_table_a_column_or_a_rule_that_is_gone_is_certain(self):
        for change, words in (("DROP TABLE readings", "Gone from the file: the index readings_of, the table measurements. Mello didn't do that."),
                              ("ALTER TABLE machines DROP COLUMN rate", "Gone from the file: the column rate of machines. Mello didn't do that."),
                              ("DROP TRIGGER changes_stay", "Gone from the file: the trigger changes_stay. Mello didn't do that."),
                              ("CREATE TRIGGER quiet AFTER INSERT ON orders BEGIN DELETE FROM lines; END", "New in the file: the trigger quiet. Mello didn't do that."),
                              ("CREATE TABLE ransom(note TEXT)", "New in the file: the table ransom. Mello didn't do that.")):
            self.straight(change)
            for more in (0, 1):  # Ordinary work beside it changes nothing about that.
                if more:
                    business.run(self.file, "add_customer", {"name": f"Firm {time.time_ns()}"})
                self.assertIn(words, clean.judge(store.folder(self.file), self.file), change)
            store.restore(self.file, self.first)
            self.assertEqual(clean.judge(store.folder(self.file), self.file), [], change)

    def test_an_update_and_a_persons_own_tables_are_no_finding(self):
        from launcher import bases
        old = self.file.parent / "earlier" / "company.sqlite"
        old.parent.mkdir()
        with closing(store.open_file(old, business.MIGRATIONS[:4])):
            pass
        store.backup(old)
        clean.keep(store.folder(old), {"last": store.backups(old)[0]["name"]})
        with closing(store.open_file(old, business.MIGRATIONS)):
            pass
        self.assertEqual(clean.judge(store.folder(old), old), [])
        # An update is no cover for anything else, and neither is a number that somebody wrote into the file.
        with closing(sqlite3.connect(old)) as db:
            db.executescript("CREATE TRIGGER quiet AFTER INSERT ON orders BEGIN DELETE FROM lines; END; CREATE TABLE sqlite5(a);")
        self.assertEqual(clean.judge(store.folder(old), old), ["New in the file: the trigger quiet, the table sqlite5. Mello didn't do that."])
        self.straight("PRAGMA user_version=99")
        self.assertEqual(clean.judge(store.folder(self.file), self.file), ["Changed in the file itself: the version number. Mello didn't do that."])
        own = bases.Bases(self.file.parent / "own", None)
        made = own.do({"do": "create", "name": "Tools", "tables": [{"name": "Tools", "columns": [{"name": "Name", "kind": "text"}]}]})
        file = own.file(made["id"])
        store.backup(file)
        own.do({"do": "table", "id": made["id"], "table": {"name": "Loans", "columns": [{"name": "Who", "kind": "text"}]}})
        own.do({"do": "column", "id": made["id"], "table": "Tools", "column": {"name": "Place", "kind": "text"}})
        self.assertEqual(clean.judge(store.folder(file), file), [])
        with closing(sqlite3.connect(file)) as db:
            db.execute("CREATE TABLE planted(a)")
            db.commit()
        self.assertIn("the table planted", " ".join(clean.judge(store.folder(file), file)))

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
        folder = store.folder(self.file)
        # A yes counts for what was shown. What came after it, or nothing at all, isn't taken along.
        self.straight("DELETE FROM readings WHERE id>5")
        later = self.copy()
        for name, seen in ((later["name"], store.seen(now["odd"])["seen"]), (later["name"], None), (now["name"], "")):
            with self.assertRaisesRegex(ValueError, "More changed since you looked"):
                clean.agree(folder, name, seen)
        self.assertEqual(clean.held(folder)["last"], self.first)
        clean.agree(folder, now["name"], store.seen(now["odd"])["seen"])
        self.assertTrue(next(c for c in store.backups(self.file) if c["name"] == later["name"])["odd"])
        store.restore(self.file, now["name"])
        self.assertIsNone(next(c for c in store.backups(self.file) if c["name"] == now["name"])["odd"])
        dearer()
        self.assertIsNone(self.copy()["odd"])  # What happened once with a person's yes isn't asked again.

    def test_what_is_found_reaches_a_person(self):
        """Within minutes, before the next copy, and only for files that have copies of their own."""
        from launcher.care import Care
        from launcher.heads import Heads
        from launcher import bases
        home = self.file.parent
        business.run(self.file, "add_customer", {"name": "Ada"})
        with closing(sqlite3.connect(home / "documents.sqlite")) as db:
            db.execute("CREATE TABLE changes(id INTEGER PRIMARY KEY, at, who, operation, arguments, result, hash)")
            db.commit()
        Heads(home).note("owner", "Who owes us money?", True)  # It lies beside the records, and was once compared with their copy.
        care = Care(home, self.file, bases.Bases(home, None))
        care.round(everything=True)
        self.assertEqual([(s["id"], s["odd"]) for s in care.view()["stores"]], [("company", []), ("heads", []), ("documents", [])])
        Heads(home).note("owner", "And who is late?", True)
        care.held["heads"] = {"checked": time.time(), "stamp": care.stamp(home / "heads.sqlite"), "odd": ["The file was swapped."]}  # What an older version wrote down by mistake.
        care.round()
        notes = next(s for s in care.view()["stores"] if s["id"] == "heads")
        self.assertEqual((notes["odd"], notes["copies"]), ([], 1))
        self.assertNotEqual(store.folder(home / "heads.sqlite"), store.folder(self.file))
        self.straight("UPDATE customers SET email=lock(email)")
        care.round(everything=True)
        self.assertEqual([bool(s["odd"]) for s in care.view()["stores"]], [True, False, False])

    def test_it_is_quick(self):
        began = time.perf_counter()
        clean.judge(store.folder(self.file), self.file)
        self.assertLess(time.perf_counter() - began, 1)


if __name__ == "__main__":
    unittest.main()
