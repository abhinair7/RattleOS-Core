"""Require the full business launcher checkout and test the window in a disposable home."""

import json
from pathlib import Path
from subprocess import PIPE, Popen
import tempfile
from urllib.parse import urlsplit
from http.client import HTTPConnection


def check():
    with tempfile.TemporaryDirectory() as tmp, Popen(
        ["/usr/bin/python3", "-I", "desktop/workspace.py"],
        env={"HOME": tmp, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
        stdin=PIPE,
        stdout=PIPE,
    ) as child:
        try:
            url = urlsplit(child.stdout.readline().decode().strip())
            assert url.hostname == "127.0.0.1" and len(url.fragment) == 32

            def request(path, status, body=None, token=url.fragment):
                conn = HTTPConnection(url.hostname, url.port, timeout=140)
                try:
                    conn.request(
                        "GET" if body is None else "POST",
                        path,
                        None if body is None else json.dumps(body),
                        {"X-Token": token},
                    )
                    response = conn.getresponse()
                    data = response.read()
                    assert response.status == status, (path, response.status)
                    return data
                finally:
                    conn.close()

            assert b"desk.js" in request("/", 200)
            request("/api/desk", 403, token="")
            assert json.loads(request("/api/desk", 200))["company"] is None
            request("/api/desk/start", 200, {"name": "Test records", "sample": True})
            assert (Path(tmp) / "RattleOS/company/company.sqlite").is_file()
            state = json.loads(request("/api/desk", 200))
            assert (
                state["company"]["name"] == "Test records"
                and state["assistant"]["models"] == []
            )
            problem = {
                "text": "Every shift, report machines that stopped on the factory floor"
            }
            solved = request("/api/desk/solve", 200, problem)
            assert json.loads(solved)["ranked"][0]["fit"] == 100
            assert solved == request("/api/desk/solve", 200, problem)
            request("/api/desk/controls", 403, {"what": "invalid"}, token="")
            request("/api/desk/controls", 400, {"what": "invalid"})
            request("/api/desk/accounts", 200)
            for (
                page
            ) in "changed look schema changes backups health nodes bench".split():
                request("/api/desk/" + page, 200)
            evidence = json.loads(request("/api/desk/assurance", 200))
            assert evidence["proof"]["ok"] and evidence["compiled"] == "translated"
            request("/api/desk/sql", 200, {"text": "SELECT name FROM company"})
            request("/api/desk/sql", 400, {"text": "DELETE FROM company"})
            request("/api/desk/backups", 200, {"make": True})
            links = json.loads(request("/api/desk/connections", 200))
            assert "production" in links["apps"]
            request("/api/desk/connect", 403, {})
            request("/api/desk/say", 403, {"text": "Open stock"}, token="")
            go = json.loads(request("/api/desk/say", 200, {"text": "Open stock"}))
            assert go["kind"] == "open" and go["app"] == "stock"
            addition = {"text": "add a customer named Valley Tools"}

            def count():
                return len(json.loads(request("/api/desk", 200))["customers"])

            before = count()

            def propose():
                change = json.loads(request("/api/desk/say", 200, addition))
                assert change["kind"] == "do" and "Valley Tools" in str(
                    change["details"]
                )
                return {"id": change["id"], "yes": True}

            old = propose()
            pending = propose()
            request("/api/desk/confirm", 400, old)
            assert count() == before
            request("/api/desk/confirm", 200, pending)
            request("/api/desk/confirm", 400, pending)
            assert count() == before + 1
            request("/setup", 200)
            request("/api/scan", 200)
            for endpoint in (
                "desk/ask",
                "desk/nodes",
                "desk/emit",
                "desk/pulls",
                "desk/capacity",
                "desk/plan",
                "desk/signin",
                "desk/allow",
                "desk/decide",
                "setup",
            ):
                request("/api/" + endpoint, 403, {})
        finally:
            child.stdin.close()
            child.wait(timeout=5)
        assert child.returncode == 0
        print(
            "Company setup, readback, access checks, disabled models and shutdown passed"
        )


if __name__ == "__main__":
    check()
