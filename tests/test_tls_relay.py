"""Use real TLS over connected sockets without binding a network port."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import unittest

from launcher.servers import relay


class Relay(unittest.TestCase):
    def test_concurrent_traffic_and_shutdown(self):
        with tempfile.TemporaryDirectory() as folder:
            cert, key = (str(Path(folder) / n) for n in ("server.pem", "server.key"))
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-subj", "/CN=db.test", "-addext", "subjectAltName=DNS:db.test",
                            "-keyout", key, "-out", cert], check=True, capture_output=True)
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(cert, key)
            client = ssl.create_default_context(cafile=cert)
            app, local = socket.socketpair()
            raw, peer = socket.socketpair()
            for sock in (app, local, raw, peer):
                sock.settimeout(10)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192)
            def bridge():
                with local, raw, client.wrap_socket(raw, server_hostname="db.test") as remote:
                    relay(local, remote)

            def exchange(sock, sent, expected):
                for i in range(128):
                    payload = bytes([sent]) * (4096 + i)
                    sock.sendall(payload)
                    data = bytearray()
                    while len(data) < len(payload):
                        chunk = sock.recv(min(997, len(payload) - len(data)))
                        self.assertTrue(chunk)
                        data.extend(chunk)
                    self.assertEqual(data, bytes([expected]) * len(payload))

            with ThreadPoolExecutor(2) as pool, app, peer:
                running = pool.submit(bridge)
                with server.wrap_socket(peer, server_side=True) as db:
                    work = pool.submit(exchange, app, 12, 24)
                    exchange(db, 24, 12)
                    work.result(timeout=10)
                self.assertEqual(app.recv(1), b"")
                running.result(timeout=10)
