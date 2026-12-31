"""PostgreSQL servers that databases live on: who they are, their passwords, and the encrypted way there.

The engine speaks to a server only on this computer (engine/src/postgres.rs). For one elsewhere, a tunnel opens here: a socket in a folder
that only this person can enter, which leads over TLS to that server and nowhere else. The server's certificate has to be valid for its
name. There is no way to switch that off, only to name the authority that signed it. Passwords are in the keychain.
"""

import atexit
import hashlib
import json
from pathlib import Path
import selectors
import shutil
import socket
import ssl
import struct
import tempfile
import threading

from infra import fence, vault
from .workbench import replace

LOCAL = {"localhost", "127.0.0.1", "::1"}
SSL_REQUEST = struct.pack("!ii", 8, 80877103)


def name(place):
    """What the engine calls this server."""
    return f"{place['user']}@{place['host']}:{place['port']}/{place['database']}"


def reach(host, port, authority=None):
    """An encrypted connection to a PostgreSQL server that has shown who it is."""
    try:
        with fence.way(host):  # A person named this server and signs in to it.
            raw = socket.create_connection((host, port), timeout=10)
    except OSError as error:
        raise ValueError(f"No server answers on {host}, port {port}. {error}") from None
    try:
        raw.sendall(SSL_REQUEST)
        if raw.recv(1) != b"S":
            raise ValueError(f"{host} doesn't encrypt its connections, so no password is sent to it. Switch on ssl in its settings.")
        sure = ssl.create_default_context(cafile=authority)
        sure.minimum_version = ssl.TLSVersion.TLSv1_2
        return sure.wrap_socket(raw, server_hostname=host)
    except ssl.SSLCertVerificationError as error:
        raw.close()
        raise ValueError(f"The certificate of {host} isn't valid: {error.verify_message}. If your company signs its own, name the file of its authority.") from None
    except OSError as error:
        raw.close()
        raise ValueError(f"No encrypted connection to {host}. {error}") from None
    except BaseException:
        raw.close()
        raise


def relay(local, remote):
    """One owner for the TLS session, with at most one chunk queued each way."""
    read, write = selectors.EVENT_READ, selectors.EVENT_WRITE
    outgoing = incoming = b""
    send_on, recv_on = write, read
    local.setblocking(False)
    remote.setblocking(False)
    try:
        with selectors.DefaultSelector() as events:
            events.register(local, read)
            events.register(remote, read)
            while True:
                local_mask = (0 if outgoing else read) | (write if incoming else 0)
                remote_mask = (send_on if outgoing else 0) | (0 if incoming else recv_on)
                for sock, mask in ((local, local_mask), (remote, remote_mask)):
                    if not mask:
                        if sock in events.get_map():
                            events.unregister(sock)
                    elif sock in events.get_map():
                        events.modify(sock, mask)
                    else:
                        events.register(sock, mask)
                # OpenSSL may have decrypted more than the OS currently reports.
                buffered = not incoming and recv_on == read and remote.pending()
                ready = {key.fileobj: mask for key, mask in events.select(0 if buffered else None)}
                here, there = ready.get(local, 0), ready.get(remote, 0)
                if here & write:
                    try:
                        incoming = incoming[local.send(incoming):]
                    except BlockingIOError:
                        pass
                if here & read:
                    try:
                        outgoing = local.recv(65536)
                        if not outgoing:
                            return
                    except BlockingIOError:
                        pass
                if outgoing and there & send_on:
                    try:
                        outgoing = outgoing[remote.send(outgoing):]
                        send_on = write
                    except ssl.SSLWantReadError:
                        send_on = read
                    except ssl.SSLWantWriteError:
                        send_on = write
                if not incoming and (buffered or there & recv_on):
                    try:
                        incoming = remote.recv(65536)
                        if not incoming:
                            return
                        recv_on = read
                    except ssl.SSLWantReadError:
                        recv_on = read
                    except ssl.SSLWantWriteError:
                        recv_on = write
    except OSError:
        return  # The caller closes both endpoints on disconnect.


class Tunnel:
    def __init__(self, host, port, authority):
        self.to = host, port, authority
        self.folder = tempfile.mkdtemp(prefix="rattleos-")  # Only this person can enter it.
        self.path = str(Path(self.folder) / "s")
        self.door = socket.socket(socket.AF_UNIX)
        self.door.bind(self.path)
        self.door.listen(16)
        self.trouble = None
        threading.Thread(target=self.wait, daemon=True).start()

    def wait(self):
        while True:
            try:
                here, _ = self.door.accept()
            except OSError:
                return
            threading.Thread(target=self.lead, args=(here,), daemon=True).start()

    def lead(self, here):
        with here:
            try:
                there = reach(*self.to)
                self.trouble = None
            except ValueError as error:
                self.trouble = str(error)
                return
            with there:
                relay(here, there)

    def close(self):
        self.door.close()
        shutil.rmtree(self.folder, ignore_errors=True)


class Servers:
    def __init__(self, home):
        self.file = home / "bases" / "servers.json"
        self.lock, self.tunnels, self.held = threading.Lock(), {}, {}
        atexit.register(self.close)
        try:
            self.held = json.loads(self.file.read_text())
        except (OSError, ValueError):
            pass

    @staticmethod
    def place(body, schema):
        """Who a person means. The rest is checked by the engine."""
        given = body.get("server")
        if not isinstance(given, dict):
            raise ValueError("Say on which computer the server runs.")
        port = given.get("port") or 5432
        if isinstance(port, str) and port.isdigit():
            port = int(port)
        if type(port) is not int or not 0 < port < 65536:
            raise ValueError("A port is a number up to 65535. PostgreSQL uses 5432 unless someone changed it.")
        words = {k: str(given.get(k) or "").strip() for k in ("host", "database", "user")}
        for key, what in (("host", "Say on which computer the server runs."), ("database", "Say which database on the server to use."), ("user", "Say as whom to sign in.")):
            if not words[key] or len(words[key]) > 200 or any(c in words[key] for c in "@\x00\n\r"):
                raise ValueError(what)
        return {**words, "port": port, "schema": given.get("schema") or schema}

    def sign_in(self, place, password, authority=None):
        """Remember a server. An empty password means that it asks for none."""
        if authority and not Path(authority).expanduser().is_file():
            raise ValueError("The file of the authority isn't there.")
        reference = None
        if password:
            reference = "server/" + hashlib.sha256(name(place).encode()).hexdigest()[:24]
            vault.put(reference, password)
        with self.lock:
            self.held[name(place)] = {"password": reference, "authority": str(Path(authority).expanduser()) if authority else None}
            self.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            replace(self.file, self.held)
            old = [self.tunnels.pop(k) for k in list(self.tunnels) if k[:2] == (place["host"], place["port"])]
        for tunnel in old:
            tunnel.close()

    def forget(self, place):
        with self.lock:
            held = self.held.pop(name(place), None)
            replace(self.file, self.held)
        if held and held["password"]:
            vault.drop(held["password"])

    def known(self, place):
        """The password and the way to one server, in the form that the engine takes."""
        held = self.held.get(name(place))
        if held is None:
            return {}
        return {name(place): {"password": vault.get(held["password"]) if held["password"] else None, "tunnel": self.tunnel(place, held["authority"])}}

    def tunnel(self, place, authority):
        if place["host"] in LOCAL or place["host"].startswith("/"):
            return None
        with self.lock:
            key = place["host"], place["port"], authority  # Whom one sign-in trusts says nothing about another one.
            if key not in self.tunnels:
                self.tunnels[key] = Tunnel(*key)
            return self.tunnels[key].path

    def trouble(self, place):
        """Why the way there is closed, if it is."""
        held = self.held.get(name(place)) or {}
        open_ = self.tunnels.get((place["host"], place["port"], held.get("authority")))
        return open_ and open_.trouble

    def close(self):
        with self.lock:
            for t in self.tunnels.values():
                t.close()
            self.tunnels = {}
