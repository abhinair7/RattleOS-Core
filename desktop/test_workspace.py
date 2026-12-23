"""The Mac window's own server, in a disposable home: the same desktop as in a browser, with everything in it."""

import json
from pathlib import Path
from subprocess import PIPE, Popen
import tempfile
import unittest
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

            def request(path, status, body=None, token=url.fragment, headers=None):
                conn = HTTPConnection(url.hostname, url.port, timeout=140)
                try:
                    conn.request(
                        "GET" if body is None else "POST",
                        path,
                        body if body is None or isinstance(body, bytes) else json.dumps(body),
                        {"X-Token": token, **(headers or {})},
                    )
                    response = conn.getresponse()
                    data = response.read()
                    assert response.status == status, (path, response.status)
                    return data
                finally:
                    conn.close()

            assert b"desk.js" in request("/", 200)
            request("/api/desk", 401, token="")
            assert json.loads(request("/api/desk", 200))["company"] is None
            request("/api/desk/start", 200, {"name": "Test records", "sample": True})
            assert (Path(tmp) / "RattleOS/company/company.sqlite").is_file()
            state = json.loads(request("/api/desk", 200))
            assert state["company"]["name"] == "Test records"
            # The records answer without any model, also in the window.
            told = json.loads(request("/api/desk/ask", 200, {"text": "Who owes us money?"}))["chat"][-1]
            assert told["found"]["records"], told
            problem = {
                "do": "say",
                "text": "Every shift, report machines that stopped on the factory floor"
            }
            solved = request("/api/desk/builder", 200, problem)
            assert json.loads(solved)["plan"]["app"] == "production"
            assert json.loads(solved)["talk"]["issues"] == ["stops"]
            request("/api/desk/builder", 400, {"do": "build"})
            request("/api/desk/builder", 401, problem, token="")
            request("/api/desk/report", 200, {"report": "ai", "days": 7})
            request("/api/desk/supply", 200)
            assert json.loads(request("/api/desk/planned", 200))["jobs"]
            assert json.loads(request("/api/desk/quality", 200))["measures"]
            request("/api/desk/time", 200, {"days": 28})
            request("/api/desk/planned", 401, token="")
            request("/api/desk/catalog", 200)
            request("/api/desk/catalog", 401, token="")
            assert json.loads(request("/api/desk/documents", 200))["rows"] == []
            query = {"text": "pump pressure"}
            assert json.loads(request("/api/desk/document-answer", 200, query))["sources"] == []
            request("/api/desk/document-answer", 401, query, token="")
            upload = "/api/desk/documents"
            headers = {"X-Name": "Manual.txt", "Content-Type": "application/octet-stream"}
            request(upload, 401, b"Pump pressure is 18 bar.", token="", headers=headers)
            current = json.loads(request(upload, 200, b"Pump pressure is 20 bar.", headers=headers))["added"]
            headers["X-Replaces"] = str(current)
            revised = json.loads(request(upload, 200, b"Pump pressure is 30 bar.", headers=headers))["added"]
            answer = json.loads(request("/api/desk/document-answer", 200, query))
            assert "30 bar" in answer["text"] and answer["sources"][0]["document"] == revised
            assert b"20 bar" not in request("/api/desk/find", 200, query)
            request("/api/desk/source", 200, {"passage": answer["sources"][0]["passage"]})
            request("/api/desk/remove-document", 200, {"id": revised})
            assert not json.loads(request("/api/desk/find", 200, query))
            assert solved == request("/api/desk/builder", 200, problem)
            request("/api/desk/controls", 401, {"what": "invalid"}, token="")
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
            request("/api/desk/say", 401, {"text": "Open stock"}, token="")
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
            # Nothing is closed because it is the Mac window. A model that isn't there is said, and not refused.
            missing = json.loads(request("/api/desk/ask", 400, {"text": "Write a poem about the sea.", "model": "nobody", "anyway": True}))
            assert "Not allowed" not in missing["error"]
        finally:
            child.stdin.close()
            child.wait(timeout=5)
        assert child.returncode == 0
        print(
            "Company setup, readback, access checks, answers without a model and shutdown passed"
        )


class Workspace(unittest.TestCase):
    def test_isolated_desktop(self):
        check()


if __name__ == "__main__":
    check()
