"""Opening RattleOS is enough: a browser that was let in stays in, a second start finds the first, and nobody else gets past the door."""

import http.client
import json
import os
from pathlib import Path
import socket
from subprocess import PIPE, Popen
import sys
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch

from launcher import browsers

ROOT = Path(__file__).resolve().parents[1]


class Keys(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_a_browser_stays_in_after_a_restart_and_only_a_fingerprint_is_kept(self):
        key = browsers.Browsers(self.root).let("Mozilla/5.0 (Macintosh; Intel Mac OS X) Chrome/140 Safari/537")
        again = browsers.Browsers(self.root)
        self.assertTrue(again.knows(key))
        self.assertEqual(again.let("anything", key), key)  # It keeps the key that it has.
        self.assertEqual([(b["name"], b["this"]) for b in again.view(key)], [("Chrome on Mac", True)])
        file = self.root / "browsers.json"
        self.assertNotIn(key, file.read_text())
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        for wrong in ("", key[:-1], key + "a", None):
            self.assertFalse(again.knows(wrong), wrong)

    def test_signing_out(self):
        held = browsers.Browsers(self.root)
        one, two, three = (held.let(a) for a in ("Firefox/1 Windows", "Edg/1 Windows", "Safari/1 iPhone Mac OS"))
        held.out(one, next(b["id"] for b in held.view(one) if b["name"] == "Edge on Windows"))
        self.assertEqual([held.knows(k) for k in (one, two, three)], [True, False, True])
        self.assertEqual([b["name"] for b in held.out(one, "others")], ["Firefox on Windows"])
        self.assertEqual([held.knows(k) for k in (one, two, three)], [True, False, False])

    def test_one_that_nobody_uses_is_forgotten_and_a_broken_file_lets_nobody_in(self):
        held = browsers.Browsers(self.root)
        key, now = held.let("Chrome/1 Linux"), time.time()
        with patch.object(browsers.time, "time", return_value=now + 89 * 86400):
            self.assertTrue(held.knows(key))  # Using it counts, so it lasts from now on.
        with patch.object(browsers.time, "time", return_value=now + 170 * 86400):
            self.assertTrue(held.knows(key))
        with patch.object(browsers.time, "time", return_value=now + 270 * 86400):
            self.assertFalse(held.knows(key))
        for broken in ("", "{", "[1]", '[{"mark": 3}]', '{"mark": "a"}'):
            (self.root / "browsers.json").write_text(broken)
            self.assertFalse(held.knows(key), broken)


class Door(TestCase):
    """The real program, in a folder of its own."""

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def start(self, *words):
        child = Popen([sys.executable, "-m", "launcher", "--host-projection", "--home", str(self.root), *words], cwd=ROOT, stdin=PIPE, stdout=PIPE, stderr=PIPE, text=True)
        self.addCleanup(lambda: (child.kill() if child.poll() is None else None, child.wait(), [p.close() for p in (child.stdin, child.stdout, child.stderr)]))
        line = child.stdout.readline().strip()
        self.assertTrue(line, "It didn't start.")
        address, key = line.split("http://127.0.0.1:")[1].split("/#")
        return child, int(address), key

    def ask(self, port, path, key="", body=None, **more):
        talk = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            talk.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), {"X-Token": key, **{k.replace("_", "-"): v for k, v in more.items()}})
            answer = talk.getresponse()
            return answer.status, answer.read()
        finally:
            talk.close()

    def test_it_opens_goes_on_and_keeps_others_out(self):
        first, port, key = self.start("--app")
        status, said = self.ask(port, "/api/browser", key, {"do": "let"}, User_Agent="Chrome/1 Mac OS")
        mine = json.loads(said)["key"]
        self.assertEqual((status, self.ask(port, "/api/desk", mine)[0]), (200, 200))
        # A lasting key opens the desktop. It can't make further keys.
        self.assertEqual(self.ask(port, "/api/browser", mine, {"do": "let"})[0], 400)
        self.assertEqual([self.ask(port, "/api/desk", wrong)[0] for wrong in ("", "x" * 32)], [401, 401])
        self.assertEqual(self.ask(port, "/api/desk", mine, Host="evil.example")[0], 403)
        # The one request that needs no key tells nothing, and no other website can send it.
        for origin in ({}, {"Origin": "https://evil.example"}, {"Origin": "null"}):
            self.assertEqual(self.ask(port, "/api/page", "", {}, **origin)[0], 403)
        # A second start is the first one, and goes on alone once that has ended.
        second, same, link = self.start("--app")
        self.assertEqual((same, link), (port, key))
        first.stdin.close()
        self.assertEqual(first.wait(20), 0)
        until = time.time() + 20
        while time.time() < until:
            try:
                if self.ask(port, "/api/desk", mine)[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)
        else:
            self.fail("The second one didn't go on.")
        second.stdin.close()
        self.assertEqual(second.wait(20), 0)
        self.assertFalse((self.root / "running.json").exists())

    def test_a_request_without_a_key_is_refused_before_it_is_read(self):
        """A hole such as CVE-2026-142748 in IIS needs a server that works on a request from anybody. Here the door comes first."""
        child, port, key = self.start("--app")
        for path in ("/api/desk/ask", "/api/desk/documents", "/api/setup", "/api/browser"):
            with socket.create_connection(("127.0.0.1", port), 10) as line:
                line.sendall(f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Length: 3000000\r\n\r\n".encode())
                line.settimeout(5)  # Nothing of the body was sent, and the answer is there all the same.
                self.assertIn(b" 401 ", line.recv(200).split(b"\r\n")[0], path)
        # Nothing on the network can reach it, whatever address this computer has.
        other = next((a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET) if not a[4][0].startswith("127.")), None) if socket.gethostname() else None
        if other:
            with self.assertRaises(OSError):
                socket.create_connection((other, port), 2)
        # And nothing in RattleOS turns bytes from outside into objects or code.
        for folder in ("launcher", "apps", "infra"):
            for file in (ROOT / folder).glob("*.py"):
                self.assertNotRegex(file.read_text(), r"(?m)^\s*(?:import|from) (?:pickle|marshal|shelve|dill)\b|yaml\.(?:unsafe_)?load\(|(?<![\w.])(?:eval|exec)\(", file.name)
