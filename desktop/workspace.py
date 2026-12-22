"""Private loopback service for the optional company window. No model providers."""

from pathlib import Path
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from launcher import __main__ as launcher


class CompanyHandler(launcher.Handler):
    def do_POST(self):
        if self.path not in {"/api/desk/start", "/api/desk/do", "/api/desk/load"}:
            return self.reply(
                403, {"error": "Use manual record controls in this window."}
            )
        super().do_POST()

    def do_GET(self):
        path = self.path.partition("?")[0]
        if (
            path not in {"/", "/api/desk", "/api/desk/history", "/api/desk/assistant"}
            and path not in launcher.PUBLIC
        ):
            return self.reply(404, {})
        super().do_GET()


def serve(home):
    policy = launcher.Policy(True)
    CompanyHandler.desk = launcher.Desk(home, policy, lambda: [], lambda *_: False)
    with launcher.ThreadingHTTPServer(("127.0.0.1", 0), CompanyHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(f"http://127.0.0.1:{server.server_port}/#{launcher.TOKEN}", flush=True)
        try:
            sys.stdin.buffer.read(1)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    serve(Path.home() / "RattleOS")
