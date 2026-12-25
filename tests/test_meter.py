"""The meter: every call to a model counted, each decided about by itself, and cut off when it isn't allowed any more. The real door and
kernel, a stand-in for the makers of models, no internet."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from apps import clean
from ci import meter as trial
from launcher import bases
from launcher.model_queue import models as line
from launcher.policy import HOST

SAID = "The Keller order is a secret"


@unittest.skipUnless(HOST.is_file() and bases.ENGINE.is_file(), "needs make host and make engine")
class MeterTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.maker = ThreadingHTTPServer(("127.0.0.1", 0), trial.Maker)
        self.maker.daemon_threads, self.maker.handle_error = True, lambda *_: None
        threading.Thread(target=self.maker.serve_forever, daemon=True).start()
        self.addCleanup(self.maker.server_close)
        self.addCleanup(self.maker.shutdown)
        trial.Maker.bill, trial.Maker.wants = [], {"short": {"words": "It is on its way"}, "long": {"words": "on and on " * 400, "pace": .01}}
        self.home = Path(folder.name).resolve()
        self.desk, self.key, models = trial.set_up(self.home, f"http://127.0.0.1:{self.maker.server_port}")
        self.addCleanup(self.desk.close)
        self.meter, self.server = self.desk.meter, models["server"]

    def ask(self, model="small", key=None, path="v1/chat/completions", want="short", **more):
        """What a program gets: the status, and the text or the reason."""
        asked = {"model": model, "messages": [{"role": "user", "content": SAID}], "user": want, "stream": want == "long", **more}
        try:
            with urlopen(Request(f"{self.meter.outer.address()}/{path}", json.dumps(asked).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {self.key if key is None else key}"}), timeout=30) as answer:
                return answer.status, answer.read().decode()
        except HTTPError as error:
            said = json.loads(error.read())["error"]
            return error.code, said if isinstance(said, str) else said["message"]

    def rows(self, many=1):
        """The list, once it has that many calls. A program has its answer a moment before the call is written down."""
        def held():
            self.meter.rows.join()
            with closing(sqlite3.connect(self.meter.place())) as db:
                db.row_factory = sqlite3.Row
                return [dict(r) for r in db.execute('SELECT * FROM "AI calls" ORDER BY id')]
        self.until(lambda: len(held()) >= many or self.assertIsNone(self.meter.trouble))
        return held()

    def running(self, *asked, **more):
        """A long answer that is being written while the test goes on. Returns what says how it ended."""
        out, many = [], len(trial.Maker.bill)

        def go():
            try:
                out.append(self.ask(*asked, want="long", **more))
            except Exception as error:  # A stream that is cut off ends without its last piece.
                out.append((200, type(error).__name__))
        thread = threading.Thread(target=go, daemon=True)
        thread.start()
        self.until(lambda: len(trial.Maker.bill) > many and trial.Maker.bill[-1]["wrote"] > 3)
        return lambda: (thread.join(5), out[0] if out else None)[1]

    def until(self, ready, seconds=20):
        end = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > end:
                self.fail("It took too long")
            time.sleep(.01)

    def test_it_agrees_with_the_makers_bill(self):
        said = trial.measure(3)
        self.assertEqual(said["kept"], said["calls"])
        self.assertGreaterEqual(said["exact"], said["billed"] - said["left"])  # Every call that came to its end, to the token.
        self.assertLess(abs(said["ours"] / said["bill"] - 1), .02)
        self.assertGreater(said["exact"], said["usual_exact"])
        self.assertEqual(said["keys"], {f"Bearer {trial.KEY}"})  # No key of a program ever reached a maker.

    def test_a_key_opens_only_what_a_person_gave_it(self):
        self.assertEqual([self.ask(key=k)[0] for k in ("", "rattleos-made-up", "another")], [401] * 3)
        self.assertEqual((self.ask()[0], self.ask("small:latest")[0], self.ask(self.server)[0]), (200, 404, 200))
        code, why = self.ask("gpt-9")
        self.assertEqual((code, "It may use: small, maker:large" in why), (404, True), why)
        self.assertEqual(self.ask(self.server, path="api/chat")[0], 400)  # That language is Ollama's own.
        for path, names in (("v1/models", lambda v: [m["id"] for m in v["data"]]), ("api/tags", lambda v: [m["name"] for m in v["models"]])):
            with urlopen(Request(f"{self.meter.outer.address()}/{path}", headers={"Authorization": f"Bearer {self.key}"})) as answer:
                self.assertEqual(names(json.load(answer)), ["small", self.server])
        held = (self.desk.home / "programs.json")
        self.assertNotIn(self.key, held.read_text())  # Only its fingerprint is kept.
        self.assertEqual(held.stat().st_mode & 0o77, 0)
        one = self.meter.view()["programs"][0]["id"]
        self.meter.do({"do": "models", "id": one, "models": ["small"]})
        self.assertEqual((self.ask(self.server)[0], self.ask()[0]), (404, 200))
        self.meter.do({"do": "remove", "id": one})
        self.assertIsNone(self.meter.outer.child)  # Nobody is left, so the address is closed.
        for wrong in ({"name": "", "models": ["small"]}, {"name": "A", "models": []}, {"name": "A", "models": ["claude-opus-5-6"]}, {"name": "A" * 61, "models": ["small"]}, {"name": "A", "models": "small"}):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.meter.do({"do": "add", **wrong})

    def test_a_rule_holds_from_the_next_call_and_cuts_the_one_that_runs(self):
        model = lambda on: self.desk.limits({"model": "small", "on": on})
        for n, (name, rule, asked, code) in enumerate((("this model", lambda on: model(not on), "small", 403), ("all AI", lambda on: self.desk.halt({"on": on}), "small", 503), ("nothing leaves", lambda on: self.desk.limits({"sealed": on}), self.server, 403))):
            with self.subTest(name):
                end = self.running(asked)
                began = time.monotonic()
                rule(True)
                self.assertEqual(end()[0], 200)
                self.assertLess(time.monotonic() - began, 2)  # 1,200 words would have taken 12 seconds.
                self.assertEqual(self.rows(2 * n + 1)[-1]["Result"], "Stopped")
                self.assertEqual(self.ask(asked)[0], code)
                self.assertIsNone(line.status()["active"])  # Whoever waited for the model goes on.
                rule(False)
                self.assertEqual(self.ask(asked)[0], 200)
                self.rows(2 * n + 2)
        end = self.running(self.server)
        model(False)  # What isn't meant goes on.
        wrote = trial.Maker.bill[-1]["wrote"]
        self.until(lambda: trial.Maker.bill[-1]["wrote"] > wrote + 20)
        self.meter.do({"do": "remove", "id": self.meter.view()["programs"][0]["id"]})
        end()
        self.assertEqual(self.rows(7)[-1]["Result"], "Stopped")

    def test_a_limit_holds_while_many_ask_at_once(self):
        app = f"program {self.meter.view()['programs'][0]['id']}"
        self.desk.spend.limit({"app": app, "limit": .01})
        with ThreadPoolExecutor(16) as many:
            said = list(many.map(lambda _: self.ask(self.server, max_tokens=300), range(24)))  # Each can cost $0.003 and a little.
        self.assertEqual({c for c, _ in said}, {200, 402})
        self.assertIn("The limit of $0.01 a month for this program", next(t for c, t in said if c == 402))
        row = next(r for r in self.meter.view()["limits"]["rows"] if r["app"] == app)
        self.assertLessEqual(row["used"], .01)
        self.assertEqual((row["held"], row["name"]), (0, "Report writer"))
        went = sum(c == 200 for c, _ in said)
        self.assertAlmostEqual(row["used"], sum(r["Cost"] for r in self.rows(went)), places=5)
        self.assertEqual({r["Result"] for r in self.rows(went)}, {"Done"})  # What wasn't let through took nothing, so it isn't in the list.
        self.assertEqual(self.ask()[0], 200)  # A model on this computer costs nothing, so no limit stops it.
        self.assertIn("The program Report writer may ask maker:large and small.", self.logged())
        self.assertIn("Report writer may cost at most $0.01 a month.", self.logged())

    def logged(self):
        self.desk.noted()
        return " ".join(r["result"] for r in self.desk.rulings())

    def test_a_window_asks_a_server_and_learns_what_it_took(self):
        chosen = next(c for c in self.desk.choices() if c["id"] == self.server)
        trial.Maker.wants[None] = {"words": "It is on its way"}
        said = self.meter.ask("tune", chosen, {"messages": [{"role": "user", "content": SAID}], "user": "short", "options": {"temperature": 0, "num_predict": 50}}, whole=True)
        self.assertTrue(said["text"])
        self.assertGreater(min(said["read"], said["wrote"]), 0)
        self.assertGreater(said["seconds"], 0)
        self.assertEqual(len(self.rows()), 1)
        # Asked to leave before it began, it doesn't call at all.
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.meter.ask("tune", chosen, {"messages": [{"role": "user", "content": SAID}]}, errand={"left": True})
        self.assertEqual(len(self.rows()), 1)

    def test_no_word_of_what_was_said_is_kept(self):
        self.assertIn("It is on its way", self.ask()[1])
        self.ask(self.server)
        self.assertEqual(len(self.rows(2)), 2)
        held = [f for f in self.home.rglob("*") if f.is_file()]
        self.assertGreater(len(held), 3)
        for file in held:
            for words in (SAID, "It is on its way", self.key, trial.KEY):
                self.assertNotIn(words.encode(), file.read_bytes(), file)

    def test_nobody_writes_into_the_list_by_hand(self):
        self.ask()
        self.rows()
        base = self.meter.view()["base"]
        ask = lambda what, **more: self.desk.bases.do({"do": what, "id": base, "table": "AI calls", **more})
        for what, more in (("add", {"values": {"Model": "x"}}), ("edit", {"row": 1, "values": {"Cost": 0}}), ("remove", {"row": 1}), ("undo", {})):
            with self.subTest(what), self.assertRaisesRegex(ValueError, "writes AI use itself|nothing to undo|Nothing"):
                ask(what, **more)
        # Nor can the whole list be put away, or an older one be laid over it.
        for given in ({"do": "delete"}, {"do": "make app"}, {"do": "backups", "restore": "x"}):
            with self.subTest(given), self.assertRaisesRegex(ValueError, "writes AI use itself"):
                self.desk.bases.do({**given, "id": base})
        self.assertIn("Small", ask("rows")["rows"][0])
        self.ask()
        self.assertEqual(len(self.rows(2)), 2)

    def test_a_backup_check_knows_that_the_list_grows_by_itself(self):
        for _ in range(12):
            self.ask()
        self.rows(12)
        file = self.meter.place()
        old = self.home / "old.sqlite"
        shutil.copyfile(file, old)
        self.ask()
        self.rows(13)

        def found(*statements):
            new = self.home / "new.sqlite"
            shutil.copyfile(file, new)
            with closing(sqlite3.connect(new)) as db, db:
                for s in statements:
                    db.execute(s)
            return clean.said(clean.compare(old, new), {})
        self.assertEqual(found(), [])
        self.assertEqual(found('DELETE FROM "AI calls" WHERE id < 5'), [])  # The oldest go by themselves.
        for change in ('UPDATE "AI calls" SET "Cost"=0.5 WHERE id=3', 'DELETE FROM "AI calls" WHERE id=6', 'DELETE FROM "AI calls"'):
            self.assertIn("the change log has no entry for it", " ".join(found(change)), change)
        # A database of the company's own can't pass for such a list.
        self.assertIn("no entry", " ".join(self.swapped()))

    def swapped(self):
        ident = self.desk.bases.do({"do": "create", "name": "Parts", "tables": [{"name": "Stock", "columns": [{"name": "Part", "kind": "text"}]}]})["id"]
        file, old, new = self.desk.bases.folder / ident / "data.sqlite", self.home / "a.sqlite", self.home / "b.sqlite"
        for place in (old, new):
            shutil.copyfile(file, place)
        with closing(sqlite3.connect(new)) as db, db:
            held = json.loads(db.execute("SELECT held FROM about").fetchone()[0])
            db.execute("UPDATE about SET held=?", (json.dumps({**held, "kept": True}),))
            db.execute('INSERT INTO "Stock"("Part") VALUES(\'planted\')')
        return clean.said(clean.compare(old, new), {})

    def test_a_session_in_a_terminal_can_only_tell(self):
        key = self.meter.session("erp", "cloud")
        cost = lambda n: {"key": "cost_usd", "value": {"doubleValue": n}}
        told = {"resourceLogs": [{"scopeLogs": [{"logRecords": [{"timeUnixNano": str(time.time_ns()), "body": {"stringValue": SAID}, "attributes": [
            {"key": "event.name", "value": {"stringValue": "api_request"}}, {"key": "model", "value": {"stringValue": "claude-opus-5-6"}}, {"key": "duration_ms", "value": {"intValue": "2100"}}, {"key": "prompt", "value": {"stringValue": SAID}},
            {"key": "input_tokens", "value": {"intValue": "20"}}, {"key": "cache_read_tokens", "value": {"intValue": "60"}}, {"key": "output_tokens", "value": {"intValue": "7"}}, cost(.0125)]}]}]}]}
        self.assertEqual([self.ask(key=k, path="v1/logs", **told)[0] for k in (key, self.key, "made-up")], [200, 401, 401])
        self.assertEqual(self.ask(key=key)[0], 401)  # It can't ask anything.
        row = self.rows()[-1]
        self.assertEqual([row[k] for k in ("Asked by", "Model", "Where", "Seconds", "Tokens read", "From cache", "Tokens written", "Cost")], ["Terminal erp", "claude-opus-5-6", "Cloud", 2.1, 80, 60, 7, .0125])
        self.assertAlmostEqual(next(r["used"] for r in self.desk.spend.view()["rows"] if r["app"] == "setup"), .0125)
        self.assertNotIn(SAID.encode(), self.meter.place().read_bytes())
        # The same setup again gets a new key, and the old one is worth nothing.
        self.assertNotEqual(self.meter.session("erp", "cloud"), key)
        self.assertEqual(self.ask(key=key, path="v1/logs", **told)[0], 401)

    def test_claudes_answer_is_shared_out_by_its_calls(self):
        spans = [{"kind": "model", "start": 0, "first": 300, "end": 1000, "state": "done", "input": 1000, "cached": 0, "output": 100}, {"kind": "tool", "start": 1000, "end": 1200, "state": "done"},
                 {"kind": "model", "start": 1200, "first": 1500, "end": 2500, "state": "done", "input": 2000, "cached": 500, "output": 50}]
        self.meter.cloud("assistant", {"id": "claude-opus-5-6", "label": "Claude Opus 5.6", "place": "cloud", "price": [4, 20, .2]}, {"id": "r1", "at": int(time.time() * 1000), "cost": .03, "spans": json.dumps(spans)}, waited=1.5)
        rows = self.rows(2)
        self.assertEqual([(r["Asked by"], r["Tokens read"], r["Seconds"], r["Waited"], r["First word"]) for r in rows], [("Assistant", 1000, 1, 1.5, .3), ("Assistant", 2000, 1.3, 0, .3)])
        self.assertAlmostEqual(sum(r["Cost"] for r in rows), .03)
        self.assertAlmostEqual(rows[0]["Cost"] / rows[1]["Cost"], 6000 / 9000)

    def test_a_pass_ends_with_its_run(self):
        way = self.meter.way("agents", {"id": "small", "label": "Small", "place": "here", "remote": False}, "Task", "r1", 2.5)
        self.assertNotIn(str(self.maker.server_port), way["address"])
        go = lambda model="small": self.through(way, model)
        self.assertEqual((go(), go("another")), (200, 200))
        rows = self.rows(2)
        self.assertEqual([(r["Asked by"], r["For"], r["Model"], r["Run"]) for r in rows], [("Agents", "Task", "Small", "r1")] * 2)  # Whatever name it asks for, it gets the one model.
        self.assertGreaterEqual(rows[0]["Waited"], 2.5)
        self.assertLess(rows[1]["Waited"], 1)  # What a run stood in line for belongs to one call.
        self.meter.over("r1")
        self.assertEqual(go(), 401)

    def through(self, way, model):
        try:
            with urlopen(Request(f"{way['address']}/api/chat", json.dumps({"model": model, "messages": [{"role": "user", "content": "hi"}], "user": "short", "stream": False}).encode(), {"Authorization": f"Bearer {way['key']}"}), timeout=20) as answer:
                return answer.status
        except HTTPError as error:
            return error.code

    def test_a_door_that_breaks_takes_nobody_with_it(self):
        door = self.meter.outer
        end = self.running("small")
        self.assertEqual(line.status()["active"], "Report writer")
        at = door.port = door.at
        os.kill(door.child.pid, signal.SIGKILL)
        end()
        self.until(lambda: line.status()["active"] is None)
        self.assertEqual(self.rows()[-1]["Result"], "Failed")
        self.assertEqual((self.ask()[0], door.at), (200, at))  # The same address as before.

    def test_an_address_that_another_program_holds_is_named(self):
        door = self.meter.outer
        door.close()
        with closing(socket.create_server(("127.0.0.1", 0))) as other:
            door.port = other.getsockname()[1]
            seen = self.meter.do({"do": "open"})
            self.assertEqual((seen["open"], seen["trouble"]), (False, None))
            self.assertIn(f"already uses port {door.port}", seen["shut"])
        seen = self.meter.do({"do": "open"})
        self.assertEqual((seen["open"], seen["shut"], self.ask()[0]), (True, None, 200))

    def test_the_window_has_what_it_shows(self):
        self.assertIsNone(self.meter.view()["trouble"])
        for _ in range(3):
            self.ask()
        self.ask(self.server)
        self.rows(4)
        seen = self.meter.view()
        self.assertEqual((seen["used"]["all"]["calls"], [m["model"] for m in seen["used"]["models"]], [a["asker"] for a in seen["used"]["askers"]]), (4, ["Small", "large on Maker"], ["Report writer"]))
        self.assertGreater(seen["used"]["all"]["cost"], 0)
        self.assertEqual(sorted(n for n, _ in seen["used"]["others"])[:3], ["Claude Haiku 5.5", "Claude Opus 5.6", "Claude Sonnet 5.6"])
        price = next(m for m in seen["models"] if m["id"] == self.server)
        self.assertEqual((price["price"], price["own"]), ([2.0, 10.0, .2], True))
        for wrong in ({"model": "small", "read": 1, "written": 1}, {"model": self.server, "read": -1, "written": 1}, {"model": self.server, "read": True, "written": 1}, {"model": self.server, "read": 1, "written": None}):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.meter.do({"do": "price", **wrong})
        self.meter.do({"do": "price", "model": self.server})
        self.ask(self.server)
        self.assertIsNone(self.rows(5)[-1]["Cost"])  # Without a price, it says so and doesn't guess one.
        self.assertEqual(self.meter.view()["used"]["all"]["unpriced"], 1)

    def test_a_list_of_programs_that_is_broken_opens_nothing(self):
        (self.desk.home / "programs.json").write_text("{")
        code, why = self.ask()
        self.assertEqual((code, "programs.json can't be read" in why), (503, True))


if __name__ == "__main__":
    unittest.main()
