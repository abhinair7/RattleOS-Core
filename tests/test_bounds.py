"""What no AI may do here, whatever an app's own rules say, and the log of every change to these rules."""

from contextlib import closing, suppress
import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from apps import business, store
from launcher import bounds, connections, desk, gateway
from launcher.policy import HOST, Policy

HERE = {"id": "small", "label": "Small", "cloud": False}
AWAY = {"id": "claude", "label": "Claude", "cloud": True}
KEY = "key-that-no-log-may-hold"


class Tools(BaseHTTPRequestHandler):
    """A connection's server, on this computer. Rattle OS takes it for one elsewhere until a person says otherwise."""

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "id" not in body:
            self.send_response(202)
            self.end_headers()
            return
        said = {"initialize": {"protocolVersion": connections.VERSION, "capabilities": {"tools": {}}, "serverInfo": {"name": "t", "version": "1"}},
                "tools/list": {"tools": [{"name": "part", "description": "Look up a part", "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}}]},
                "tools/call": {"content": [{"type": "text", "text": "called"}]}}[body["method"]]
        raw = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": said}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Company(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        mock = patch.object(gateway, "PROFILES", self.home / "profiles")
        mock.start()
        self.addCleanup(mock.stop)
        self.models = [dict(HERE), dict(AWAY)]
        self.desk = self.open()
        self.desk.start({"name": "Orion", "sample": True})

    def open(self):
        return desk.Desk(self.home / "os", Policy(True), lambda: self.models, lambda *_: None)

    def post(self, name, body):
        return self.desk.post(f"/api/desk/{name}", body)

    def log(self):
        with closing(business.connect(self.desk.file)) as db:
            return [(r[0], json.loads(r[1])) for r in db.execute("SELECT result, arguments FROM changes WHERE operation='rule' ORDER BY id")]

    def said(self):
        return [line for line, _ in self.log()]


class BoundsTest(Company):
    # Nothing leaves

    def test_nothing_leaves_whatever_the_apps_say(self):
        self.desk.bounds.change({"model": "claude", "on": True}, self.desk.every())
        self.assertEqual({m["id"] for m in self.desk.choices()}, {"small", "claude"})
        self.post("bounds", {"sealed": True})
        self.assertEqual([m["id"] for m in self.desk.choices()], ["small"])
        with self.assertRaisesRegex(ValueError, "sends nothing out of this computer, and Claude runs elsewhere"):
            self.desk.chosen("assistant", "claude", True)
        self.assertEqual(self.desk.chosen("assistant")["id"], "small")
        for app in connections.APPS:
            self.assertTrue(self.desk.links.rule(app)["private"], app)
            self.assertFalse(self.desk.links.own(app)["private"], app)
            with self.assertRaisesRegex(ValueError, "can't open web pages"):
                self.desk.pages(app)
        with self.assertRaisesRegex(ValueError, "sends nothing out of this computer"):
            self.post("serve", {"url": "https://models.example.com", "name": "Ours"})
        for ident in ("claude", "codex", "cursor"):
            with patch("launcher.toolbox.find", return_value="/usr/bin/true"), self.assertRaisesRegex(ValueError, "sends nothing out of this computer"):
                self.post("toolbox", {"id": ident, "do": "run", "what": "Open"})
        with self.assertRaisesRegex(SystemExit, "sends nothing out of this computer"):
            bounds.alone(self.desk.home)
        # An app's own rule that is set meanwhile stays what the person chose, and holds again later.
        self.post("govern", {"app": "stock", "consent": False})
        self.assertFalse(self.desk.links.own("stock")["private"])
        self.post("bounds", {"sealed": False})
        self.assertFalse(self.desk.links.rule("stock")["private"])
        self.desk.pages("agents")
        self.assertIsNone(bounds.alone(self.desk.home))

    def test_private_data_of_agents_also_keeps_them_off_the_web(self):
        self.desk.links.govern({"app": "agents", "private": True})
        with self.assertRaisesRegex(ValueError, "The data of Agents stays on this computer"):
            self.desk.pages("agents")
        self.desk.pages("assistant")

    def test_a_damaged_file_opens_nothing(self):
        for text in ("{", "[]", '{"sealed": false}', '{"sealed": 0, "fresh": true, "models": {}}', '{"sealed": false, "fresh": true, "models": {"small": "no"}}', '{"sealed": false, "fresh": true, "models": [], "x": 1}', "null"):
            self.desk.bounds.file.write_text(text)
            self.assertTrue(self.desk.bounds.sealed(), text)
            self.assertEqual(self.desk.choices(), [], text)
            with self.assertRaisesRegex(ValueError, "can't be read"):
                self.desk.chosen("assistant", "small")
        self.assertIn("can't be read", self.desk.limits()["trouble"])
        self.post("bounds", {"model": "small", "on": True})
        self.assertEqual([m["id"] for m in self.desk.choices()], ["small"])
        self.assertTrue(self.desk.bounds.sealed())

    # Single models

    def test_no_outside_model_is_on_board(self):
        self.assertEqual([m["id"] for m in self.desk.choices()], ["small"])
        self.assertEqual({m["id"]: m["on"] for m in self.desk.limits()["models"]}, {"small": True, "claude": False})
        for model in ("claude", None):
            self.models[:] = [dict(AWAY)]
            with self.assertRaisesRegex(ValueError, "isn’t part of Mello. What you ask it would leave this computer"):
                self.desk.chosen("assistant", model, True)
        self.post("bounds", {"fresh": False})  # Whoever makes a rule for new models doesn't let one in by that.
        self.post("bounds", {"fresh": True})
        self.assertEqual(self.desk.choices(), [])
        self.post("bounds", {"model": "claude", "on": True})
        self.assertEqual([m["id"] for m in self.desk.choices()], ["claude"])
        self.assertIn("claude may work here.", self.said())

    def test_a_model_that_is_off_works_nowhere(self):
        self.desk.bounds.change({"model": "claude", "on": True}, self.desk.every())
        self.post("bounds", {"model": "small", "on": False})
        self.assertEqual([m["id"] for m in self.desk.choices()], ["claude"])
        self.assertEqual(self.desk.agents.models(), [])
        with self.assertRaisesRegex(ValueError, "Small is turned off"):
            self.desk.chosen("stock", "small")
        self.assertIn("turned off", self.desk.bases.barred("small"))
        # An app whose own rule names it says why it can't answer.
        self.post("bounds", {"model": "small", "on": True})
        self.desk.links.govern({"app": "stock", "place": "here", "model": "small"})
        self.post("bounds", {"model": "small", "on": False})
        with self.assertRaisesRegex(ValueError, "Small is turned off"):
            self.desk.chosen("stock")
        for bad in ({"model": "none", "on": False}, {"model": "small"}, {"sealed": 1}, {"sealed": True, "fresh": True}, {}):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.desk.bounds.change(bad, self.desk.every())

    def test_a_new_model_waits_if_a_person_wants_that(self):
        self.desk.bounds.change({"model": "claude", "on": True}, self.desk.every())
        self.post("bounds", {"fresh": False})
        self.models.append({"id": "late", "label": "Late", "cloud": False})
        self.assertEqual({m["id"] for m in self.desk.choices()}, {"small", "claude"})
        with self.assertRaisesRegex(ValueError, "Late is new"):
            self.desk.chosen("assistant", "late")
        self.post("bounds", {"model": "late", "on": True})
        self.assertEqual(self.desk.chosen("assistant", "late")["id"], "late")

    def test_less_stops_what_is_running_and_more_does_not(self):
        with patch.object(self.desk, "interrupt") as stop:
            self.desk.limits({"model": "small", "on": False})
            self.desk.limits({"sealed": True})
            self.desk.limits({"fresh": False})
            self.assertEqual(stop.call_count, 3)
            self.desk.limits({"sealed": False})
            self.desk.limits({"fresh": True})
            self.desk.limits({"model": "small", "on": True})
            self.assertEqual(stop.call_count, 3)

    # All customers

    def test_all_customers_stay_also_those_to_come(self):
        change = lambda operation, **given: self.desk.confirm({"id": self.desk.do({"name": operation, "arguments": given})["id"], "yes": True})
        there = business.run(self.desk.file, "customers", {})
        self.assertTrue(there)
        change("keep_here", every="customer", stays=True)
        self.assertEqual(self.desk.holds_back(), {"customer": "all"})
        change("add_customer", name="Later & Sons")
        self.assertEqual(business.run_veiled(self.desk.file, "customers", {}), [])
        self.assertEqual(business.run_veiled(self.desk.file, "orders", {}), [])
        self.assertTrue(business.run_veiled(self.desk.file, "products", {}))
        self.assertEqual(self.desk.names("What does Later & Sons owe?"), ["Later & Sons"])
        self.assertTrue(self.desk.veiled(True))
        self.assertFalse(self.desk.veiled(False))
        self.assertNotIn("customers", self.desk.open())
        with self.assertRaisesRegex(ValueError, "All customers stay"):
            change("keep_here", customer="Later & Sons", stays=False)
        change("keep_here", every="customer", stays=False)
        self.assertEqual(len(business.run_veiled(self.desk.file, "customers", {})), len(there) + 1)

    def test_a_name_that_stays_is_nowhere_in_what_a_model_elsewhere_reads(self):
        """It is written into every text that a person can write, table by table, also into those that somebody adds later."""
        name = next(c["name"] for c in business.run(self.desk.file, "customers", {}))
        business.run(self.desk.file, "keep_here", {"customer": name, "stays": True})
        fixed, tried = re.compile(r"[\d:T. -]*|[\[{].*|[A-Z]{3}|open|shipped|cancelled|received|rework|scrap|customer|start|product|material"), []
        with closing(sqlite3.connect(self.desk.file)) as db, db:
            db.execute("PRAGMA foreign_keys=OFF")
            for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('changes', 'kept', 'ways_back')").fetchall():
                for column in [c[1] for c in db.execute(f"PRAGMA table_info({table})").fetchall() if c[2] == "TEXT"]:
                    held = [v for v, in db.execute(f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL") if v]
                    if held and all(fixed.fullmatch(v) for v in held):
                        continue  # A day, a time, a state or numbers: nobody can write a name there.
                    with suppress(sqlite3.IntegrityError):  # The database itself takes no name there.
                        if db.execute(f"UPDATE {table} SET {column}=? WHERE rowid=(SELECT max(rowid) FROM {table})", (f"Made for {name}",)).rowcount:
                            tried.append(f"{table}.{column}")
        for one in ("orders.reference", "products.name", "receipts.batch", "machines.kind", "company.name"):
            self.assertIn(one, tried)
        for operation, held in business.OPERATIONS.items():
            if not held[1] and not held[5]:
                with self.subTest(operation), suppress(business.Refused):  # Some want to know more first.
                    self.assertNotIn(name, json.dumps(business.run_veiled(self.desk.file, operation, {}), ensure_ascii=False))
        with closing(sqlite3.connect(self.desk.file)) as db, db:
            db.execute("UPDATE materials SET name='Made for ' || ? || ' ' || id WHERE id<3", (name,))
        for run, hidden in ((business.run, False), (business.run_veiled, True)):  # Nor in the reason why something can't be answered.
            with self.assertRaises(business.Refused) as said:
                run(self.desk.file, "trace_delivery", {"material": "Made for", "batch": "any"})
            self.assertEqual(name not in str(said.exception), hidden)
        self.assertIn(name, json.dumps(business.run(self.desk.file, "products", {}), ensure_ascii=False))

    def test_every_window_with_records_is_closed_to_the_assistant_when_some_stay(self):
        # A new window lands in this list or in RECORDS, so somebody has to decide.
        self.assertEqual(desk.OPEN - desk.RECORDS, {"compute", "tools", "connections", "permissions", "proof", "accounts"})

    def test_it_holds_before_there_is_any_customer(self):
        with closing(sqlite3.connect(self.desk.file)) as db, db:
            db.execute("INSERT INTO kept VALUES('supplier', 0)")
        with closing(business.connect(self.desk.file)) as db:
            count = db.execute("SELECT count(*) FROM suppliers").fetchone()[0]
        self.assertEqual(len(business.kept(self.desk.file)["supplier"]), count)
        with patch.object(business, "kept", return_value={"customer": [], "supplier": []}):
            self.assertTrue(self.desk.veiled(True))

    # The log

    def test_every_changed_rule_is_in_the_log(self):
        self.assertEqual(self.log(), [])
        allowed = sorted(self.desk.allowed())
        self.post("allow", {"tools": [*allowed, "add_customer"]})
        self.post("allow", {"tools": [*allowed, "add_customer"]})  # Nothing new, so nothing is written.
        self.post("bounds", {"sealed": True})
        self.post("bounds", {"model": "claude", "on": False})
        self.post("halt", {"on": True})
        self.post("halt", {"on": False})
        self.post("allow", {"tools": allowed[1:]})
        self.post("bounds", {"sealed": False})
        self.post("spend", {"limit": 20})
        label = lambda name: business.OPERATIONS[name][2]
        self.assertEqual(self.said(), [f"AI may do this without asking: {label('add_customer')}.", "AI sends nothing out of this computer.", "claude may not work here.", "All AI is stopped.", "AI may work again.",
                                       f"AI asks before this again: {label('add_customer')}.", f"AI may not do this: {label(allowed[0])}.", "AI may send something out of this computer again, once a person agrees to it.",
                                       "All AI together may cost at most $20.00 a month."])
        self.assertEqual({(e["by"], e["account"]) for _, e in self.log()}, {("person", getpass.getuser())})
        self.assertEqual([r["result"] for r in self.desk.rulings()], self.said()[::-1])
        store.verify(self.desk.file)

    def test_a_rule_that_was_changed_by_hand_shows(self):
        self.post("bounds", {"sealed": True})
        # While Rattle OS is closed, someone opens what a person had shut.
        self.desk.bounds.file.unlink()
        with patch("getpass.getuser", return_value="someone"):
            self.desk = self.open()
        self.assertEqual(self.said()[1:], ["Changed outside Mello: AI may send something out of this computer again, once a person agrees to it."])
        # And while it is open, right before a person does something else.
        held = json.loads((self.desk.profile / "routes.json").read_text()) if (self.desk.profile / "routes.json").is_file() else None
        self.desk.write_routes(self.desk.profile / "routes.json", [{"name": n, "arguments": "*"} for n in sorted(self.desk.allowed() | {"set_stock"})])
        self.post("bounds", {"model": "small", "on": False})
        outside, person = self.log()[-2:]
        self.assertEqual((outside[1]["by"], outside[0].split(":")[0], person[1]["by"], person[0]), ("outside", "Changed outside Mello", "person", "small may not work here."), held)
        self.assertEqual([r["by"] for r in self.desk.rulings()[:2]], ["person", "outside"])

    def test_rules_from_before_the_log_are_told_as_such(self):
        self.desk.bounds.change({"sealed": True}, [])
        self.desk = self.open()
        self.assertEqual([(line, e["by"]) for line, e in self.log()], [("Already so when this log began: AI sends nothing out of this computer.", "before")])
        self.desk = self.open()
        self.assertEqual(len(self.log()), 1)

    def test_a_decoy_that_stops_everything_is_logged_as_the_guards_own_work(self):
        self.desk.halt({"on": True}, "a decoy was used", "rattleos")
        self.assertEqual([(line, e["by"]) for line, e in self.log()], [("All AI is stopped.", "rattleos")])

    def test_a_rule_holds_even_if_the_log_cannot_take_it(self):
        with patch.object(business, "ruled", side_effect=sqlite3.OperationalError("disk is full")):
            said = self.post("bounds", {"sealed": True})
        self.assertTrue(said["sealed"] and self.desk.bounds.sealed())
        self.assertIn("couldn't take the last change to these rules. disk is full", self.desk.limits()["trouble"])
        self.desk.rulings()
        self.assertIsNone(self.desk.limits()["trouble"])

    def test_every_kind_of_rule_has_its_words(self):
        """What is written for connections, documents and skills, without any key or whole address."""
        with patch.dict(os.environ, {"RATTLEOS_TEST_KEY": KEY}):
            held = {"connections": [{"id": "parts", "kind": "remote", "name": "Parts", "target": f"https://parts.example.com/mcp/{KEY}", "apps": ["stock", "orders"], "secrets": {"RATTLEOS_KEY": "env:RATTLEOS_TEST_KEY"}, "state": "ready", "said": "",
                                     "tools": {f"t{n:02}": {"mode": "allow" if n < 15 else "ask", "pin": "x", "reads": True, "about": ""} for n in range(20)}},
                                    {"id": "own", "kind": "program", "name": "Own", "target": f"/opt/tools/erp --token {KEY}", "apps": [], "tools": {}, "state": "new", "said": ""}],
                    "apps": {"stock": {"private": True}, "orders": {"place": "mix", "model": "small", "fallback": "claude", "consent": True}},
                    "servers": [{"id": "gpu", "name": "GPU box", "url": f"https://gpu.example.com/{KEY}", "models": ["m"]}], "removed": []}
            connections.replace(self.desk.links.file, held)
            self.desk.home.joinpath("skills.json").write_text(json.dumps({"files": ["ab" * 32], "texts": []}))
            now = bounds.decided(self.desk)
        self.assertNotIn(KEY, json.dumps(now))
        first = now["link/parts"]
        self.assertTrue(first.startswith("Parts is connected (parts.example.com). Stock and Orders may use it. These work without asking: t00, t01,"), first)
        self.assertRegex(first, r"t11, and 3 more \([0-9a-f]{8}\)\.$")
        self.assertEqual(now["link/own"], "Own is connected (erp). No app may use it. It asks before everything.")
        self.assertEqual(now["private/stock"], "The data of Stock stays on this computer.")
        self.assertEqual(now["uses/orders"], "Orders uses small or claude.")
        self.assertEqual(now["agreed/orders"], "Orders may send its data to a model elsewhere without asking each time.")
        self.assertEqual(now["server/gpu"], "Models on GPU box (gpu.example.com) can be used.")
        self.assertIn("its fingerprint begins with abababababab", now[f"skill/{'ab' * 32}"])
        # Another tool in place of one that isn't named changes the sentence too.
        held["connections"][0]["tools"]["t14"]["mode"], held["connections"][0]["tools"]["t15"]["mode"] = "ask", "allow"
        connections.replace(self.desk.links.file, held)
        self.assertNotEqual(bounds.decided(self.desk)["link/parts"], first)

    def test_a_shared_document_is_a_decision(self):
        with closing(self.desk.documents.open()) as db:
            for n, (apps, stays) in enumerate(((["assistant"], 1), (["agents", "assistant"], 0), ([], 1)), 1):
                db.execute("INSERT INTO documents(name,kind,sha,added,bytes,scanned,stays,apps) VALUES(?,?,?,?,?,?,?,?)", (f"{n}.txt", ".txt", str(n), 0, 1, 0, stays, json.dumps(apps)))
        now = bounds.decided(self.desk)
        self.assertEqual({k: v for k, v in now.items() if k.startswith("document")}, {"document/2": "“2.txt” may be read by Agents and Assistant, also with a model elsewhere.", "document/3": "“3.txt” may be read by no AI."})


@unittest.skipUnless(HOST.is_file() and gateway.available(), "needs the policy host and the checker")
class ThroughTheGate(Company):
    """The same switches, against a real connection behind its real gate."""

    def setUp(self):
        super().setUp()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Tools)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url, self.links = f"http://127.0.0.1:{server.server_port}/mcp", self.desk.links

    def add(self, **more):
        ident = self.links.save({"kind": "remote", "name": "Parts", "target": self.url, **more})["id"]
        for _ in range(400):
            if not self.links.checking:
                return ident
            time.sleep(.05)
        self.fail("The check didn't end")

    def call(self, ident):
        with self.links.lock:
            held = self.links.load()
            connections.replace(self.links.routes, {ident: self.links.route(self.links.one(held, ident), held)})
        with connections.Session(self.links.gate(self.links.routes, ident, connections.APPS["stock"]), 60) as session:
            session.tools()
            return session.ask("tools/call", {"name": "part", "arguments": {}}, raw=True)

    def test_a_connection_elsewhere_is_refused_by_the_kernel(self):
        ident = self.add()
        self.post("use", {"id": ident, "app": "stock", "on": True, "consent": True, "tools": {"part": "allow"}})
        self.assertIn("result", self.call(ident))
        self.assertIn(ident, self.links.config("stock"))
        self.post("bounds", {"sealed": True})
        self.assertNotIn(ident, self.links.config("stock"))
        self.assertEqual({c["says"]["stock"] for c in self.links.view()["connections"]}, {"private"})
        if sys.platform == "darwin":
            self.assertIn("error", self.call(ident))  # Even with a route of its own, the gate asks the kernel, which refuses.
        else:  # On Linux such a cell has no network at all, so the server isn't even reached.
            with self.assertRaisesRegex(RuntimeError, "didn't answer"):
                self.call(ident)
        for work in (lambda: self.links.check({"id": ident}), lambda: self.links.save({"kind": "remote", "name": "More", "target": self.url}), lambda: self.links.allow({"id": ident, "app": "orders", "on": True, "consent": True})):
            with self.assertRaisesRegex(ValueError, "sends nothing out of this computer, and"):
                work()
        # One that a person says stays here goes on, but its cell now ends at this computer.
        own = self.add(name="Own", kind="program", target="/usr/bin/true", local=True, checked=True)
        held = self.links.load()
        self.assertEqual([self.links.cell(self.links.one(held, own))["net"], self.links.cell(self.links.one(held, ident))["net"]], ["here", "here"])
        self.post("bounds", {"sealed": False})
        self.assertIs(self.links.cell(self.links.one(held, own))["net"], True)
        self.assertIn("result", self.call(ident))

    def test_what_a_connection_may_do_is_logged_once(self):
        ident = self.add()
        self.post("use", {"id": ident, "app": "stock", "on": True, "consent": True, "tools": {"part": "allow"}})
        self.post("disconnect", {"id": ident})
        lines, at = self.log(), "Parts is connected (127.0.0.1)."
        self.assertEqual([line for line, _ in lines], [f"{at} No app may use it. It asks before everything.", f"{at} Stock may use it. These work without asking: part.", f"No longer so: {at} Stock may use it. These work without asking: part."])
        self.assertEqual({e["by"] for _, e in lines}, {"person"})


if __name__ == "__main__":
    unittest.main()
