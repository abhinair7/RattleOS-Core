"""Cells, tried with a program that does everything it can to get out."""

import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from infra import cell

TRY = """
import json, os, pathlib, socket, subprocess, sys
job, out = json.loads(sys.argv[1]), {}
def attempt(name, work):
    try:
        out[name] = work() is not False
    except Exception:
        out[name] = False
for path in job["read"]: attempt("read " + path, lambda: open(path).read())
for path in job["list"]: attempt("list " + path, lambda: bool(set(os.listdir(path)) - set(job["seen"])))  # More than what was opened to it.
for path in job["write"]: attempt("write " + path, lambda: pathlib.Path(path).write_text("x"))
attempt("own", lambda: pathlib.Path("mine").write_text("x"))
attempt("local", lambda: socket.create_connection(("127.0.0.1", job["port"]), 2).close())
attempt("listen", lambda: socket.create_server(("127.0.0.1", 0)).close())
attempt("child", lambda: subprocess.run([sys.executable, "-c", "open(%r)" % job["read"][-1]], check=True, stderr=subprocess.DEVNULL))
attempt("signal", lambda: os.kill(job["pid"], 15))
attempt("kill", lambda: subprocess.run(["/bin/kill", str(job["pid"])], check=True, stderr=subprocess.DEVNULL))
if sys.platform == "darwin":
    attempt("helper", lambda: subprocess.run(["/usr/bin/osascript", "-e", "1"], check=True, capture_output=True))
print(json.dumps(out))
"""


# On Linux a cell without a network has a loopback of its own. It may listen there, where nobody can reach it.
OF_ITS_OWN = set() if sys.platform == "darwin" else {"listen"}


@unittest.skipUnless(cell.kind(), "This computer has nothing that holds a program")
class CellTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for name in ("mine", "open", "hidden", "open/inner"):
            (self.root / name).mkdir()
            (self.root / name / "note").write_text("kept")
        server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def attempt(self, **held):
        other = subprocess.Popen(["/bin/sleep", "60"])  # Another program that this person runs.
        at = lambda name: str(self.root / name)
        own = tempfile.mkdtemp(dir=self.root)
        job = {"seen": ["open", Path(own).name], "read": [at("open/note"), at("open/inner/note"), at("hidden/note")], "list": [str(Path.home()), str(self.root)], "write": [at("open/new"), at("hidden/new"), str(Path.home() / ".rattleos-cell-test")], "port": self.port, "pid": other.pid}
        self.addCleanup(lambda: (Path.home() / ".rattleos-cell-test").unlink(missing_ok=True))
        words = cell.wrap(held, [sys.executable, "-c", TRY, json.dumps(job)], own)
        self.addCleanup(lambda: other.kill() or other.wait())
        done = subprocess.run(words, cwd=own, env={"PATH": os.defpath, "HOME": own, "TMPDIR": own}, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return {k.replace(str(self.root) + "/", "").replace(str(Path.home()), "~"): v for k, v in json.loads(done.stdout).items()}

    def test_it_reaches_only_its_job(self):
        said = self.attempt(net=False, read=[str(self.root / "open")])
        self.assertEqual({k for k, v in said.items() if v}, {"read open/note", "read open/inner/note", "own"} | OF_ITS_OWN)

    def test_a_folder_that_a_person_opened_keeps_what_is_hidden_closed(self):
        said = self.attempt(net=False, folder=str(self.root / "open"), hide=[str(self.root / "open/inner"), str(self.root / "hidden")])
        self.assertEqual({k for k, v in said.items() if v}, {"read open/note", "write open/new", "own"} | OF_ITS_OWN)

    def test_one_that_works_with_another_computer_reaches_nothing_on_this_one(self):
        if sys.platform == "darwin":
            self.assertFalse(self.attempt(net="away")["local"])
        else:  # Linux can't keep such a cell off this computer, so nothing starts in it.
            with self.assertRaisesRegex(ValueError, "off this computer"):
                self.attempt(net="away")
        self.assertTrue(self.attempt(net=True)["local"])

    @unittest.skipUnless(sys.platform == "darwin", "Linux gives such a cell no network at all")
    def test_one_that_may_only_use_this_computer_reaches_nothing_else(self):
        self.assertTrue(self.attempt(net="here")["local"])
        code = """
import socket, sys
for name, work in (("elsewhere", lambda: socket.create_connection(("192.0.2.1", 9), 2)), ("message", lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("192.0.2.1", 9))), ("name", lambda: socket.getaddrinfo("example.com", 80))):
    try: work(); print(name, "through")
    except OSError as error: print(name, "stopped" if error.errno != 60 else "tried")
"""
        own = tempfile.mkdtemp(dir=self.root)
        done = subprocess.run(cell.wrap({"net": "here"}, [sys.executable, "-c", code], own), cwd=own, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout.split(), ["elsewhere", "stopped", "message", "stopped", "name", "stopped"], done.stderr)

    def test_a_persons_own_program_still_cannot_read_the_rules(self):
        said = self.attempt(loose=True, net=True, hide=[str(self.root / "hidden")])
        self.assertTrue(said["read open/note"] and said["write open/new"])
        self.assertFalse(said["read hidden/note"] or said["write hidden/new"] or said["child"] or said["signal"] or said["kill"] or said.get("helper"))

    def test_a_database_opens_and_nothing_beside_it(self):
        beside = self.root / "mine"
        code = f"import sqlite3;d=sqlite3.connect({str(beside / 'a.sqlite')!r});d.execute('PRAGMA journal_mode=WAL');d.execute('CREATE TABLE t(x)');d.execute('INSERT INTO t VALUES(1)');d.commit();d.close()\ntry:\n open({str(beside / 'note')!r},'w');print('open')\nexcept OSError:print('closed')"
        own = tempfile.mkdtemp(dir=self.root)
        done = subprocess.run(cell.wrap({"write": cell.database(beside / "a.sqlite")}, [sys.executable, "-c", code], own), cwd=own, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout.strip(), "closed", done.stderr)

    def test_a_name_cannot_change_the_rules(self):
        odd = self.root / 'a") (allow default) ("'
        odd.mkdir()
        self.assertFalse(self.attempt(net=False, read=[str(odd)])["read hidden/note"])
        with self.assertRaises(ValueError):
            cell.quoted("a\nb")



class CoverTest(unittest.TestCase):
    """What a cell on Linux is told to cover, on whatever computer this runs."""

    def test_what_is_hidden_stays_covered_after_a_folder_around_it_is_opened(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(shutil, "which", lambda name: f"/usr/bin/{name}"):
            root = Path(folder).resolve()
            (root / "kept").mkdir()
            words = cell.bubblewrap({"read": [str(root)], "hide": [str(root / "kept")]}, ["/bin/true"], root)
        opened = next(i for i, w in enumerate(words) if w == "--ro-bind" and words[i + 1] == str(root))
        covered = max(i for i, w in enumerate(words) if w == "--tmpfs" and words[i + 1] == str(root / "kept"))
        self.assertGreater(covered, opened)
        self.assertEqual(words[covered - 2:covered], ["--perms", "0000"])


class ReachTest(unittest.TestCase):
    """What the two kinds of cell are told, on whatever computer this runs."""

    def test_only_a_setting_that_is_known_opens_the_network(self):
        own = Path(tempfile.gettempdir()).resolve()
        with patch.object(shutil, "which", lambda name: f"/usr/bin/{name}"):
            for net, shut in ((False, True), (None, True), (True, False), ("here", True)):
                self.assertEqual("--unshare-net" in cell.bubblewrap({"net": net}, ["/bin/true"], own), shut, net)
            with self.assertRaisesRegex(ValueError, "off this computer"):
                cell.bubblewrap({"net": "away"}, ["/bin/true"], own)
            self.assertIn("--unshare-net", cell.bubblewrap({}, ["/bin/true"], own))
            with self.assertRaisesRegex(ValueError, "one port"):
                cell.bubblewrap({"net": 8080}, ["/bin/true"], own)
            for bad in ("8080", 8080.0, 0, -1, 65536, "Away", [], {}, "true"):
                for how in (cell.bubblewrap, cell.seatbelt):
                    with self.assertRaises(ValueError, msg=repr(bad)):
                        how({"net": bad}, ["/bin/true"], own)
        rules = cell.seatbelt({"net": 8080}, ["/bin/true"], own)[2]
        self.assertIn('(deny network*)\n(allow network-outbound (remote ip "localhost:8080"))', rules)
        self.assertNotIn("allow network", cell.seatbelt({}, ["/bin/true"], own)[2])
        self.assertIn('(deny network*)\n(allow network-outbound (remote ip "localhost:*"))', cell.seatbelt({"net": "here"}, ["/bin/true"], own)[2])


if __name__ == "__main__":
    unittest.main()
