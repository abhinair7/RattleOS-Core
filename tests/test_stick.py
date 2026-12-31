"""A company on a stick, with folders in place of sticks and a real disk in memory."""

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from apps import business
from launcher import bases, gateway, guard, stick

SECRET = b"Falcon costs 41.20"


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class Case(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.top = Path(held.name).resolve()
        for name, value in (("PROFILES", self.top / "profiles"), ("HIDE", [])):
            keep = patch.object(gateway, name, value)
            keep.start()
            self.addCleanup(keep.stop)
        self.addCleanup(setattr, tempfile, "tempdir", None)
        self.sticks, self.rooms, self.log = [], [], []
        self.addCleanup(lambda: [guard.wipe(r) for r in self.rooms])

    def stick(self, name):
        folder = self.top / name
        folder.mkdir(exist_ok=True)
        self.sticks.append({"name": name, "path": str(folder), "free": 1 << 40})
        return str(folder)

    def pull(self, name):
        self.sticks = [s for s in self.sticks if s["name"] != name]

    def computer(self, name="desk", known="company-test"):
        """Rattle OS on one computer. Starting again gives another one of these."""
        base = self.top / name
        base.mkdir(exist_ok=True)
        gateway.PROFILES = self.top / f"{name}-profiles"
        c = stick.Stick(base, known, lambda home: self.log.append(("opened", home)), lambda: self.log.append(("closed",)),
                        lambda given: self.log.append(("again", given["said"])), places=lambda: [dict(s) for s in self.sticks])
        c.room = self.top / f"{name}-open" if guard.MAC else Path("/dev/shm") / f"rattleos-test-{os.getpid()}-{name}"
        self.rooms.append(c.room)
        self.addCleanup(c.shut)
        return c

    def fill(self, c):
        home = c.base / "company"
        with closing(business.connect(home / "company.sqlite") if home.mkdir() is None else None) as db:
            db.execute("CREATE TABLE IF NOT EXISTS mine(a)")
            db.execute("INSERT INTO mine VALUES(?)", (SECRET.decode(),))
            db.commit()
        (home / "documents").mkdir()
        (home / "documents/price.txt").write_bytes(SECRET * 9000)
        gate = c.profile
        gate.mkdir(parents=True)
        (gate / "audit.sqlite").write_bytes(b"journal " + SECRET)
        (gate / "tools").mkdir()
        (gate / "tools/program").write_text("a tool")

    def until(self, ready, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            if ready():
                return
            time.sleep(.05)
        self.fail(f"It took too long. {self.log}")

    def made(self):
        """A company that was moved to a stick, and Rattle OS started again."""
        c = self.computer()
        self.fill(c)
        one = self.stick("one")
        c.do({"do": "make", "stick": one})
        self.until(lambda: any(e[0] == "again" for e in self.log))
        self.assertEqual(self.log[-1][1], "Your records are on two places now. Neither of them says anything by itself.")
        self.log.clear()
        return self.computer(), one

    def open(self, c):
        c.enter(c.find())
        self.assertEqual((c.trouble, c.state), (None, "open"))
        return c.room / "RattleOS/company"


class Moving(Case):
    def test_a_company_moves_to_a_stick_and_opens_only_with_it(self):
        c, one = self.made()
        self.assertTrue(c.split())
        self.assertFalse(guard.device(c.room) if guard.MAC else c.room.exists())
        # Nothing readable is on the stick, nor in this computer's part.
        for place in (Path(one), c.here):
            for file in (f for f in place.rglob("*") if f.is_file()):
                self.assertNotIn(b"Falcon", file.read_bytes(), file)
        home = self.open(c)
        self.assertEqual((home / "documents/price.txt").read_bytes(), SECRET * 9000)
        self.assertEqual((c.room / "profile/company-test/audit.sqlite").read_bytes(), b"journal " + SECRET)
        self.assertEqual((c.room / "profile/company-test/tools/program").read_text(), "a tool")  # Programs stay on this computer's disk.
        with closing(sqlite3.connect(home / "company.sqlite")) as db:
            self.assertEqual(db.execute("SELECT a FROM mine").fetchall(), [(SECRET.decode(),)])
        (home / "documents/new.txt").write_text("later")
        c.save()
        c.shut()
        self.assertFalse(home.exists())
        # Without the stick there is nothing to open.
        self.pull("one")
        self.assertIsNone(self.computer().find())
        self.sticks.append({"name": "one", "path": one, "free": 1 << 40})
        self.assertEqual((self.open(self.computer()) / "documents/new.txt").read_text(), "later")

    def test_what_fails_changes_nothing(self):
        c = self.computer()
        self.fill(c)
        before = {p: p.read_bytes() for p in c.base.rglob("*") if p.is_file()}
        with patch.object(stick.Stick, "compare", side_effect=ValueError("It didn't come back the same.")):
            c.do({"do": "make", "stick": self.stick("one")})
            self.until(lambda: any(e[0] == "again" for e in self.log))
        self.assertIn("Nothing was changed", self.log[-1][1])
        self.assertEqual({p: p.read_bytes() for p in c.base.rglob("*") if p.is_file()}, before)
        self.assertFalse((self.top / "one" / stick.FOLDER).exists())
        self.sticks[0]["free"] = 1000
        with self.assertRaisesRegex(ValueError, "free"):
            self.computer().do({"do": "make", "stick": self.sticks[0]["path"]})

    def test_the_open_folder_goes_only_once_there_is_a_spare(self):
        c, _ = self.made()
        self.open(c)
        old = c.base / "company before the stick"
        self.assertTrue((old / "documents/price.txt").is_file())
        with self.assertRaisesRegex(ValueError, "spare"):
            c.do({"do": "clean", "yes": True})
        c.do({"do": "spare", "stick": self.stick("two")})
        with self.assertRaises(ValueError):
            c.do({"do": "clean"})
        self.assertTrue(old.exists())
        said = c.do({"do": "clean", "yes": True})
        self.assertEqual((old.exists(), said["before"], said["spare"]["same"]), (False, None, True))
        left = [f for f in [*c.base.rglob("*"), *c.profile.rglob("*")] if f.is_file()]
        self.assertFalse([f for f in left if b"Falcon" in f.read_bytes()])

    def test_the_way_back(self):
        c, _ = self.made()
        (self.open(c) / "documents/new.txt").write_text("later")
        c.do({"do": "back", "yes": True})
        self.until(lambda: any(e[0] == "again" for e in self.log))
        self.assertIn("whole files", self.log[-1][1])
        self.assertEqual((c.base / "company/documents/new.txt").read_text(), "later")
        self.assertEqual((c.profile / "audit.sqlite").read_bytes(), b"journal " + SECRET)
        for folder in (c.base / "company", c.base / "company/documents"):
            self.assertEqual(folder.stat().st_mode & 0o777, 0o700, folder)
        self.assertFalse(self.computer().split())


class Using(Case):
    def test_no_tool_sees_where_the_files_came_from(self):
        c, one = self.made()
        profiles = gateway.PROFILES
        inside = self.open(c)
        self.assertEqual({p.stat().st_mode & 0o777 for p in (inside, inside / "documents")}, {0o700})
        hidden = [Path(p) for p in gateway.hidden(c.room / "RattleOS")]
        for path in (c.base / "company before the stick", c.base / "another company", c.here, profiles / c.name / "before the stick", profiles / "another", Path(one) / stick.FOLDER, c.room / "profile", c.room / "RattleOS"):
            self.assertTrue(any(h == path or h in path.parents for h in hidden), path)

    def test_another_program_only_opens_a_room_of_this_person(self):
        c, _ = self.made()
        self.open(c)
        with patch.object(stick, "room", return_value=c.room), patch.object(stick.kit, "places", return_value=[]), patch.dict(os.environ):
            self.assertEqual(stick.opened(c.base, c.name), c.room / "RattleOS")
            self.assertIn(str(c.base), gateway.HIDE)
            os.chmod(c.room, 0o755)
            with self.assertRaisesRegex(ValueError, "on a stick"):
                stick.opened(c.base, c.name)
            os.chmod(c.room, 0o700)
            fake = self.top / "fake"
            fake.symlink_to(c.room)
            with patch.object(stick, "room", return_value=fake), self.assertRaisesRegex(ValueError, "on a stick"):
                stick.opened(c.base, c.name)

    def test_pulling_the_stick_closes_everything(self):
        c, one = self.made()
        threading.Thread(target=c.watch, daemon=True).start()
        self.until(lambda: c.state == "open")
        home = c.room / "RattleOS/company"
        busy = open(home / "documents/price.txt")  # A program that still has a file open.
        self.addCleanup(busy.close)
        os.rename(one, one + " pulled")
        self.pull("one")
        self.until(lambda: any(e[0] == "again" for e in self.log), 20)
        self.assertEqual([e[0] for e in self.log], ["opened", "closed", "again"])
        self.assertFalse(home.exists())
        self.assertNotIn(str(c.room), os.environ.get("TMPDIR", ""))

    def test_what_changes_by_itself_is_saved_too(self):
        c, _ = self.made()
        threading.Thread(target=c.watch, daemon=True).start()
        self.until(lambda: c.state == "open")
        first = c.count
        (c.room / "RattleOS/company/note.txt").write_text("written by a program")
        self.until(lambda: c.count > first, 10)

    def test_when_rattleos_is_killed_the_open_files_go(self):
        c, one = self.made()
        self.open(c)
        self.assertTrue((c.room / "RattleOS/company").is_dir())
        c.guard.stdin.close()  # What the system does when a program ends, however it ends.
        c.guard.wait(30)
        self.assertFalse((c.room / "RattleOS").exists())

    def test_a_new_computer_needs_both_sticks_once(self):
        c, _ = self.made()
        (self.open(c) / "documents/new.txt").write_text("later")
        two = self.stick("two")
        c.do({"do": "spare", "stick": two})
        c.shut()
        other = self.computer("other")
        self.assertFalse(other.split())
        other.do({"do": "adopt"})
        self.assertEqual((other.trouble, other.state), (None, "open"))
        self.assertEqual((other.room / "RattleOS/company/documents/new.txt").read_text(), "later")
        (other.room / "RattleOS/company/documents/new.txt").write_text("on the other one")
        other.save()
        other.shut()
        self.pull("two")
        again = self.computer("other")
        self.assertEqual((self.open(again) / "documents/new.txt").read_text(), "on the other one")

    def test_a_computer_with_a_company_of_its_own_is_left_alone(self):
        c, _ = self.made()
        self.open(c)
        c.do({"do": "spare", "stick": self.stick("two")})
        c.shut()
        other = self.computer("other")
        self.fill(other)
        with self.assertRaisesRegex(ValueError, "a company of its own"):
            other.do({"do": "adopt"})

    def test_a_lost_stick_is_replaced_from_the_spare(self):
        c, one = self.made()
        self.open(c)
        c.do({"do": "spare", "stick": self.stick("two")})
        c.shut()
        lost = self.top / "lost"
        shutil.copytree(one, lost)
        self.pull("one")
        c = self.computer()
        self.open(c)
        self.assertEqual(c.view()["with"], "ca")
        c.do({"do": "renew", "stick": self.stick("three")})
        (c.room / "RattleOS/company/after.txt").write_text("new")
        c.save()
        c.shut()
        # Whoever has the lost one can open nothing with it, not even with this computer.
        self.sticks = [{"name": "lost", "path": str(lost), "free": 1 << 40}]
        self.assertIsNone(self.computer().find())
        self.sticks = [{"name": "three", "path": str(self.top / "three"), "free": 1 << 40}]
        self.assertEqual((self.open(self.computer()) / "after.txt").read_text(), "new")

    def test_an_old_copy_of_the_stick_is_shown_and_not_opened(self):
        c, one = self.made()
        shutil.copytree(one, self.top / "copy")
        home = self.open(c)
        for n in range(4):
            (home / "documents/new.txt").write_text(str(n))
            c.save()
        c.shut()
        self.sticks = [{"name": "copy", "path": str(self.top / "copy"), "free": 1 << 40}]
        c = self.computer()
        c.enter(c.find())
        self.assertEqual((c.state, c.old["missed"]), ("closed", 4))
        self.assertEqual(c.get("/api/desk")["old"]["missed"], 4)
        with self.assertRaises(ValueError):
            c.do({"do": "open", "older": c.old["save"] + 1})
        c.do({"do": "open", "older": c.old["save"]})
        self.assertEqual(c.state, "open")
        self.assertFalse((c.room / "RattleOS/company/documents/new.txt").exists())

    def test_a_change_that_reaches_only_one_place_is_said(self):
        c, one = self.made()
        home = self.open(c)
        (home / "documents/new.txt").write_text("later")
        with patch.object(c, "ask", side_effect=ValueError("There is no room left at /Volumes/ONE.")):
            with self.assertRaisesRegex(ValueError, "isn't on the stick yet"):
                c.save()
        self.assertIn("no room left", c.view()["trouble"])
        c.save()
        self.assertIsNone(c.view()["trouble"])

    def test_ending_is_final_even_while_the_stick_is_watched(self):
        c, _ = self.made()
        watch = threading.Thread(target=c.watch, daemon=True)
        watch.start()
        self.until(lambda: c.state == "open")
        wipe = guard.wipe
        with patch.object(guard, "wipe", side_effect=lambda room: (wipe(room), time.sleep(1.2))):
            c.finish()  # Slow enough for the watcher to look at a stick that is let go of.
        watch.join(5)
        self.assertFalse(watch.is_alive())
        self.assertEqual([e for e in self.log if e[0] == "again"], [])

    def test_the_power_goes_while_the_records_are_moved(self):
        c, one = self.made()
        shutil.copytree(c.base / "company before the stick", c.base / "company")  # As it was before the last step.
        c = self.computer()
        self.assertFalse(c.split())
        c.do({"do": "make", "stick": one})
        self.until(lambda: any(e[0] == "again" for e in self.log))
        self.assertIn("two places", self.log[-1][1])
        # And after it, when some of the profile was still in whole files.
        c = self.computer()
        (c.profile / "audit.sqlite").write_bytes(SECRET)
        self.assertEqual((self.open(c) / "documents/price.txt").read_bytes(), SECRET * 9000)
        self.assertFalse((c.profile / "audit.sqlite").exists())
        self.assertEqual(len(c.olds()), 2)
        c.do({"do": "spare", "stick": self.stick("two")})
        c.do({"do": "clean", "yes": True})
        self.assertEqual((c.olds(), c.view()["before"]), ([], None))

    def test_while_it_is_closed_nothing_answers(self):
        c, _ = self.made()
        said = c.get("/api/desk")
        self.assertEqual((said["company"], said["locked"]["state"]), (None, "closed"))
        with self.assertRaisesRegex(ValueError, "Plug the stick in"):
            c.post("/api/desk/do", {"name": "orders"})
        with self.assertRaises(LookupError):
            c.get("/api/desk/history")
        for body in ({"do": "spare"}, {"do": "clean", "yes": True}, {"do": "back", "yes": True}, {"do": "lock"}, {"do": "nothing"}, {}):
            with self.assertRaises(ValueError):
                c.do(body)


if __name__ == "__main__":
    unittest.main()
