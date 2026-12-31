"""Signing in at a service's own page, so that nobody has to look for a key.

Mellobell never sees the password. It opens the service's page in the person's browser, and the browser brings back a code that is good once and only
here: for this computer (a loopback address), this try (`state`) and this program (PKCE, S256). The service says itself where its sign-in is, and what
it says is only believed over https. Follows OAuth 2.1 the way MCP asks for it: RFC 9728, 8414, 7591, 7636, 8707 and 9207.
"""

import base64
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from infra import fence
from infra.web import LOCAL, Call, Failed, place

NAME, WAIT, EARLY = "Mellobell", 300, 600  # Seconds that a page may stay open, and how long before its end a pass is renewed.
DONE = ("<!doctype html><meta charset=utf-8><title>Mellobell</title><style>body{{background:#ffffff;color:#0e1830;font:20px/1.5 system-ui;display:grid;place-items:center;height:90vh;text-align:center}}</style><p>{}</p>")


class NoSignIn(ValueError):
    """The service has no sign-in that a program can use by itself. A key still works."""


def same(url, service):
    """An address that the service named. It leaves this computer over https, or the service is on this computer itself."""
    if not isinstance(url, str) or not re.fullmatch(r"https?://[!#-;=?-\[\]_a-z~%]{1,2000}", url):  # It is opened in a browser, so it has to be an address and nothing else.
        raise ValueError("The service’s sign-in can’t be read.")
    if place(url) == 0 and urlsplit(service).hostname not in LOCAL:
        raise ValueError("The service sent its sign-in to this computer. I stopped.")  # Nobody outside gets to talk to programs in here.
    return url


def ask(url, method="GET", form=None, body=None):
    """(status, answer, headers). The place is open for this one call only."""
    headers = {"Accept": "application/json"}
    if form is not None:
        headers["Content-Type"], body = "application/x-www-form-urlencoded", urlencode(form).encode()
    elif body is not None:
        headers["Content-Type"], body = "application/json", json.dumps(body).encode()
    with fence.way(urlsplit(url).hostname), Call(method, url, headers, body, 20) as call:
        raw = call.read(400_000)
        try:
            said = json.loads(raw)
        except ValueError:
            said = {}
        return call.status, said if isinstance(said, dict) else {}, call.answer.headers


def known(root, path, name):
    """Where a description of this name can stand: before the path, and at the root."""
    path = path.rstrip("/")
    return [f"{root}/.well-known/{name}{path}", *([f"{root}/.well-known/{name}"] if path else [])]


def find(service):
    """Where to sign in for this service: {resource, scopes, authorize, token, register, issuer}."""
    parts = urlsplit(service)
    root = f"{parts.scheme}://{parts.netloc}"
    status, _, headers = ask(service, "POST", body={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": NAME, "version": "1"}}})
    if status == 200:
        return None  # It is open to everybody.
    told = re.search(r'resource_metadata="?([^",\s]+)', headers.get("WWW-Authenticate") or "")
    about = {}
    for at in [same(told[1], service)] if told else known(root, parts.path, "oauth-protected-resource"):
        status, about, _ = ask(at)
        if status == 200 and about.get("authorization_servers"):
            break
    if about.get("resource") and not str(service).startswith(str(about["resource"]).rstrip("/")):
        raise ValueError("The service’s sign-in belongs to another address. I stopped.")
    issuer = same((about.get("authorization_servers") or [root])[0], service).rstrip("/")
    there = urlsplit(issuer)
    base = f"{there.scheme}://{there.netloc}"
    for at in [*known(base, there.path, "oauth-authorization-server"), *known(base, there.path, "openid-configuration"), f"{issuer}/.well-known/openid-configuration"]:
        status, said, _ = ask(at)
        if status == 200 and said.get("authorization_endpoint") and said.get("token_endpoint"):
            break
    else:
        raise NoSignIn("This service has no sign-in page that I can use.")
    if str(said.get("issuer", "")).rstrip("/") != issuer:
        raise ValueError("The sign-in says that it is somebody else. I stopped.")
    if "S256" not in (said.get("code_challenge_methods_supported") or []):
        raise NoSignIn("This service’s sign-in doesn’t protect the code on its way, so I don’t use it.")
    return {"resource": about.get("resource") or service, "scopes": about.get("scopes_supported") or [], "issuer": issuer, "said": bool(said.get("authorization_response_iss_parameter_supported")),
            "authorize": same(said["authorization_endpoint"], service), "token": same(said["token_endpoint"], service), "register": said.get("registration_endpoint") and same(said["registration_endpoint"], service)}


class Back:
    """The one address on this computer where the browser brings the code. It is there for one try and five minutes."""

    def __init__(self, state, issuer, said, home="127.0.0.1"):
        path = "/back" if home == "127.0.0.1" else "/"  # Microsoft knows a program on somebody's own computer as http://localhost, with any port and no path.
        self.code, self.wrong, self.came = None, None, threading.Event()
        back = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                parts, ours = urlsplit(self.path), self.headers.get("Host") == f"{home}:{self.server.server_address[1]}"
                given = {k: v[0] for k, v in parse_qs(parts.query).items()}
                right = ours and (parts.path or "/") == path and hmac.compare_digest(given.get("state", "").encode(), state.encode())
                if right and not back.came.is_set():
                    if (said or "iss" in given) and given.get("iss", "").rstrip("/") != issuer:
                        back.wrong = "The answer came from somebody else. I stopped."
                    elif given.get("error") or not given.get("code"):
                        back.wrong = "You said no there, so I’m not connected." if given.get("error") == "access_denied" else "The service didn’t let me in."
                    else:
                        back.code = given["code"]
                    back.came.set()
                page = DONE.format("You’re signed in. You can close this page." if right and back.code else back.wrong if right else "There is nothing here.").encode()
                self.send_response(200 if right else 404)
                for name, value in {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(page)), "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(page)
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://{home}:{self.server.server_address[1]}{path.rstrip('/')}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def aim(at):
    """What the pass is for, where the service wants to hear it."""
    return {"resource": at["resource"]} if at["resource"] else {}


def tokens(said, before=None):
    if not isinstance(said.get("access_token"), str) or str(said.get("token_type", "bearer")).lower() != "bearer":
        raise ValueError("The service let you in, but gave me nothing to work with.")
    lasts = said.get("expires_in")
    return {"access": said["access_token"], "refresh": said.get("refresh_token") or before, "ends": time.time() + lasts if isinstance(lasts, (int, float)) and lasts > 0 else None}


def sign_in(service, show, client=None, stop=threading.Event(), at=None):
    """Sign in to a service. `show(address)` opens its page for the person. `at` is where, for a service that doesn't say so itself. Returns (what to keep, the tokens), or None if it needs no sign-in."""
    at = at or find(service)
    if not at:
        return None
    state, proof = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    back = Back(state, at["issuer"], at["said"], at.get("home", "127.0.0.1"))
    try:
        if not client:
            if not at["register"]:
                raise NoSignIn("This service only lets programs in that its company knows already.")
            status, said, _ = ask(at["register"], "POST", body={"client_name": NAME, "redirect_uris": [back.address], "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                                                                "token_endpoint_auth_method": "none", "application_type": "native"})
            if status not in (200, 201) or not isinstance(said.get("client_id"), str):
                raise NoSignIn("This service didn’t take me on as a program.")
            client = said["client_id"]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).decode().rstrip("=")
        asked = {"response_type": "code", "client_id": client, "redirect_uri": back.address, "state": state, "code_challenge": challenge, "code_challenge_method": "S256", **aim(at),
                 **({"scope": " ".join(at["scopes"])} if at["scopes"] else {})}
        show(at["authorize"] + ("&" if urlsplit(at["authorize"]).query else "?") + urlencode(asked))
        until = time.monotonic() + WAIT
        while not back.came.wait(.2):
            if stop.is_set() or time.monotonic() > until:
                raise ValueError("Nobody signed in, so I closed it again.")
        if back.wrong:
            raise ValueError(back.wrong)
        status, said, _ = ask(at["token"], "POST", form={"grant_type": "authorization_code", "code": back.code, "redirect_uri": back.address, "client_id": client, "code_verifier": proof, **aim(at)})
        if status != 200:
            raise ValueError("The service didn’t accept the sign-in. Try it once more.")
        return {"token": at["token"], "client": client, "resource": at["resource"]}, tokens(said)
    except Failed as error:
        raise ValueError(str(error)) from None
    finally:
        time.sleep(.3)  # The page that says "You're signed in" is still on its way to the browser.
        back.close()


def renew(held, refresh):
    """New tokens for old ones. The person isn't needed for that until they take it back at the service."""
    try:
        status, said, _ = ask(held["token"], "POST", form={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": held["client"], **aim(held)})
    except Failed:
        return None  # No network just now. The old one may still work.
    if status in (400, 401):
        raise PermissionError("Sign in again. The service doesn’t accept the old sign-in any more.")
    return tokens(said, refresh) if status == 200 else None
