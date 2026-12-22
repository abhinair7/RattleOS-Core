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
for path in job["list"]: attempt("list " + path, lambda: os.listdir(path))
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
        job = {"read": [at("open/note"), at("open/inner/note"), at("hidden/note")], "list": [str(Path.home()), str(self.root)], "write": [at("open/new"), at("hidden/new"), str(Path.home() / ".rattleos-cell-test")], "port": self.port, "pid": other.pid}
        self.addCleanup(lambda: (Path.home() / ".rattleos-cell-test").unlink(missing_ok=True))
        own = tempfile.mkdtemp(dir=self.root)
        words = cell.wrap(held, [sys.executable, "-c", TRY, json.dumps(job)], own)
        self.addCleanup(lambda: other.kill() or other.wait())
        done = subprocess.run(words, cwd=own, env={"PATH": os.defpath, "HOME": own, "TMPDIR": own}, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return {k.replace(str(self.root) + "/", "").replace(str(Path.home()), "~"): v for k, v in json.loads(done.stdout).items()}

    def test_it_reaches_only_its_job(self):
        said = self.attempt(net=False, read=[str(self.root / "open")])
        self.assertEqual({k for k, v in said.items() if v}, {"read open/note", "read open/inner/note", "own"})

    def test_a_folder_that_a_person_opened_keeps_what_is_hidden_closed(self):
        said = self.attempt(net=False, folder=str(self.root / "open"), hide=[str(self.root / "open/inner"), str(self.root / "hidden")])
        self.assertEqual({k for k, v in said.items() if v}, {"read open/note", "write open/new", "own"})

    def test_one_that_works_with_another_computer_reaches_nothing_on_this_one(self):
        self.assertFalse(self.attempt(net="away")["local"])
        self.assertTrue(self.attempt(net=True)["local"])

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


if __name__ == "__main__":
    unittest.main()
