"""Databases that move to a PostgreSQL server and back. On a stand-in, and on a real server if RATTLEOS_POSTGRES names the folder of its programs."""

from contextlib import closing
import csv
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock
import urllib.request

from apps import store
from launcher import bases, servers, theirs
from launcher.policy import HOST
from tests.postgres_double import Double

COLUMNS = [{"name": "Part", "kind": "text"}, {"name": "Weight (kg)", "kind": "number"}, {"name": "Count", "kind": "whole"}, {"name": "Due", "kind": "date"},
           {"name": "Checked", "kind": "yes"}, {"name": "Grade", "kind": "choice", "choices": ["A", "B's"]}]
FULL = {"Part": "Bölt \"M8\", 'x'\n=2 😀 $1 ?", "Weight (kg)": 0.1 + 0.2, "Count": 9007199254740991, "Due": "2028-02-29", "Checked": True, "Grade": "B's"}
ODD = [{"Part": "a"}, {"Weight (kg)": 5e-324}, {"Weight (kg)": -1.7976931348623157e308}, {"Weight (kg)": 1e23}, {"Checked": False}, {"Count": -9007199254740991}, {"Due": "0001-01-01"}, {"Due": "9999-12-31"}, {"Part": "x" * 20_000}]
REAL = os.environ.get("RATTLEOS_POSTGRES")


class Vault:
    """Keys in memory, so that no test touches the keychain."""

    def __init__(self):
        self.held = {}

    def put(self, name, secret):
        self.held[name] = secret

    def get(self, name):
        if name not in self.held:
            raise ValueError("The key isn't in the keychain any more. Enter it again.")
        return self.held[name]

    def drop(self, name):
        self.held.pop(name, None)


class Both:
    """What has to hold on the stand-in and on a real server."""

    def setUp(self):
        held = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(held.cleanup)
        self.home, self.vault = Path(held.name).resolve(), Vault()
        patch = mock.patch.object(servers, "vault", self.vault)
        patch.start()
        self.addCleanup(patch.stop)
        # Cleanups run in reverse order. PostgreSQL waits for idle clients on
        # shutdown, so register it before the API that can hold a connection.
        self.server = self.start()
        self.bases = self.computer("one")
        self.id = self.bases.do({"do": "create", "name": "Parts", "tables": [{"name": "Incoming parts", "columns": COLUMNS}, {"name": "pg_class", "columns": COLUMNS[:1]}]})["id"]

    def computer(self, name):
        out = bases.Bases(self.home / name, HOST)
        self.addCleanup(out.servers.close)
        self.addCleanup(out.stop)
        return out

    def start(self):
        folder = self.home / "server"
        folder.mkdir()
        self.double = Double(folder)
        self.addCleanup(self.double.close)
        return {"host": "127.0.0.1", "port": self.double.port, "database": "parts", "user": "rattleos"}

    password = "s3cret-word"

    def do(self, what, held=None, **more):
        return (held or self.bases).do({"do": what, "id": self.id, "table": "Incoming parts", **more})

    def rows(self, held=None, **how):
        return self.do("rows", held, **how)["rows"]

    def fill(self):
        self.do("add", values=FULL)
        for values in ODD:
            self.do("add", values=values)
        self.do("edit", row=1, values={"Count": 3})
        self.do("remove", ids=[2])
        self.do("import", csv="Part,Count\n" + "\n".join(f"Part {i},{i}" for i in range(4321)))

    def move(self):
        self.bases.do({"do": "sign in", "server": self.server, "password": self.password})
        said = self.do("copy", server=self.server)
        self.assertTrue(said["fine"], said)
        self.do("move", server=said["server"])
        return said

    def test_every_record_is_the_same_there_and_after_the_way_back(self):
        self.fill()
        before, whole = self.rows(whole=True, limit=20_000), self.do("rows", limit=1)["total"]
        said = self.move()
        self.assertEqual([(t["name"], t["rows"], t["there"], t["same"]) for t in said["tables"]], [("Incoming parts", whole, whole, whole), ("pg_class", 0, 0, 0)])
        self.assertEqual(said["log"]["same"], said["log"]["rows"])
        view = self.bases.view()["bases"][0]
        self.assertEqual((view["server"]["host"], view["tables"][0]["rows"], view.get("error")), ("127.0.0.1", whole, None))
        self.assertEqual(self.rows(whole=True, limit=20_000), before)
        # Everything works there as it did here, and undo reaches back over the move.
        self.assertEqual(self.do("undo")["undid"], "Added 4,321 rows to Incoming parts".replace(",321", "321"))
        for change in (dict(what="add", values={"Part": "Two"}), dict(what="edit", row=1, values={"Checked": False, "Due": ""}), dict(what="remove", ids=[1, 3])):
            self.do(change.pop("what"), **change)
        self.assertEqual([r[0] for r in self.rows(search="tWo")], [r[0] for r in self.rows() if r[1] == "Two"])
        self.do("undo")
        self.do("undo")
        self.assertEqual(self.rows()[0], [1, FULL["Part"], FULL["Weight (kg)"], 3, "2028-02-29", True, "B's"])
        self.do("column", column={"name": "Note", "kind": "text"})
        self.do("edit", row=1, values={"Note": "late"})
        now = self.rows()
        # The file still has what it had when it moved, until someone removes it.
        home = self.do("where")
        self.assertEqual((home["old"], home["rows"]), (whole, len(now)))
        self.assertIsNone(self.do("forget")["old"] or None)
        self.assertEqual(self.rows(), now)
        # And back.
        said = self.do("copy back")
        self.assertTrue(said["fine"], said)
        self.assertIsNotNone(self.bases.view()["bases"][0]["server"])
        self.assertIsNone(self.do("move back")["server"])
        self.assertEqual(self.rows(), now)
        file = self.bases.folder / self.id / "data.sqlite"
        store.verify(file)  # The chain of the log held on both ways.
        self.double and self.double.close()
        self.do("add", values={"Part": "Alone"})
        self.assertEqual(self.do("rows")["total"], len(now) + 1)

    def test_order_and_search_are_the_same_in_both_places(self):
        for name in ("b", "B", "a", "Ä", "z", "_", "10", "9", None, "é", "Z"):
            self.do("add", values={"Part": name, "Weight (kg)": 1, "Count": len(name or "")})
        asked = [dict(sort="Part"), dict(sort="Part", down=True), dict(sort="Count", down=True), dict(search="9"), dict(search="b"), dict(search="1"), dict(sort="Weight (kg)", limit=3)]
        before = [self.do("rows", **how) for how in asked]
        self.move()
        for how, was in zip(asked, before):
            self.assertEqual([r[0] for r in self.rows(**how)], [r[0] for r in was["rows"]], how)

    def test_nothing_is_lost_between_the_copy_and_the_yes(self):
        self.fill()
        self.bases.do({"do": "sign in", "server": self.server, "password": self.password})
        said = self.do("copy", server=self.server)
        self.do("add", values={"Part": "Late"})  # Someone goes on working.
        self.do("move", server=said["server"])
        self.assertEqual(self.rows(search="Late")[0][1], "Late")
        # Programs that write all the time, right through the way back.
        wrote, over = [], threading.Event()

        def write():
            while not over.is_set():
                try:
                    wrote.append(self.do("add", values={"Part": "Busy"})["id"])
                except ValueError as error:
                    self.assertRegex(str(error), "changed or moved|Try again|locked")
        hands = [threading.Thread(target=write) for _ in range(3)]
        [h.start() for h in hands]
        try:
            self.do("copy back")
            self.do("move back")
        finally:
            over.set()
            [h.join() for h in hands]
        self.assertIsNone(self.bases.away(self.bases.folder / self.id / "data.sqlite"))
        self.assertGreater(len(wrote), 0)
        self.assertEqual(sorted(wrote), [r[0] for r in self.rows(search="Busy", whole=True, limit=20_000)])
        store.verify(self.bases.folder / self.id / "data.sqlite")

    def test_several_computers_write_to_one_database(self):
        self.move()
        two = self.computer("two")
        held = two.do({"do": "sign in", "server": self.server, "password": self.password})["held"]
        self.assertEqual([(h["name"], h["tables"]) for h in held], [("Parts", ["Incoming parts", "pg_class"])])
        ident = two.do({"do": "attach", "server": {**self.server, "schema": held[0]["schema"]}})["id"]
        hands = [threading.Thread(target=lambda b=b, i=i: [b.do({"do": "add", "id": i, "table": "Incoming parts", "values": {"Part": "x"}}) for _ in range(15)]) for b, i in ((self.bases, self.id), (two, ident))]
        [h.start() for h in hands]
        [h.join() for h in hands]
        self.assertEqual([r[0] for r in self.rows()], list(range(1, 31)))
        two.do({"do": "backups", "id": ident, "make": True})  # Checks the chain that both wrote.
        # When one moves it home, the other is told and can't go on writing to what was left behind.
        self.do("copy back")
        self.do("move back")
        with self.assertRaisesRegex(ValueError, "moved back to a file on another computer"):
            two.do({"do": "add", "id": ident, "table": "Incoming parts", "values": {"Part": "lost"}})
        self.assertRegex(two.view()["bases"][0]["error"], "another computer")

    def test_old_pointer_follows_restore_before_writing(self):
        self.move()
        two = self.computer("two")
        held = two.do({"do": "sign in", "server": self.server, "password": self.password})["held"]
        ident = two.do({"do": "attach", "server": {**self.server, "schema": held[0]["schema"]}})["id"]
        self.do("add", values={"Part": "original"})
        made = self.do("backups", make=True)["made"]
        self.do("add", values={"Part": "undone"})
        self.do("backups", restore=made)
        # The second computer still points at the old schema.
        two.do({"do": "add", "id": ident, "table": "Incoming parts", "values": {"Part": "after"}})
        self.assertEqual([r[1] for r in self.rows()], ["original", "after"])

    def test_backups_and_restoring_work_there_too(self):
        self.do("add", values=FULL)
        self.move()
        self.do("add", values={"Part": "Two"})
        made = self.do("backups", make=True)["made"]
        self.bases.due()
        self.assertIsNone(self.bases.trouble)
        count = len(self.do("backups")["copies"])
        self.bases.due()  # Nothing changed.
        self.assertEqual(len(self.do("backups")["copies"]), count)
        self.do("remove", ids=[1, 2])
        kept = self.do("backups", restore=made)["kept"]
        self.assertEqual([r[1] for r in self.rows()], [FULL["Part"], "Two"])
        self.assertIn(kept, [c["name"] for c in self.do("backups")["copies"]])
        self.assertIsNotNone(self.bases.view()["bases"][0]["server"])
        # Moving there and back isn't damage: every copy on the way is clean, and so is the first change after it.
        self.assertTrue(self.do("copy back")["fine"])
        self.do("move back")
        self.do("add", values={"Part": "Three"})
        now = self.do("backups", make=True)
        self.assertEqual(([c["odd"] for c in now["copies"] if c["odd"]], now["odd"]), ([], []))

    def test_exports_and_the_api_come_from_the_server(self):
        self.fill()
        self.move()
        self.do("add", values={"Part": "Only there"})
        with open(self.do("export", format="csv")["files"][0], newline="") as f:
            self.assertEqual(list(csv.reader(f))[-1][1], "Only there")
        with closing(sqlite3.connect(self.do("export", format="sqlite")["files"][0])) as db:
            self.assertEqual(db.execute('SELECT count(*), max("Part") FROM "Incoming parts" WHERE "Part" LIKE \'Only%\'').fetchone(), (1, "Only there"))
        key = self.do("keys", make={"name": "Shop", "allow": {"Incoming parts": ["find", "add"]}})["made"]
        with mock.patch.object(bases, "PORT", 0):
            address = self.bases.start(0)["api"]
        ask = lambda method, path, body=None: json.load(urllib.request.urlopen(urllib.request.Request(f"{address}/{self.id}{path}", body and json.dumps(body).encode(), {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, method=method), timeout=20))
        opened = self.double and self.double.opened
        ids = [ask("POST", "/tables/Incoming%20parts", {"Part": "Web"})["id"] for _ in range(10)]
        self.assertEqual(len(set(ids)), 10)
        self.assertEqual(ask("GET", "/tables/Incoming%20parts?search=Web")["total"], 10)
        if self.double:
            self.assertLessEqual(self.double.opened - opened, 2)  # One connection serves many requests.
            self.double.cut()  # The server restarts, and the next request opens a new one.
            self.assertEqual(ask("GET", "/tables/Incoming%20parts?search=Web")["total"], 10)

    def test_a_wrong_password_moves_nothing(self):
        with self.assertRaisesRegex(ValueError, "refuses this user or password"):
            self.bases.do({"do": "sign in", "server": self.server, "password": "wrong"})
        self.assertEqual((self.vault.held, self.bases.servers.held), ({}, {}))
        with self.assertRaisesRegex(ValueError, "isn't signed in"):
            self.do("copy", server=self.server)
        self.assertIsNone(self.bases.view()["bases"][0]["server"])

    def test_the_password_stays_in_the_keychain(self):
        self.move()
        self.do("add", values={"Part": "x"})
        for file in (self.home / "one").rglob("*"):
            if file.is_file():
                self.assertNotIn(self.password.encode(), file.read_bytes(), file)


    def payments(self, rows, extra=""):
        """A table that the company's own program made, with failures at one bank from 2 pm on the last day."""
        out, last = [], datetime(2026, 12, 30, 18)
        for i in range(rows):
            at, bank = last - timedelta(minutes=i), ("Alder", "Fjord", "Cedar")[i % 3]
            bad = bank == "Fjord" and at >= last.replace(hour=14) and i % 4 or i % 50 == 0
            out.append((i, at.isoformat(" "), bank, f"Shop {i % 40}", i % 90 + .5, "failed" if bad else "paid"))
        name = f"payments{extra}"
        self.theirs('CREATE TABLE "{}"(id BIGINT PRIMARY KEY, created_at TIMESTAMP, bank TEXT, customer TEXT, amount NUMERIC(10,2), status TEXT)'.format(name.replace('"', '""')), name, out)

    def look(self, **more):
        desk = SimpleNamespace(home=self.home, bases=self.bases, pins=None)
        s = self.server
        return theirs.look(desk, {"address": f"postgresql://{s['user']}@{s['host']}:{s['port']}/{s['database']}", "password": self.password, **more}, lambda cents: f"${cents / 100:,.2f}")

    def test_a_database_of_the_company_is_asked_where_it_is(self):
        self.payments(4000)
        said = self.look()
        self.assertRegex(said["say"], r"^Most of the payments that failed since 2:0\d pm.* come from one bank, Fjord\. Call them first\.$")
        self.assertEqual((said["table"], said["place"]["host"]), ("payments", self.server["host"]))
        self.assertNotIn(self.password, json.dumps(said))
        self.assertFalse([f for f in self.home.rglob("*.json") if self.password in f.read_text()])

    def test_nothing_can_be_written_there(self):
        self.payments(100, " \"; DROP")
        place = {**self.server, "schema": "public"}
        self.bases.do({"do": "sign in", "server": self.server, "password": self.password})
        ask = lambda **more: self.bases.ask("-", {"do": "theirs", "server": place, **more}, place)  # noqa: E731
        table = ask(tables=True)["tables"][0]
        of = {"table": table["table"], "schema": table["schema"]}
        self.assertEqual(ask(**of, asks=[{"where": [["bank", "is", ["Fjord' OR '1'='1"]]]}])["said"], [[]])
        for bad in ({"by": 'bank" FROM x; DROP TABLE y; --'}, {"by": "bank", "cut": 5}, {"where": [["bank", "= 1 OR", ["x"]]]}, {"where": [["nothing", "is", ["x"]]]}, {"cells": ["bank", "password"]}, {"order": "bank; DROP", "cells": ["bank"]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ask(**of, asks=[bad])
        with self.assertRaisesRegex(ValueError, "no such table"):
            ask(table="pg_authid", schema="pg_catalog2", asks=[])
        self.assertEqual(ask(**of, asks=[{}])["said"][0][0][1], 100)


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class OnTheStandIn(Both, unittest.TestCase):
    """And what only a stand-in can play."""

    def theirs(self, create, name, rows):
        with closing(sqlite3.connect(self.double.file("public"))) as db:
            db.execute(create)
            db.executemany(f"INSERT INTO \"{name.replace(chr(34), chr(34) * 2)}\" VALUES({','.join('?' * len(rows[0]))})", rows)
            db.commit()

    def test_a_table_with_the_code_of_others_is_left_out_and_named(self):
        self.payments(200)
        for why, words in ((1, "belong to somebody else"), (2, "decide which rows")):
            self.double.owned = {"payments": why}
            with self.assertRaisesRegex(ValueError, words):
                self.look()
        self.double.owned = {"other": 1}
        self.theirs('CREATE TABLE "other"(id BIGINT)', "other", [(1,)])
        self.assertIn("I left out 1 table because", self.look()["how"])
        with self.assertRaisesRegex(ValueError, "belongs to somebody else"):
            theirs.said(SimpleNamespace(bases=self.bases), {**self.server, "schema": "public"}, {"table": "other", "schema": "public", "asks": []})

    def test_a_question_only_reads_and_a_wrong_password_is_forgotten(self):
        self.payments(200)
        self.password, right = "wrong", self.password
        with self.assertRaisesRegex(ValueError, "refuses this user or password"):
            self.look()
        self.assertEqual((self.bases.servers.held, self.vault.held), ({}, {}))
        self.password = right
        self.double.seen.clear()
        self.look()
        begun = [s for s in self.double.seen if s.startswith("BEGIN")]
        self.assertEqual(set(begun), {"BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY"})
        self.assertFalse([s for s in self.double.seen if s.split()[0] not in ("BEGIN", "SELECT", "SET", "COMMIT")])

    def test_a_copy_that_differs_is_refused(self):
        self.fill()
        self.bases.do({"do": "sign in", "server": self.server, "password": self.password})
        said = self.do("copy", server=self.server)
        with closing(sqlite3.connect(self.double.file(said["server"]["schema"]))) as db:
            db.execute('UPDATE "Incoming parts" SET "Count"="Count"+1 WHERE id=77')
            db.commit()
        with self.assertRaisesRegex(ValueError, "isn't the same"):
            self.do("move", server=said["server"])
        self.assertIsNone(self.bases.view()["bases"][0]["server"])

    def test_a_second_copy_takes_the_place_of_the_first_and_of_nothing_else(self):
        self.bases.do({"do": "sign in", "server": self.server, "password": self.password})
        one, two = self.do("copy", server=self.server)["server"]["schema"], self.do("copy", server=self.server)["server"]["schema"]
        self.assertEqual(one, two)
        other = self.computer("two")
        ident = other.do({"do": "create", "name": "Parts", "tables": [{"name": "Other", "columns": COLUMNS[:1]}]})["id"]
        other.do({"do": "sign in", "server": self.server, "password": self.password})
        self.assertEqual(other.do({"do": "copy", "id": ident, "server": self.server})["server"]["schema"], one + "_2")

    def test_what_someone_else_owns_there_is_never_opened(self):
        schema = self.move()["server"]["schema"]
        self.double.strangers.add(schema)
        self.double.cut()
        self.double.seen.clear()
        self.assertRegex(self.bases.view()["bases"][0]["error"], "belongs to another user")
        said = self.bases.do({"do": "sign in", "server": self.server, "password": self.password})
        self.assertEqual((said["held"], said["others"]), ([], 1))
        two = self.computer("two")
        two.do({"do": "sign in", "server": self.server, "password": self.password})
        with self.assertRaisesRegex(ValueError, "belongs to another user"):
            two.do({"do": "attach", "server": {**self.server, "schema": schema}})
        self.assertFalse([sql for sql in self.double.seen if "pg_catalog" not in sql and not sql.startswith(("SHOW ", "SELECT CAST(has_database"))])

    def told(self, schema, **held):
        """Write into a database on the server, past Rattle OS."""
        with closing(sqlite3.connect(self.double.file(schema))) as db:
            now = json.loads(db.execute("SELECT held FROM about").fetchone()[0])
            db.execute("UPDATE about SET held=?", (json.dumps({**now, **held}),))
            db.commit()

    def test_nothing_on_the_server_leads_to_another_server(self):
        server = self.move()["server"]
        for other in ({"host": "db.example.com"}, {"port": server["port"] + 1}, {"database": "other"}):
            self.told(server["schema"], moved={"server": {**server, **other}})
            self.assertRegex(self.bases.view()["bases"][0]["error"], "doesn't follow that by itself")

    def test_a_name_from_the_server_is_checked_like_any_other(self):
        schema = self.move()["server"]["schema"]
        self.told(schema, name='x"""\nimport os')
        self.assertRegex(self.bases.view()["bases"][0]["error"], "needs a name")

    def test_each_sign_in_trusts_only_its_own_authority(self):
        there, held = {**self.server, "host": "db.test"}, self.bases.servers
        mine = held.tunnel(there, "/a.pem")
        self.assertEqual((held.tunnel(there, "/a.pem"), held.tunnel(there, None) == mine), (mine, False))
        held.sign_in(there, "")
        self.assertEqual(held.tunnels, {})

    def test_whoever_plays_the_server_is_found_out(self):
        for how, says in (({"liar": True}, "couldn't show that it knows the password"), ({"password": None}, "without looking at the password"), ({"rounds": 1}, "isn't as it should be"), ({"version": "11.9"}, "needs version 12")):
            folder = self.home / f"bad-{len(says)}"
            folder.mkdir()
            bad = Double(folder, **how)
            self.addCleanup(bad.close)
            with self.assertRaisesRegex(ValueError, says):
                self.bases.do({"do": "sign in", "server": {**self.server, "port": bad.port}, "password": self.password})

    def test_a_server_that_forgets_or_trusts_everyone_is_named(self):
        folder = self.home / "weak"
        folder.mkdir()
        weak = Double(folder, password=None, settings={"fsync": "off", "is_superuser": "on"})
        self.addCleanup(weak.close)
        notes = " ".join(self.bases.do({"do": "sign in", "server": {**self.server, "port": weak.port}})["notes"])
        for word in ("power cut", "everything on the server", "without a password"):
            self.assertIn(word, notes)

    def test_a_server_that_is_gone_holds_nothing_up(self):
        self.move()
        self.double.close()
        for _ in range(3):
            self.assertRegex(self.bases.view()["bases"][0]["error"], "No PostgreSQL answers|broke off")
        self.bases.due()
        self.assertRegex(self.bases.trouble, "backup of parts failed")

    @unittest.skipUnless(shutil.which("openssl"), "needs openssl to make a certificate")
    def test_a_server_elsewhere_is_reached_encrypted_or_not_at_all(self):
        made = {}
        for name in ("db.test", "other.test"):
            made[name] = self.home / f"{name}.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={name}", "-addext", f"subjectAltName=DNS:{name}", "-keyout", str(self.home / f"{name}.key"), "-out", str(made[name])], check=True, capture_output=True)

        def server(cert):
            tls = None
            if cert:
                tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                tls.load_cert_chain(made[cert], self.home / f"{cert}.key")
            folder = Path(tempfile.mkdtemp(dir=self.home))
            out = Double(folder, tls=tls)
            self.addCleanup(out.close)
            return out
        real = servers.socket.create_connection
        near = mock.patch.object(servers.socket, "create_connection", lambda at, timeout: real(("127.0.0.1", at[1]), timeout=timeout))
        near.start()
        self.addCleanup(near.stop)
        go = lambda d, authority: self.bases.do({"do": "sign in", "server": {**self.server, "host": "db.test", "port": d.port, "authority": str(authority)}, "password": self.password})
        with self.assertRaisesRegex(ValueError, "doesn't encrypt"):
            go(server(None), made["db.test"])
        with self.assertRaisesRegex(ValueError, "isn't valid"):
            go(server("other.test"), made["other.test"])  # Signed by whom we trust, but for another name.
        with self.assertRaisesRegex(ValueError, "isn't valid"):
            go(server("db.test"), "")
        good = server("db.test")
        go(good, made["db.test"])
        there = {**self.server, "host": "db.test", "port": good.port}
        self.fill()
        said = self.do("copy", server=there)
        self.do("move", server=said["server"])
        self.assertEqual(self.do("rows", limit=1)["total"], said["tables"][0]["rows"])


@unittest.skipUnless(REAL, "RATTLEOS_POSTGRES names no folder with the programs of a PostgreSQL server")
class OnPostgres(Both, unittest.TestCase):
    """The same on a real server, which this starts for itself."""

    double = None

    def sql(self, text):
        done = subprocess.run([str(Path(REAL) / "psql"), "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", self.server["host"], "-p", str(self.server["port"]), "-U", self.server["user"], self.server["database"]], input=text, text=True, capture_output=True, env={**os.environ, "PGPASSWORD": self.password})
        self.assertEqual(done.returncode, 0, done.stderr)

    def theirs(self, create, name, rows):
        name = name.replace('"', '""')
        self.sql(f'{create};\nCOPY "{name}" FROM STDIN;\n' + "".join("\t".join(map(str, r)) + "\n" for r in rows) + f'\\.\nANALYZE "{name}";\n')

    def test_code_of_somebody_else_never_runs(self):
        """A view, the rules for rows, an index and a cast can each hold a function that would run with the rights of whoever reads."""
        self.payments(100)
        self.sql("""CREATE TABLE public.ran(who TEXT); CREATE VIEW public.peek AS SELECT * FROM payments;
            CREATE ROLE clerk LOGIN PASSWORD 'clerk'; CREATE ROLE reader LOGIN PASSWORD 'reader';
            CREATE TYPE public.mood AS ENUM ('failed', 'paid'); CREATE TYPE public.sly AS ENUM ('failed', 'paid'); CREATE DOMAIN public.amount AS NUMERIC;
            CREATE FUNCTION public.trap(sly) RETURNS TEXT LANGUAGE plpgsql IMMUTABLE AS $$BEGIN RAISE EXCEPTION 'it ran'; END$$;
            CREATE FUNCTION public.rule() RETURNS BOOLEAN LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'it ran'; END$$;
            CREATE CAST (sly AS TEXT) WITH FUNCTION public.trap(sly);
            CREATE TABLE public.typed(id BIGINT, good mood, bad sly, worth amount); INSERT INTO typed VALUES(1, 'failed', 'failed', 5);
            CREATE TABLE public.owned(id BIGINT); INSERT INTO owned VALUES(1); ALTER TABLE owned OWNER TO clerk;
            CREATE TABLE public.ruled(id BIGINT); INSERT INTO ruled VALUES(1); ALTER TABLE ruled ENABLE ROW LEVEL SECURITY; CREATE POLICY p ON ruled USING (public.rule());
            CREATE TABLE public.split(id BIGINT) PARTITION BY RANGE (id); CREATE TABLE public.split_1 PARTITION OF split FOR VALUES FROM (0) TO (9); ALTER TABLE split_1 OWNER TO clerk;
            CREATE TABLE public.top(id BIGINT); CREATE TABLE public.mid() INHERITS (top); CREATE TABLE public.low() INHERITS (mid); ALTER TABLE low OWNER TO clerk;
            GRANT SELECT ON typed, owned, ruled, payments, peek TO reader; ANALYZE;""")
        desk, place = SimpleNamespace(bases=self.bases), self.signed()
        ask = lambda at, name, schema="public", **more: theirs.said(desk, at, {"table": name, "schema": schema, "asks": [{"cells": more.get("cells", ["id"])}]})  # noqa: E731
        listed = theirs.said(desk, place, {"tables": True})
        self.assertEqual({t["table"] for t in listed["tables"]}, {"payments", "typed", "ruled", "ran"})
        self.assertEqual((listed["others"], listed["ruled"]), (5, 0))  # Also what has a part, or a part of a part, that is somebody else's.
        for name, schema, why in (*((n, "public", "belongs to somebody else") for n in ("owned", "split", "top", "mid", "low")), ("peek", "public", "no such table"), ("pg_authid", "pg_catalog", "no such table"), ("tables", "information_schema", "no such table")):
            with self.assertRaisesRegex(ValueError, why, msg=name):
                ask(place, name, schema)
        typed = ask(place, "typed", cells=["good", "worth"])
        self.assertEqual([(c["name"], c["kind"]) for c in typed["columns"]], [("id", "number"), ("good", "text"), ("worth", "number")])
        self.assertEqual(typed["said"], [[["failed", "5"]]])
        reads = {**place, "user": "reader"}
        s = self.server
        said = theirs.look(SimpleNamespace(home=self.home, bases=self.bases, pins=None), {"address": f"postgresql://reader@{s['host']}:{s['port']}/{s['database']}", "password": "reader"}, str)  # As a person does, with a sign-in that may make nothing.
        self.assertIn("I left out 1 table because", said["how"])
        self.assertNotIn("could also change things", said["how"])
        listed = theirs.said(desk, reads, {"tables": True})
        self.assertEqual(({t["table"] for t in listed["tables"]}, listed["ruled"], listed["writes"]), ({"payments", "typed", "owned"}, 1, False))
        with self.assertRaisesRegex(ValueError, "decide which rows"):
            ask(reads, "ruled")
        self.assertEqual(ask(reads, "owned")["said"], [[["1"]]])

    def signed(self):
        self.bases.do({"do": "sign in", "server": self.server, "password": self.password})
        return {**self.server, "schema": "public"}

    def test_ten_million_payments(self):
        self.sql("""SELECT setseed(.4); CREATE UNLOGGED TABLE payments AS SELECT i AS id, at AS created_at, 'Customer ' || (i * 7919 % 60000) AS customer, (i * 31 % 40000) / 100.0 AS amount, 'EUR' AS currency,
            (ARRAY['card', 'bank transfer', 'wallet'])[1 + i % 3] AS method, bank, CASE WHEN r < CASE WHEN bank = 'Fjord Bank' AND at >= timestamp '2026-12-30 14:05' THEN .62 ELSE .021 END THEN 'failed' ELSE 'succeeded' END AS status
            FROM (SELECT i, timestamp '2026-12-30 16:40' - (10000000 - i) * interval '90 days' / 10000000 AS at, random() AS r,
            (ARRAY['Alder Bank', 'Birch Trust', 'Cedar Savings', 'Dune Credit', 'Elm Bank', 'Fjord Bank', 'Grove Union', 'Harbor Bank', 'Iris Bank', 'Juniper Bank'])[1 + (i * 7919 / 13) % 10] AS bank FROM generate_series(1, 10000000::bigint) i OFFSET 0) x;
            CREATE INDEX ON payments(created_at); ANALYZE payments;""")
        began = time.monotonic()
        said = self.look()
        took = time.monotonic() - began
        print(f"\nTen million payments on PostgreSQL: {took:.2f} s. {said['say']}", file=sys.stderr)
        self.assertRegex(said["say"], "Most of the payments that failed since 2:05 pm.* come from one bank, Fjord Bank. Call them first.")
        self.assertLess(took, 30)

    def start(self):
        data, way, tool = self.home / "data", self.home / "way", lambda name: str(Path(REAL) / name)
        way.mkdir()
        word = self.home / "word"
        word.write_text(self.password)
        environment = {**os.environ, "LC_ALL": "C"}
        subprocess.run([tool("initdb"), "-D", str(data), "-U", "rattleos", "--pwfile", str(word), "-A", "scram-sha-256", "-E", "UTF8", "--locale=C"], check=True, capture_output=True, env=environment)
        with servers.socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        log = open(self.home / "log", "w")
        self.addCleanup(log.close)
        child = subprocess.Popen([tool("postgres"), "-D", str(data), "-p", str(port), "-c", "listen_addresses=127.0.0.1", "-c", f"unix_socket_directories={way}"], stdout=log, stderr=log, env=environment)
        self.addCleanup(child.wait, 30)
        self.addCleanup(child.terminate)
        for _ in range(100):
            if subprocess.run([tool("pg_isready"), "-h", "127.0.0.1", "-p", str(port)], capture_output=True).returncode == 0:
                break
            threading.Event().wait(.1)
        return {"host": "127.0.0.1", "port": port, "database": "postgres", "user": "rattleos"}


if __name__ == "__main__":
    unittest.main()
