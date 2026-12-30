"""A server that answers what it is told to."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading


@contextmanager
def system(answers):
    """A stand-in that gives these answers in turn, as (code, headers, body), and keeps what it was asked."""
    asked = []

    class Here(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.command, self.path, dict(self.headers), self.rfile.read(int(self.headers.get("Content-Length") or 0))))
            code, headers, body = answers(len(asked)) if callable(answers) else answers[len(asked) - 1]
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            for k, v in {**headers, "Content-Length": str(len(raw))}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        do_POST = do_GET

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Here)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", asked
    finally:
        server.shutdown()
        server.server_close()
