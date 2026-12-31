"""Opening Rattle OS is enough: a browser that was let in stays in, a second start finds the first, and nobody else gets past the door."""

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

from apps import business
from launcher import browsers

ROOT, LINK = Path(__file__).resolve().parents[1], "the link of this start"


class Keys(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    @staticmethod
    def back(held, mine, port=4180):
        """What the page does with the key that it kept. Returns its pass."""
        first = held.hello(port, mine["id"], "ab" * 16)
        if not first or first["proof"] != browsers.shown(mine["secret"], "rattleos", port, "ab" * 16, first["nonce"]):
            return None
        said = held.enter(port, mine["id"], first["nonce"], browsers.shown(mine["secret"], "browser", port, "ab" * 16, first["nonce"]))
        return said and said["key"]

    def test_a_browser_stays_in_after_a_restart_and_its_pass_does_not(self):
        mine = browsers.Browsers(self.root).let("Mozilla/5.0 (Macintosh; Intel Mac OS X) Chrome/140 Safari/537", 4180, LINK)
        again = browsers.Browsers(self.root)
        self.assertFalse(again.knows(mine["key"]))  # The pass of the last start opens nothing now.
        key = self.back(again, mine)
        self.assertTrue(again.knows(key))
        self.assertEqual([(b["name"], b["this"]) for b in again.view(key)], [("Chrome on Mac", True)])
        self.assertNotIn(mine["secret"], json.dumps(again.view(key)))
        self.assertEqual((self.root / "browsers.json").stat().st_mode & 0o777, 0o600)
        for wrong in ("", key[:-1], key + "a", None, mine["secret"], mine["id"]):
            self.assertFalse(again.knows(wrong), wrong)

    def test_another_program_at_this_address_learns_nothing_that_opens_anything(self):
        held = browsers.Browsers(self.root)
        mine = held.let("Chrome/1 Linux", 4180, LINK)
        # Rattle OS had to take another port, and a program at the first one lets the page there write whatever it needs. It counts only there.
        self.assertIsNone(held.hello(5000, mine["id"], "ab" * 16))
        first = held.hello(4180, mine["id"], "ab" * 16)
        for port in (4180, 5000):
            self.assertIsNone(held.enter(5000, mine["id"], first["nonce"], browsers.shown(mine["secret"], "browser", port, "ab" * 16, first["nonce"])))
        # What Rattle OS showed can't be handed back, a number counts once, and it doesn't last.
        first = held.hello(4180, mine["id"], "ab" * 16)
        self.assertIsNone(held.enter(4180, mine["id"], first["nonce"], first["proof"]))
        right = browsers.shown(mine["secret"], "browser", 4180, "ab" * 16, first["nonce"])
        self.assertIsNone(held.enter(4180, mine["id"], first["nonce"], right))
        first, now = held.hello(4180, mine["id"], "ab" * 16), time.time()
        right = browsers.shown(mine["secret"], "browser", 4180, "ab" * 16, first["nonce"])
        with patch.object(browsers.time, "time", return_value=now + 31):
            self.assertIsNone(held.enter(4180, mine["id"], first["nonce"], right))
        for ident, number in (("0" * 16, "ab" * 16), (mine["id"], "short"), (None, None), ([], {})):
            self.assertIsNone(held.hello(4180, ident, number))
        for _ in range(200):
            held.hello(4180, mine["id"], "ab" * 16)
        self.assertLessEqual(len(held.asked), 64)

    def test_a_script_that_another_program_left_ends_what_was_given_there(self):
        held = browsers.Browsers(self.root)
        old = held.let("Safari/1 Mac OS", 4180, "the link of the last start")
        mine, other = held.let("Chrome/1 Linux", 4180, LINK), held.let("Firefox/1 Linux", 5000, "another link")
        first = held.hello(4180, mine["id"], "ab" * 16)
        held.strange(LINK)
        self.assertEqual([held.knows(k["key"]) for k in (old, mine, other)], [False] * 3)
        self.assertIsNone(held.enter(4180, mine["id"], first["nonce"], browsers.shown(mine["secret"], "browser", 4180, "ab" * 16, first["nonce"])))
        self.assertIsNone(self.back(held, mine))
        self.assertTrue(held.knows(self.back(held, other, 5000)))
        self.assertTrue(held.knows(self.back(held, old)))  # Its key was never sent, so nobody who asks can take it from its browser.

    def test_signing_out(self):
        held = browsers.Browsers(self.root)
        one, two, three = (held.let(a, 4180, LINK)["key"] for a in ("Firefox/1 Windows", "Edg/1 Windows", "Safari/1 iPhone Mac OS"))
        held.out(one, next(b["id"] for b in held.view(one) if b["name"] == "Edge on Windows"))
        self.assertEqual([held.knows(k) for k in (one, two, three)], [True, False, True])
        self.assertEqual([b["name"] for b in held.out(one, "others")], ["Firefox on Windows"])
        self.assertEqual([held.knows(k) for k in (one, two, three)], [True, False, False])

    def test_one_that_nobody_uses_is_forgotten_and_a_broken_file_lets_nobody_in(self):
        held = browsers.Browsers(self.root)
        mine, now = held.let("Chrome/1 Linux", 4180, LINK), time.time()
        with patch.object(browsers.time, "time", return_value=now + 89 * 86400):
            self.assertTrue(held.knows(mine["key"]))  # Using it counts, so it lasts from now on.
        with patch.object(browsers.time, "time", return_value=now + 170 * 86400):
            self.assertTrue(self.back(held, mine))
        with patch.object(browsers.time, "time", return_value=now + 270 * 86400):
            self.assertFalse(held.knows(mine["key"]))
            self.assertIsNone(self.back(held, mine))
        for broken in ("", "{", "[1]", '[{"id": 3}]', '{"id": "a"}', '[{"id": "0123456789abcdef", "secret": "short", "since": 1, "seen": 9e9}]'):
            (self.root / "browsers.json").write_text(broken)
            self.assertFalse(held.knows(mine["key"]), broken)
            self.assertIsNone(held.hello(4180, "0123456789abcdef", "ab" * 16), broken)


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

    def test_the_example_makes_room_for_a_company_of_ones_own(self):
        """Whoever looked at the example first has to get out of it, with nothing of it lost."""
        _, port, key = self.start("--no-open", "--port", "0")
        begin = lambda sample: self.ask(port, "/api/desk/start", key, {"name": "Vega", "currency": "USD", "tax": "0", "sample": sample})[0]  # noqa: E731
        self.assertEqual(self.ask(port, "/api/desk/own", key, {"yes": True})[0], 400)  # There is nothing to leave.
        self.assertEqual((begin(True), self.ask(port, "/api/desk/own", "", {"yes": True})[0]), (200, 401))
        # What a person forbade in the example holds in their own company too. What they allowed there doesn't.
        do = lambda path, **body: self.assertEqual(self.ask(port, path, key, body)[0], 200, path)  # noqa: E731
        do("/api/desk/bounds", sealed=True)
        do("/api/desk/spend", app="", limit=5)
        do("/api/desk/govern", app="assistant", private=True, consent=True)
        reads = [name for name, one in business.OPERATIONS.items() if not one[1] and name != "customers"]
        do("/api/desk/allow", tools=[*reads, "create_invoice"])
        card = json.loads(self.ask(port, "/api/desk/do", key, {"name": "keep_here", "arguments": {"stays": True, "every": "customer"}})[1])
        do("/api/desk/confirm", id=card["id"], yes=True)
        do("/api/desk/halt", on=True)
        # A rule is on its way in, while somebody presses the button.
        late, words = socket.create_connection(("127.0.0.1", port), 20), b'{"fresh": false}'
        self.addCleanup(late.close)
        late.sendall(f"POST /api/desk/bounds HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-Token: {key}\r\nContent-Length: {len(words)}\r\n\r\n".encode() + words[:4])
        time.sleep(.2)
        self.assertEqual(self.ask(port, "/api/desk/own", key, {"yes": True})[0], 200)
        # From now on nothing can be changed, or it would be told that a rule holds which the next company never gets.
        self.assertEqual([self.ask(port, path, key, body)[0] for path, body in (("/api/desk/bounds", {"fresh": False}), ("/api/desk/allow", {"tools": reads}), ("/api/desk/own", {"yes": True}))], [409, 409, 400])
        late.sendall(words[4:])
        came = late.recv(100).startswith(b"HTTP/1.1 200")
        until = time.monotonic() + 30
        while time.monotonic() < until:
            time.sleep(.2)
            try:
                now = json.loads(self.ask(port, "/api/desk", key)[1])
                if now.get("company", 0) is None and not now.get("locked"):  # While the example closes, there is no company either.
                    break
            except (OSError, ValueError, http.client.HTTPException):
                pass
        kept = [f for f in self.root.iterdir() if f.name.startswith("example company")]
        self.assertEqual((len(kept), (kept[0] / "company.sqlite").exists()), (1, True))
        self.assertEqual((begin(False), self.ask(port, "/api/desk/own", key, {"yes": True})[0]), (200, 400))  # Never a real company.
        see = lambda path: json.loads(self.ask(port, path, key)[1])  # noqa: E731
        state, rules = see("/api/desk"), see("/api/desk/bounds")
        self.assertEqual({p["name"] for p in state["permissions"] if p["allowed"]}, set(reads))
        self.assertEqual((rules["sealed"], rules["kept"]["customer"], state["assistant"]["stopped"], state["customers"]), (True, "all", True, []))
        self.assertEqual([r["limit"] for r in see("/api/desk/spend")["rows"]], [5])
        self.assertEqual(not rules["fresh"], came)  # Whoever was told that a rule is set finds it here.
        held = json.loads((self.root / "company" / "connections.json").read_text())
        self.assertEqual(held["apps"], {"assistant": {"private": True}})
        self.assertEqual([f.name for f in self.root.glob(".new-*")] + [f.name for f in (self.root / "company").glob("stays.json")], [])

    def test_it_opens_goes_on_and_keeps_others_out(self):
        # Don't compete with a parallel desktop test for the default port on takeover.
        with socket.socket() as spare:
            spare.bind(("127.0.0.1", 0))
            requested = spare.getsockname()[1]
        first, port, key = self.start("--app", "--port", str(requested))
        # The app's window has a key that no browser ever gets, and that signs none in. The link for browsers is another one.
        self.assertEqual((self.ask(port, "/api/desk", key)[0], self.ask(port, "/api/browser", key, {"do": "let"})[0], self.ask(port, "/api/browser", key, {"do": "window"})[0]), (200, 400, 400))
        link = json.loads((self.root / "running.json").read_text())["key"]
        self.assertNotEqual(link, key)
        status, said = self.ask(port, "/api/browser", link, {"do": "let"}, User_Agent="Chrome/1 Mac OS")
        kept = json.loads(said)
        self.assertEqual((status, self.ask(port, "/api/desk", kept["key"])[0]), (200, 200))
        origin = {"Origin": f"http://127.0.0.1:{port}"}

        def enter():
            """What the page does at each start with the key that it kept."""
            first = json.loads(self.ask(port, "/api/enter", "", {"id": kept["id"], "mine": "ab" * 16}, **origin)[1])
            self.assertEqual(first["proof"], browsers.shown(kept["secret"], "rattleos", port, "ab" * 16, first["nonce"]))
            return json.loads(self.ask(port, "/api/enter", "", {"id": kept["id"], "nonce": first["nonce"], "proof": browsers.shown(kept["secret"], "browser", port, "ab" * 16, first["nonce"])}, **origin)[1])["key"]
        mine = enter()
        self.assertEqual(self.ask(port, "/api/desk", mine)[0], 200)
        # Without the right place and the right words, the door says nothing more than no.
        self.assertEqual([self.ask(port, "/api/enter", "", body, **more)[0] for body, more in (({"id": kept["id"], "mine": "ab" * 16}, {}), ({"id": kept["id"], "mine": "ab" * 16}, {"Origin": "https://evil.example"}),
                          ({"id": "0" * 16, "mine": "ab" * 16}, origin), ({"id": kept["id"], "nonce": "a", "proof": "b"}, origin), ({"id": "a" * 2000}, origin))], [403, 403, 401, 401, 403])
        # A lasting key opens the desktop. It can't make further keys.
        self.assertEqual(self.ask(port, "/api/browser", mine, {"do": "let"})[0], 400)
        self.assertEqual([self.ask(port, "/api/desk", wrong)[0] for wrong in ("", "x" * 32)], [401, 401])
        self.assertEqual(self.ask(port, "/api/desk", mine, Host="evil.example")[0], 403)
        # The one request that needs no key tells nothing, and no other website can send it.
        for other in ({}, {"Origin": "https://evil.example"}, {"Origin": "null"}):
            self.assertEqual(self.ask(port, "/api/page", "", {}, **other)[0], 403)
        # A second start is the first one, and goes on alone once that has ended.
        second, same, other = self.start("--app")
        self.assertEqual((same, self.ask(port, "/api/desk", other)[0], other in (key, link)), (port, 200, False))
        # A script that was found makes the link new. The first window goes on, and the second gets another key by itself.
        self.assertEqual(self.ask(port, "/any/worker.js", Service_Worker="script")[0], 200)
        self.assertEqual([self.ask(port, "/api/desk", k)[0] for k in (key, link, other)], [200, 401, 401])
        other = second.stdout.readline().strip().split("/#")[1]
        self.assertEqual(self.ask(port, "/api/desk", other)[0], 200)
        kept = json.loads(self.ask(port, "/api/browser", json.loads((self.root / "running.json").read_text())["key"], {"do": "let"}, User_Agent="Chrome/1 Mac OS")[1])
        first.stdin.close()
        self.assertEqual(first.wait(20), 0)
        # Wait for the replacement process to publish readiness before sending any keys.
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            self.assertIsNone(second.poll(), "The replacement process exited during takeover.")
            ready = browsers.noted(self.root)
            if ready and ready[2] == second.pid:
                self.assertEqual(ready[0], port, "Takeover changed the browser origin.")
                break
            time.sleep(.1)
        else:
            self.fail("The second process never announced readiness.")
        self.assertEqual(self.ask(port, "/api/desk", mine)[0], 401)
        self.assertEqual(self.ask(port, "/api/desk", enter())[0], 200)
        self.assertEqual(self.ask(port, "/api/desk", other)[0], 200)
        second.stdin.close()
        self.assertEqual(second.wait(20), 0)
        self.assertFalse((self.root / "running.json").exists())

    def test_a_script_left_in_the_browser_is_told_to_leave(self):
        child, port, key = self.start("--no-open")
        for host in ("evil.example", f"127.0.0.1:{port}"):
            self.assertEqual(self.ask(port, "/api/desk", key)[0], 200)
            status, said = self.ask(port, "/any/worker.js", Service_Worker="script", Host=host)
            self.assertEqual((status, b"registration.unregister()" in said), (200, True))
        self.assertEqual(self.ask(port, "/api/desk", key)[0], 401)  # The link of this start may have been read, so there is a new one.
        now = json.loads((self.root / "running.json").read_text())
        self.assertEqual(self.ask(port, "/api/desk", now["key"])[0], 200)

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
        # And nothing in Rattle OS turns bytes from outside into objects or code.
        for folder in ("launcher", "apps", "infra"):
            for file in (ROOT / folder).glob("*.py"):
                self.assertNotRegex(file.read_text(), r"(?m)^\s*(?:import|from) (?:pickle|marshal|shelve|dill)\b|yaml\.(?:unsafe_)?load\(|(?<![\w.])(?:eval|exec)\(", file.name)
