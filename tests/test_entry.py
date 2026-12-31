"""Signing in at a service's own page, against a service made up for the test: the right way works, and each way to cheat is refused."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlsplit
import urllib.error
import urllib.request

from launcher import entry


class Service(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def say(self, code, body=None, **heads):
        data = json.dumps(body or {}).encode()
        self.send_response(code)
        for k, v in {"Content-Type": "application/json", "Content-Length": str(len(data)), **{k.replace("_", "-"): v for k, v in heads.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        s, root = self.server, f"http://127.0.0.1:{self.server.server_address[1]}"
        if self.path == "/.well-known/oauth-protected-resource/mcp":
            return self.say(200, {"resource": s.resource or f"{root}/mcp", "authorization_servers": [root], "scopes_supported": ["mail.read"]})
        if self.path == "/.well-known/oauth-authorization-server":
            return self.say(200, {"issuer": s.issuer or root, "authorization_endpoint": s.authorize or f"{root}/authorize", "token_endpoint": f"{root}/token", "code_challenge_methods_supported": s.ways,
                                  **({"registration_endpoint": f"{root}/register"} if s.takes else {}), "authorization_response_iss_parameter_supported": True})
        self.say(404)

    def do_POST(self):
        s, raw = self.server, self.rfile.read(int(self.headers["Content-Length"])).decode()
        long = "x" * s.long
        root = f"http://127.0.0.1:{s.server_address[1]}"
        if self.path == "/mcp" and s.offers and self.headers.get("Authorization") in s.good:
            body = json.loads(raw)
            result = {"initialize": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "notes", "version": "1"}}, "tools/list": {"tools": s.offers}}.get(body["method"], {})
            return self.say(200, {"jsonrpc": "2.0", "id": body["id"], "result": result}) if "id" in body else self.say(202)
        if self.path == "/mcp":
            return self.say(401, WWW_Authenticate=f'Bearer resource_metadata="{root}/.well-known/oauth-protected-resource/mcp"')
        if self.path == "/register":
            s.registered = json.loads(raw)
            return self.say(201, {"client_id": "c1"})
        form = {k: v[0] for k, v in parse_qs(raw).items()}
        if form["grant_type"] == "refresh_token":
            return self.say(200, {"access_token": "a2" + long, "token_type": "Bearer", "expires_in": 3600}) if form["refresh_token"] == "r1" else self.say(400, {"error": "invalid_grant"})
        proved = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).decode().rstrip("=")
        right = form["code"] == "good" and proved == s.asked["code_challenge"] and form["redirect_uri"] == s.asked["redirect_uri"] and form["resource"] == s.asked["resource"]
        self.say(200, {"access_token": "a1" + long, "refresh_token": "r1", "token_type": "Bearer", "expires_in": 3600}) if right else self.say(400, {"error": "invalid_grant"})


class Somewhere(unittest.TestCase):
    """A service on this computer, and somebody who signs in there."""

    def setUp(self):
        self.service = ThreadingHTTPServer(("127.0.0.1", 0), Service)
        for k, v in {"resource": None, "issuer": None, "authorize": None, "ways": ["S256"], "takes": True, "registered": None, "asked": None, "long": 0, "offers": [], "good": []}.items():
            setattr(self.service, k, v)
        threading.Thread(target=self.service.serve_forever, daemon=True).start()
        self.root = f"http://127.0.0.1:{self.service.server_address[1]}"
        self.pages = []

    def tearDown(self):
        self.service.shutdown()
        self.service.server_close()

    def person(self, **other):
        """Somebody who signs in, in a browser of their own. `other` is what comes back instead."""
        def show(address):
            asked = self.service.asked = {k: v[0] for k, v in parse_qs(urlsplit(address).query).items()}
            for given in other.pop("tries", [{}]):
                back = {"code": "good", "state": asked["state"], "iss": self.root, **other, **given}
                try:
                    with urllib.request.urlopen(asked["redirect_uri"] + "?" + urlencode({k: v for k, v in back.items() if v is not None})) as page:
                        self.pages.append(page.read().decode())
                except urllib.error.HTTPError as error:
                    self.pages.append(str(error.code))
        return show


class Entry(Somewhere):
    def test_signing_in_and_staying_in(self):
        held, got = entry.sign_in(f"{self.root}/mcp", self.person())
        self.assertEqual((got["access"], got["refresh"]), ("a1", "r1"))
        self.assertIn("signed in", self.pages[0])
        self.assertEqual(self.service.asked["scope"], "mail.read")
        self.assertTrue(self.service.registered["redirect_uris"][0].startswith("http://127.0.0.1:"))
        self.assertEqual({k: v for k, v in entry.renew(held, "r1").items() if k != "ends"}, {"access": "a2", "refresh": "r1"})
        self.assertRaises(PermissionError, entry.renew, held, "old")

    def test_a_code_from_somebody_else_is_not_taken(self):
        held, got = entry.sign_in(f"{self.root}/mcp", self.person(tries=[{"state": "guessed", "code": "bad"}, {}]))
        self.assertEqual((self.pages[0], got["access"]), ("404", "a1"))
        self.assertRaisesRegex(ValueError, "somebody else", entry.sign_in, f"{self.root}/mcp", self.person(iss="http://evil.example"))
        self.assertRaisesRegex(ValueError, "somebody else", entry.sign_in, f"{self.root}/mcp", self.person(iss=None))
        self.assertRaisesRegex(ValueError, "said no", entry.sign_in, f"{self.root}/mcp", self.person(code=None, error="access_denied"))

    def test_a_service_that_points_elsewhere_is_refused(self):
        self.service.issuer = "https://evil.example"
        self.assertRaisesRegex(ValueError, "somebody else", entry.find, f"{self.root}/mcp")
        self.service.issuer, self.service.resource = None, "https://bank.example/"
        self.assertRaisesRegex(ValueError, "another address", entry.find, f"{self.root}/mcp")
        self.service.resource, self.service.authorize = None, "http://evil.example/authorize"
        self.assertRaisesRegex(ValueError, "https", entry.find, f"{self.root}/mcp")
        self.assertRaisesRegex(ValueError, "to this computer", entry.same, "http://127.0.0.1:4180/", "https://service.example/mcp")

    def test_without_a_safe_sign_in_a_key_is_left(self):
        self.service.ways = ["plain"]
        self.assertRaises(entry.NoSignIn, entry.find, f"{self.root}/mcp")
        self.service.ways, self.service.takes = ["S256"], False
        self.assertRaises(entry.NoSignIn, entry.sign_in, f"{self.root}/mcp", self.person())
        self.assertEqual(entry.sign_in(f"{self.root}/mcp", self.person(), client="known")[1]["access"], "a1")

    def test_nobody_signs_in(self):
        with mock.patch.object(entry, "WAIT", .3):
            self.assertRaisesRegex(ValueError, "Nobody signed in", entry.sign_in, f"{self.root}/mcp", lambda address: None)


if __name__ == "__main__":
    unittest.main()
