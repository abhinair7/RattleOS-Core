"""Private loopback service for the company desktop. No model providers."""

from pathlib import Path
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from launcher import __main__ as launcher
from launcher.desk import named
from launcher.stick import opened


class ManualDesk(launcher.Desk):
    def post(self, path, body):
        # Preview the plan locally. Manual mode cannot create or start agents.
        if path == "/api/desk/builder" and body.get("do") != "say":
            raise ValueError("Manual mode only previews the plan.")
        return super().post(path, body)


class CompanyHandler(launcher.Handler):
    def do_POST(self):
        if self.path not in {
            "/api/desk/look",
            "/api/desk/sql",
            "/api/desk/backups",
            "/api/desk/start",
            "/api/desk/do",
            "/api/desk/load",
            "/api/desk/builder",
            "/api/desk/industry",
            "/api/desk/report",
            "/api/desk/find",
            "/api/desk/source",
            "/api/desk/section",
            "/api/desk/document-answer",
            "/api/desk/documents",
            "/api/desk/remove-document",
            "/api/desk/say",
            "/api/desk/answer",
            "/api/desk/confirm",
            "/api/desk/controls",
            "/api/desk/promise",
            "/api/desk/time",
            "/api/desk/recall",
            "/api/desk/figure",
            "/api/desk/signals",
            "/api/desk/example",
        }:
            return self.reply(
                403,
                {
                    "error": "Manual mode. Model execution, sign-in and permission changes are disabled."
                },
            )
        super().do_POST()

    def do_GET(self):
        path = self.path.partition("?")[0]
        if (
            path
            not in {
                "/",
                "/api/desk",
                "/api/desk/history",
                "/api/desk/connections",
                "/api/desk/assistant",
                "/api/desk/controls",
                "/api/desk/changed",
                "/api/desk/look",
                "/api/desk/schema",
                "/api/desk/supply",
                "/api/desk/planned",
                "/api/desk/quality",
                "/api/desk/industry",
                "/api/desk/decisions",
                "/api/desk/catalog",
                "/api/desk/documents",
                "/api/desk/changes",
                "/api/desk/backups",
                "/api/desk/served",
                "/api/desk/health",
                "/api/desk/assurance",
                "/api/desk/nodes",
                "/api/desk/bench",
                "/api/desk/accounts",
                "/setup",
                "/api/scan",
                "/api/job",
            }
            and path not in launcher.PUBLIC
        ):
            return self.reply(404, {})
        super().do_GET()


def serve(home):
    launcher.ROOT = home
    launcher.POLICY = policy = launcher.Policy(True)
    files = opened(home, named(home))  # Those of a company on a stick are only there while RattleOS has them open.
    CompanyHandler.desk = ManualDesk(files, policy, lambda: [], lambda *_: False, home)
    with launcher.ThreadingHTTPServer(("127.0.0.1", 0), CompanyHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(f"http://127.0.0.1:{server.server_port}/#{launcher.TOKEN}", flush=True)
        try:
            sys.stdin.buffer.read(1)
        finally:
            server.shutdown()
            thread.join()
            CompanyHandler.desk.close()


if __name__ == "__main__":
    serve(Path.home() / "RattleOS")
