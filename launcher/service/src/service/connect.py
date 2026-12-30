"""Another system over HTTP: REST with its pages, or GraphQL. It asks again only when that is harmless, and waits as long as the other side says.
`shape` is for systems that nobody described: it shows what an answer is made of, without showing anybody's data."""

from __future__ import annotations

from collections import Counter
import json
import time
from typing import Any, Dict, Iterator, List, Mapping, Optional, Tuple, Union
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

Place = Union[str, Tuple[str, ...]]
SOAP = "http://schemas.xmlsoap.org/soap/envelope/"


class Refused(RuntimeError):
    """The other side said no, or nothing at all. `code` is its number, and 0 if nothing came."""

    def __init__(self, code: int, said: str) -> None:
        super().__init__(f"{code}: {said}" if code else said)
        self.code = code


class SignIn:
    """The sign-in of a program, over OAuth 2 (client credentials): System(address, SignIn(...)). A pass is fetched when it's needed, and again a minute before it ends."""

    def __init__(self, address: str, name: str, secret: str, scope: str = "") -> None:
        self.address, self.body, self.key, self.until = address, {"grant_type": "client_credentials", "client_id": name, "client_secret": secret, **({"scope": scope} if scope else {})}, "", 0.0

    def __call__(self) -> Dict[str, str]:
        if time.time() > self.until - 60:
            try:
                with urlopen(Request(self.address, urlencode(self.body).encode(), {"Accept": "application/json"}), timeout=30) as answer:
                    said = json.loads(answer.read())
            except HTTPError as error:  # What it says may repeat the secret, so only its number goes on.
                raise Refused(error.code, "The sign-in was refused.") from None
            self.key, self.until = said["access_token"], time.time() + float(said.get("expires_in", 300))
        return {"Authorization": f"Bearer {self.key}"}


class System:
    def __init__(self, address: str, headers: Union[None, Mapping[str, str], SignIn] = None, seconds: float = 30, tries: int = 4) -> None:
        self.address, self.headers, self.seconds, self.tries = address.rstrip("/") + "/", headers or {}, seconds, tries
        self.failed, self.rests = 0, 0.0  # After five calls in a row without an answer nobody asks for half a minute. So one system that is down doesn't hold up all others.

    def call(self, method: str, path: str, body: Any = None, key: str = "", **query: Any) -> Any:
        """`key` makes a change safe to send again, for systems that know Idempotency-Key. Without it, a change is sent once."""
        url = urljoin(self.address, path.lstrip("/") if "://" not in path else path) + (f"?{urlencode(query)}" if query else "")
        if urlsplit(url).netloc != urlsplit(self.address).netloc:  # A next page elsewhere would get the key to this one.
            raise Refused(0, "That address belongs to another system.")
        if self.failed >= 5 and time.monotonic() < self.rests:
            raise Refused(0, "It hasn't answered five times in a row, so it gets half a minute of rest.")
        headers = {"Accept": "application/json", **(self.headers() if isinstance(self.headers, SignIn) else self.headers), **({"Content-Type": "application/json"} if body is not None else {}), **({"Idempotency-Key": key} if key else {})}
        request = Request(url, json.dumps(body).encode() if body is not None else None, headers, method=method)
        again = method in ("GET", "HEAD", "PUT", "DELETE") or bool(key)
        for n in range(self.tries):
            wait = 2.0**n / 2
            try:
                with urlopen(request, timeout=self.seconds) as answer:
                    raw = answer.read()
                    self.failed = 0
                    return json.loads(raw) if raw.strip() else None
            except HTTPError as error:
                if error.code == 429 or (error.code >= 500 and again):
                    told = error.headers.get("Retry-After", "")
                    wait = min(float(told), 60) if told.isdigit() else wait
                    last = Refused(error.code, error.reason)
                elif error.code >= 500:
                    self.fails()
                    raise Refused(error.code, error.read(300).decode("utf-8", "replace")) from error
                else:
                    self.failed = 0  # A no is an answer too.
                    raise Refused(error.code, error.read(300).decode("utf-8", "replace")) from error
            except (URLError, TimeoutError, OSError) as error:
                last = Refused(0, f"No answer: {error}")
                if not again:
                    self.fails()
                    raise last from error
            if n + 1 < self.tries:
                time.sleep(wait)
        self.fails()
        raise last

    def fails(self) -> None:
        self.failed, self.rests = self.failed + 1, time.monotonic() + 30

    def pages(self, path: str, rows: Place, following: Place, token: str = "", **query: Any) -> Iterator[Dict[str, Any]]:
        """Each row of all pages. `rows` and `following` name the places of the rows and of the next page's address, such as "tickets" and "links.next".
        Some systems give a word for the next page and no address. Then `token` is the name under which they want it back."""
        seen = set()
        answer = self.call("GET", path, **query)
        while True:
            yield from at(answer, rows) or []
            link = at(answer, following)
            if not link or link in seen:
                return
            seen.add(link)
            answer = self.call("GET", path, **{**query, token: link}) if token else self.call("GET", link)

    def graphql(self, query: str, path: str = "graphql", **given: Any) -> Any:
        """GraphQL answers 200 even when it failed, so its own list of errors is what counts."""
        answer = self.call("POST", path, {"query": query, "variables": given})
        if answer.get("errors"):
            raise Refused(200, "; ".join(str(e.get("message")) for e in answer["errors"][:3]))
        return answer["data"]


    def soap(self, path: str, space: str, name: str, action: str = "", **given: Any) -> Dict[str, Any]:
        """One call to an old system over SOAP 1.1. It is sent once, for nobody knows whether a second one would do it again."""
        body = ElementTree.Element(f"{{{SOAP}}}Envelope")
        call = ElementTree.SubElement(ElementTree.SubElement(body, f"{{{SOAP}}}Body"), f"{{{space}}}{name}")
        for key, value in given.items():
            ElementTree.SubElement(call, f"{{{space}}}{key}").text = str(value)
        url = urljoin(self.address, path.lstrip("/"))
        if urlsplit(url).netloc != urlsplit(self.address).netloc:
            raise Refused(0, "That address belongs to another system.")
        headers = {**(self.headers() if isinstance(self.headers, SignIn) else self.headers), "Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{action or name}"'}
        try:
            with urlopen(Request(url, ElementTree.tostring(body, "utf-8", xml_declaration=True), headers, method="POST"), timeout=self.seconds) as answer:
                code, raw = answer.status, answer.read()
        except HTTPError as error:
            code, raw = error.code, error.read()  # A fault comes with 500 and says why.
        except (URLError, TimeoutError, OSError) as error:
            raise Refused(0, f"No answer: {error}") from error
        if b"<!DOCTYPE" in raw:  # SOAP has none, and one could blow up the reader.
            raise Refused(code, "That isn't a SOAP answer.")
        try:
            inside = ElementTree.fromstring(raw).find(f"{{{SOAP}}}Body")
        except ElementTree.ParseError as error:
            raise Refused(code, "That isn't a SOAP answer.") from error
        if inside is None or not len(inside):
            raise Refused(code, "That isn't a SOAP answer.")
        said = tree(inside[0])
        if inside[0].tag == f"{{{SOAP}}}Fault" or code >= 400:
            raise Refused(code, str(said.get("faultstring") if isinstance(said, dict) else said))
        return said if isinstance(said, dict) else {}


def tree(node: ElementTree.Element) -> Any:
    """XML as plain values. What stands there more than once becomes a list."""
    if not len(node):
        return (node.text or "").strip()
    out: Dict[str, Any] = {}
    for child in node:
        name, value = child.tag.rpartition("}")[2], tree(child)
        out[name] = value if name not in out else [*(out[name] if isinstance(out[name], list) else [out[name]]), value]
    return out


def at(answer: Any, place: Place) -> Any:
    """What stands at "links.next", or at ("@odata.nextLink",) where a name has a dot in it."""
    for name in place.split(".") if isinstance(place, str) else place:
        answer = answer.get(name) if isinstance(answer, dict) else None
    return answer


def shape(rows: List[Any]) -> Dict[str, str]:
    """Each field, what kind of thing it holds, and how often it's filled. No value is shown."""
    kinds: Dict[str, Counter] = {}

    def walk(value: Any, place: str) -> None:
        if isinstance(value, dict):
            for name, inner in value.items():
                walk(inner, f"{place}.{name}" if place else str(name))
        elif isinstance(value, list):
            for inner in value[:20]:
                walk(inner, f"{place}[]")
        else:
            kinds.setdefault(place, Counter())["empty" if value in (None, "") else type(value).__name__] += 1

    for row in rows:
        walk(row, "")
    names = {"str": "text", "int": "whole number", "float": "number", "bool": "yes or no"}
    return {place: f"{' or '.join(names.get(k, k) for k, _ in found.most_common() if k != 'empty') or 'always empty'}, filled in {1 - found['empty'] / sum(found.values()):.0%}" for place, found in sorted(kinds.items())}
