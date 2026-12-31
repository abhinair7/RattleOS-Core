"""Nothing leaves this program unless somebody signed in there, or just asked for it.

Python tells a hook about every connection before it is made, and about every name before it is looked up, since a name alone can carry something
out. The hook refuses all that isn't named. Once it is up, nothing in the program can take it down again. It holds the program that it is in: a helper
runs in a cell of its own (infra/cell.py), and those of ours put up the same fence for their one place.
"""

from collections import deque
from contextlib import contextmanager
import ipaddress
import socket
import sys
import threading
import time

NOBODY = "192.0.2.1"  # Kept for examples, so nobody has it. Rattle OS asks its own routes with it and sends nothing.
LOOKS, GOES = ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"), ("socket.connect", "socket.sendto", "socket.sendmsg")


class Blocked(ConnectionRefusedError):
    """An OSError, so that whoever wanted to go there takes it as "not reachable"."""


up, named = False, dict
stopped, went, names, asked = deque(maxlen=200), {}, {}, threading.local()


def here(host):
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode("ascii", "replace")
    if not isinstance(host, str) or host in ("", "localhost", NOBODY):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def allowed(host):
    places = [*getattr(asked, "places", ()), *named()]
    return any(host == p or host.endswith("." + p) for p in map(str.lower, places) if p)


def check(event, args):
    if event not in GOES and event not in LOOKS:
        return
    if event in GOES:
        where = args[1] if len(args) > 1 else None
        if not isinstance(where, tuple):  # A file of this computer, or a line that is open already.
            return
        host = where[0]
    else:
        host = args[0]
    if here(host):
        return
    host = (host.decode("ascii", "replace") if isinstance(host, (bytes, bytearray)) else host).lower().rstrip(".")
    name = names.get(host, host) if event in GOES else host
    if not allowed(name):
        stopped.append((time.time(), name))
        raise Blocked(f"Nothing goes to {name}, since nobody signed in there.")
    if event in GOES:
        went[name] = time.time()


def put_up(places):
    """`places` gives the names that somebody signed in to, each time it is asked."""
    global up, named
    if up:
        raise RuntimeError("The fence is up already.")
    look = socket.getaddrinfo

    def looked(host, *more, **others):
        found = look(host, *more, **others)
        if not here(host):
            name = host.decode() if isinstance(host, bytes) else host
            if len(names) > 5000:
                names.clear()
            names.update({f[4][0].lower(): name.lower().rstrip(".") for f in found})
        return found
    socket.getaddrinfo, named, up = looked, places, True
    sys.addaudithook(check)


@contextmanager
def way(*places):
    """Open for what a person asked for right now, in this thread and for this long: to look up a model, or to sign in to a database."""
    before = getattr(asked, "places", ())
    asked.places = (*before, *places)
    try:
        yield
    finally:
        asked.places = before
