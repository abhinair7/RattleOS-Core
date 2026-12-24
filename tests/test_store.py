"""The records survive a killed process, an altered log is noticed, and a backup really comes back."""

from contextlib import closing
from pathlib import Path
import random
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from apps import business, store

ROOT = Path(__file__).resolve().parents[1]
WRITER = """
import sys
from apps import business
n = int(sys.argv[2])
while True:
    business.run(sys.argv[1], "add_customer", {"name": f"Firm {n}"})
    print(n, flush=True)  # Said only after the change is in.
    n += 1
"""


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.file = Path(self.folder.name) / "company.sqlite"

    def begin(self):
        business.start(self.file, "Test", sample=False)

    def names(self):
        return {c["name"] for c in business.run(self.file, "customers", {})}

    def test_a_killed_process_loses_nothing_that_it_reported(self):
        self.begin()
        pick, told, n = random.Random(3), set(), 1
        for _ in range(12):
            child = subprocess.Popen([sys.executable, "-c", WRITER, str(self.file), str(n)], cwd=ROOT, stdout=subprocess.PIPE, text=True)
            first = child.stdout.readline()
            time.sleep(pick.uniform(0, .08))
            child.send_signal(signal.SIGKILL)
            said = [int(first)] + [int(line) for line in child.stdout.read().split("\n")[:-1]]
            child.wait()
            child.stdout.close()
            told |= {f"Firm {i}" for i in said}
            held = self.names()
            self.assertLessEqual(told, held)
            self.assertLessEqual(len(held - told), 12)  # At most the one change that was in but not yet reported, each time.
            counts = store.verify(self.file)
            self.assertEqual(counts["changes"], counts["customers"] + 1)  # Each change and its log entry came together.
            n = max(int(name.split()[1]) for name in held) + 1

    def test_who_reads_never_makes_a_write_fail(self):
        """With SQLite's read-only mode, two of a hundred of these writes failed on a Mac."""
        with closing(sqlite3.connect(self.file)) as db, db:
            db.execute("CREATE TABLE t(a)")
        end, wrote, failed = time.time() + 2, [], []

        def read():
            while time.time() < end:
                with closing(store.reading(self.file)) as db:
                    db.execute("SELECT count(*) FROM t").fetchone()
        readers = [threading.Thread(target=read) for _ in range(2)]
        for r in readers:
            r.start()
        while time.time() < end:
            with closing(sqlite3.connect(self.file, timeout=10)) as db:
                try:
                    with db:
                        db.execute("INSERT INTO t VALUES(1)")
                    wrote.append(1)
                except sqlite3.Error as error:
                    failed.append(str(error))
        for r in readers:
            r.join()
        self.assertEqual(failed, [])
        self.assertGreater(len(wrote), 50)
        with closing(store.reading(self.file)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM t").fetchone()[0], len(wrote))
            with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                db.execute("INSERT INTO t VALUES(2)")
        with self.assertRaises(sqlite3.OperationalError):
            store.reading(self.file.with_name("nothing.sqlite"))  # And it never makes a file.

    def test_the_log_can_only_grow_and_shows_tampering(self):
        self.begin()
        business.run(self.file, "add_customer", {"name": "Ada"})
        business.run(self.file, "add_customer", {"name": "Grace"}, who="assistant")
        with closing(business.connect(self.file)) as db:
            self.assertEqual([r["who"] for r in business.rows(db, "SELECT who FROM changes ORDER BY id")], ["person", "person", "assistant"])
            for attack in ("DELETE FROM changes WHERE id=2", "UPDATE changes SET who='person'"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(attack)
            db.execute("DROP TRIGGER changes_stay")
            db.execute("UPDATE changes SET who='person' WHERE id=3")
        with self.assertRaisesRegex(store.Damaged, "entry 3"):
            store.verify(self.file)

    def test_a_refused_change_leaves_no_entry(self):
        self.begin()
        business.run(self.file, "add_customer", {"name": "Ada"})
        with self.assertRaises(business.Refused):
            business.run(self.file, "add_customer", {"name": "Ada"})
        self.assertEqual(store.verify(self.file)["changes"], 2)

    def test_a_backup_comes_back_and_keeps_what_was_there(self):
        self.begin()
        business.run(self.file, "add_customer", {"name": "Ada"})
        made = store.backup(self.file)
        self.assertEqual(made.stat().st_mode & 0o777, 0o600)
        business.run(self.file, "add_customer", {"name": "Grace"})
        kept = store.restore(self.file, made.name)["kept"]
        self.assertEqual(self.names(), {"Ada"})
        store.restore(self.file, kept)
        self.assertEqual(self.names(), {"Ada", "Grace"})

    def test_damaged_records_are_set_aside_and_replaced(self):
        self.begin()
        business.run(self.file, "add_customer", {"name": "Ada"})
        made = store.backup(self.file)
        self.file.write_bytes(self.file.read_bytes()[:4096] + b"\xff" * 40960)
        with self.assertRaises(store.Damaged):
            store.verify(self.file)
        kept = store.restore(self.file, made.name)["kept"]
        self.assertTrue((self.file.parent / kept).is_file())
        self.assertEqual(self.names(), {"Ada"})

    def test_a_damaged_backup_is_never_restored(self):
        self.begin()
        made = store.backup(self.file)
        made.write_bytes(made.read_bytes()[:4096] + b"\xff" * 40960)
        with self.assertRaises(store.Damaged):
            store.restore(self.file, made.name)
        store.verify(self.file)
        for name in ("../company.sqlite", "20260101-000000-abcd.sqlite", None):
            with self.assertRaises(ValueError):
                store.restore(self.file, name)

    def test_an_older_file_is_backed_up_and_upgraded(self):
        with closing(sqlite3.connect(self.file)) as db:
            db.executescript(business.SCHEMA)
            db.execute("INSERT INTO company VALUES(1,'Old','USD',0,0)")
            db.commit()
        with closing(business.connect(self.file)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(business.MIGRATIONS))
            self.assertEqual(business.company(db)["name"], "Old")
        self.assertEqual(len(store.backups(self.file)), 1)

    def test_a_newer_file_is_left_alone(self):
        self.begin()
        with closing(sqlite3.connect(self.file)) as db:
            db.execute("PRAGMA user_version=99")
        with self.assertRaisesRegex(store.Damaged, "newer"):
            business.connect(self.file)

    def test_old_copies_thin_out(self):
        place = store.folder(self.file)
        place.mkdir()
        for day in range(1, 29):
            for hour in range(3):
                (place / f"2026{1 + day // 40:02}{day:02}-{hour:02}0000-abcd.sqlite").touch()
        store.thin(place)
        self.assertEqual(len(store.backups(self.file)), store.RECENT)


if __name__ == "__main__":
    unittest.main()
