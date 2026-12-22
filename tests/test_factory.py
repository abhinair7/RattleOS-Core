"""The factory link and Grafana, through the real gate, against servers on this computer. Runs where RATTLEOS_TEST_TOOLS holds their tools."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

from infra import install
from launcher import connections
from launcher.policy import HOST, PROJECT, Policy

PLANT = '''
import asyncio, sys
from asyncua import Server
async def main():
    server = Server(); await server.init(); server.set_endpoint(sys.argv[1])
    space = await server.register_namespace("plant")
    mill = await server.nodes.objects.add_object(space, "Mill 2")
    heat = await mill.add_variable(space, "Spindle temperature", 71.5)
    await heat.set_writable()
    async with server:
        print("up", flush=True)
        while sys.stdin.isatty() or await asyncio.to_thread(sys.stdin.readline):
            pass
asyncio.run(main())
'''
TOOLS = Path(os.environ.get("RATTLEOS_TEST_TOOLS", "/nowhere"))


def has(name):
    return install.installed(TOOLS, name)


class Dashboards(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *_):
        pass

    def do_GET(self):
        Dashboards.seen.append((self.command, self.path, self.headers.get("Authorization")))
        data = json.dumps([{"uid": "a1", "title": "Furnaces", "type": "dash-db", "url": "/d/a1"}] if "/api/search" in self.path else {}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET


@unittest.skipUnless(HOST.is_file(), "needs make host")
class FactoryTest(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        home = Path(held.name).resolve()
        for change in (mock.patch.object(connections.gateway, "PROFILES", home / "profiles"), mock.patch.dict(os.environ, {"RATTLEOS_TEST_KEY": "viewer-token"})):
            change.start()
            self.addCleanup(change.stop)
        (home / "company").mkdir()
        self.links = connections.Connections(home / "company", "test", Policy(True))
        self.links.profile.folder.mkdir(parents=True, exist_ok=True)
        (self.links.profile.folder / "tools").symlink_to(TOOLS)

    def connect(self, **body):
        ident = self.links.save(body)["id"]
        until = time.time() + 60
        while time.time() < until:
            c = next(c for c in self.links.view()["connections"] if c["id"] == ident)
            if c["state"] != "new" and not c["checking"]:
                self.assertEqual(c["state"], "ready", c["said"])
                return c
            time.sleep(.05)
        self.fail("It never answered")

    def start(self, ident, env=None):
        """The assistant's own way in, with every tool allowed."""
        self.links.allow({"id": ident, "app": "assistant", "on": True, "consent": True})
        tools = next(c for c in self.links.view()["connections"] if c["id"] == ident)["tools"]
        self.links.allow({"id": ident, "tools": {t: "allow" for t in tools}})
        return connections.Session(self.links.config("assistant")[ident])

    @unittest.skipUnless(has("opcua"), "needs the opcua tool")
    def test_machines_are_read_and_can_never_be_changed(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            address = f"opc.tcp://127.0.0.1:{s.getsockname()[1]}/plant"
        python = install.program(TOOLS, "opcua")
        plant = subprocess.Popen([str(python), "-c", PLANT, address], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(plant.stdout.close)
        self.addCleanup(plant.wait, 20)
        self.addCleanup(plant.kill)
        self.addCleanup(plant.stdin.close)
        self.assertEqual(plant.stdout.readline().strip(), "up")
        c = self.connect(ready="opcua", target=address)
        self.assertEqual({n: t["mode"] for n, t in c["tools"].items()}, {"browse": "ask", "read": "ask", "history": "ask"})
        with self.start(c["id"]) as session:
            session.tools()
            call = lambda name, given: session.ask("tools/call", {"name": name, "arguments": given})
            top = {i["name"]: i["node"] for i in call("browse", {})["structuredContent"]["items"]}
            inside = call("browse", {"node": top["Mill 2"]})["structuredContent"]["items"]
            self.assertEqual([i["name"] for i in inside], ["Spindle temperature"])
            said = call("read", {"nodes": [inside[0]["node"], "ns=9;s=none"]})["structuredContent"]["values"]
            self.assertEqual((said[0]["value"], said[0]["quality"]), (71.5, "Good"))
            self.assertNotEqual(said[1].get("quality"), "Good")
            self.assertIn("error", session.ask("tools/call", {"name": "write", "arguments": {}}, raw=True))
        source = (PROJECT / "apps/opcua.py").read_text()
        self.assertIsNone(re.search(r"write_(value|attribute|params)|call_method|set_value|set_attribute", source))

    @unittest.skipUnless(has("grafana"), "needs the grafana tool")
    def test_grafana_only_reads_and_gets_its_key_from_the_store(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Dashboards)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = f"http://127.0.0.1:{server.server_port}"
        with self.assertRaisesRegex(ValueError, "needs a key"):
            self.links.save({"ready": "grafana", "target": address})
        c = self.connect(ready="grafana", target=address, key="env:RATTLEOS_TEST_KEY")
        self.assertTrue(all(t["mode"] == "ask" for t in c["tools"].values()))
        self.assertIn("search_dashboards", c["tools"])
        changing = [n for n in c["tools"] if re.match(r"(create|update|delete|patch|add|install)_", n)]
        self.assertEqual(changing, [])
        self.assertNotIn("viewer-token", self.links.file.read_text())
        with self.start(c["id"]) as session:
            session.tools()
            self.assertIn("Furnaces", json.dumps(session.ask("tools/call", {"name": "search_dashboards", "arguments": {"query": "furnace"}})))
        self.assertIn("Bearer viewer-token", {key for _, _, key in Dashboards.seen})

    def test_wrong_addresses_are_refused(self):
        for bad in ("http://10.0.0.1:4840", "opc.tcp://user:pass@10.0.0.1:4840", "opc.tcp://a b:1", "opc.tcp://"):
            with self.assertRaises(ValueError, msg=bad), mock.patch.object(connections.shutil, "which", lambda name: name):
                self.links.save({"ready": "opcua", "target": bad})
        with self.assertRaises(ValueError), mock.patch.object(connections.shutil, "which", lambda name: name):
            self.links.save({"ready": "grafana", "target": "http://grafana.example.com", "key": "k"})


if __name__ == "__main__":
    unittest.main()
