"""One careful way to call a web address. It checks certificates, never follows a redirect and never reads without a limit."""

import http.client
import re
import ssl
from urllib.parse import urlsplit

LOCAL = {"localhost", "127.0.0.1", "::1"}


class Failed(Exception):
    """In words for people. `status` is the answer's code, or 0 if there was no answer. `sent` says that it may have been carried out all the same."""

    def __init__(self, text, status=0, sent=False):
        super().__init__(text)
        self.status, self.sent = status, sent


def place(url):
    """1 if the address is another computer, 0 if it is this one. Refuses anything that would send a key in the clear."""
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except (ValueError, AttributeError, TypeError):
        raise ValueError("That isn't a web address.") from None
    if parts.scheme not in ("http", "https") or not host or re.search(r"[\s\x00-\x1f]", url):
        raise ValueError("That isn't a web address. It starts with https://")
    if parts.username or parts.password or parts.fragment:
        raise ValueError("Leave the user name, password and # part out of the address. Keys have a field of their own.")
    if host in LOCAL:
        return 0
    if parts.scheme != "https":
        raise ValueError("An address on another computer has to start with https://")
    return 1


def why(status, host):
    if status in (401, 403):
        return f"{host} refused the key, or it isn't allowed to do this."
    if 300 <= status < 400:
        return f"{host} answered with another address. Use that address directly if you trust it."
    return {404: f"{host} has nothing at this address.", 429: f"{host} asks to wait. Too many calls."}.get(status, f"{host} answered with error {status}.")


class Call:
    """One request. The answer is read by the caller, so that a stream can be followed as it arrives."""

    def __init__(self, method, url, headers=None, body=None, timeout=30):
        place(url)
        parts = urlsplit(url)
        self.host = parts.hostname
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        secure = dict(context=ssl.create_default_context()) if parts.scheme == "https" else {}
        maker = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        self.line = maker(parts.hostname, parts.port, timeout=timeout, **secure)
        sent = False
        try:
            self.line.connect()
            sent = True
            self.line.request(method, path, body, {"User-Agent": "RattleOS/1", **(headers or {})})
            self.answer = self.line.getresponse()
        except ssl.SSLCertVerificationError:
            self.line.close()
            raise Failed(f"{self.host} couldn't prove who it is. Its certificate isn't trusted here.") from None
        except (OSError, http.client.HTTPException) as error:
            self.line.close()
            raise Failed(f"{self.host} didn't answer. {type(error).__name__}.", sent=sent) from None
        self.status = self.answer.status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.line.close()

    def read(self, limit):
        try:
            data = self.answer.read(limit + 1)
        except (OSError, http.client.HTTPException):
            raise Failed(f"{self.host} stopped in the middle of its answer.", sent=True) from None
        if len(data) > limit:
            raise Failed(f"{self.host} sent more than {limit // 1000:,} KB.", sent=True)
        return data

    def check(self):
        if not 200 <= self.status < 300:
            # 501 and 503 say that it wasn't even begun. After any other error on their side, it may have been.
            raise Failed(why(self.status, self.host), self.status, self.status >= 500 and self.status not in (501, 503))
        return self
