"""Nothing leaves the program unless somebody signed in there. Each case runs in a program of its own, since a fence that is up stays up."""
import subprocess
import sys
from pathlib import Path
import unittest
from unittest import mock

from launcher import shield

ROOT = Path(__file__).parent.parent
START = """
import socket, sys, threading, http.server, urllib.request
sys.path.insert(0, %r)
from infra import fence
real = socket.getaddrinfo
socket.getaddrinfo = lambda host, port, *a, **k: real(host, port, *a, **k) if fence.here(host) else [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.9", port))]  # No name is looked up for a test.
places = []
fence.put_up(lambda: places)
def tries(does):
    try:
        does()
    except fence.Blocked:
        return "stopped"
    except OSError as error:  # urllib wraps what it was told.
        return "stopped" if isinstance(getattr(error, "reason", None), fence.Blocked) else "went"
    return "went"
""" % str(ROOT)


def run(text):
    done = subprocess.run([sys.executable, "-c", START + text], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-800:]
    return done.stdout.split()


class Fence(unittest.TestCase):
    def test_nothing_goes_out_by_name_or_number(self):
        self.assertEqual(run("""
print(tries(lambda: socket.create_connection(("example.com", 443), .2)), tries(lambda: socket.create_connection(("1.1.1.1", 443), .2)), tries(lambda: urllib.request.urlopen("https://example.com/?salary=1", timeout=.2)))
print(tries(lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("8.8.8.8", 53))), tries(lambda: socket.gethostbyname("salary-100.example.com")), tries(lambda: socket.create_connection(("192.168.1.20", 80), .2)))
print(len(fence.stopped))"""), ["stopped"] * 6 + ["6"])

    def test_only_the_place_that_somebody_signed_in_to(self):
        self.assertEqual(run("""
places.append("gmailmcp.example")
print(tries(lambda: socket.create_connection(("gmailmcp.example", 443), .2)), tries(lambda: socket.create_connection(("evil-gmailmcp.example", 443), .2)), tries(lambda: socket.create_connection(("gmailmcp.example.evil.example", 443), .2)))
places.clear()
print(tries(lambda: socket.create_connection(("gmailmcp.example", 443), .2)))"""), ["went", "stopped", "stopped", "stopped"])

    def test_what_a_person_asked_for_is_open_for_that_long_and_there_only(self):
        self.assertEqual(run("""
out = []
with fence.way("models.example"):
    out.append(tries(lambda: socket.create_connection(("models.example", 443), .2)))
    t = threading.Thread(target=lambda: out.append(tries(lambda: socket.create_connection(("models.example", 443), .2)))); t.start(); t.join()
out.append(tries(lambda: socket.create_connection(("models.example", 443), .2)))
print(*out)"""), ["went", "stopped", "stopped"])

    def test_this_computer_stays_reachable_and_the_fence_stays_up(self):
        self.assertEqual(run("""
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler); threading.Thread(target=server.serve_forever, daemon=True).start()
print(urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/", timeout=5).status)
try:
    fence.put_up(lambda: ["example.com"])
except RuntimeError:
    print("stays")
socket.getaddrinfo = real
print(tries(lambda: socket.create_connection(("1.1.1.1", 443), .2)))"""), ["200", "stays", "stopped"])

    def test_it_says_what_leaves_and_orders_that_go_out_are_no_part_of_it(self):
        for text in ("What goes out of this computer?", "Does anything leave this building?", "What leaves the company?", "Do you send anything to the cloud?", "Are you connected to the internet?"):
            self.assertTrue(shield.OUTSIDE.search(text), text)
        for text in ("What goes out this week?", "Which orders go out today?", "Which orders leave the building today?", "Who leaves early on Friday?", "What is running low?"):
            self.assertFalse(shield.OUTSIDE.search(text), text)
        desk = mock.Mock(signed_in=lambda: {"gmailmcp.example": "Gmail"})
        desk.links.load.return_value = {"connections": []}
        self.assertIn("can’t vouch", shield.leaves(desk, "What leaves the company?")["say"])  # It is only claimed where it holds.
        with mock.patch.object(shield.fence, "up", True):
            self.assertIn("Only what goes to Gmail", shield.leaves(desk, "What leaves the company?")["say"])


if __name__ == "__main__":
    unittest.main()
