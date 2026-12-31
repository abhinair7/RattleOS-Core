"""Databases that people make: the Rust engine, its exports, its API and what it learns."""

import csv
import io
import json
from pathlib import Path
import random
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from apps import store
from launcher import bases
from tests.readers import Avro, parquet
from launcher.policy import HOST

COLUMNS = [{"name": "Part", "kind": "text"}, {"name": "Weight (kg)", "kind": "number"}, {"name": "Count", "kind": "whole"}, {"name": "Due", "kind": "date"},
           {"name": "Checked", "kind": "yes"}, {"name": "Grade", "kind": "choice", "choices": ["A", "B's"]}]
FULL = {"Part": "Bölt \"M8\", 'x'\n=2", "Weight (kg)": 1.5, "Count": 9007199254740991, "Due": "2028-02-29", "Checked": True, "Grade": "B's"}


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class BasesTest(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.home = Path(held.name).resolve()
        self.held = bases.Bases(self.home / "company", HOST)
        self.addCleanup(self.held.stop)
        self.id = self.held.do({"do": "create", "name": "Parts", "tables": [{"name": "Incoming parts", "columns": COLUMNS}]})["id"]

    def do(self, what, **more):
        return self.held.do({"do": what, "id": self.id, "table": "Incoming parts", **more})

    def rows(self, **how):
        return self.do("rows", **how)["rows"]

    def test_every_kind_comes_back_as_it_was(self):
        self.do("add", values=FULL)
        self.do("add", values={"Part": "Empty"})
        self.assertEqual(self.rows(), [[1, *FULL.values()], [2, "Empty", None, None, None, None, None]])
        self.assertEqual([r[0] for r in self.rows(sort="Part", down=True)], [2, 1])
        self.assertEqual([r[0] for r in self.rows(search="bölt")] or [r[0] for r in self.rows(search="M8")], [1])
        for bad in ({"Count": 1.5}, {"Count": 2**53}, {"Due": "2026-02-30"}, {"Grade": "C"}, {"Checked": "maybe"}, {"Weight (kg)": "NaN"}, {"Nope": 1}, {}):
            with self.assertRaises(ValueError, msg=bad):
                self.do("add", values=bad)
        self.assertEqual(self.do("rows")["total"], 2)

    def test_everything_can_be_undone_and_the_log_holds(self):
        self.do("add", values=FULL)
        self.do("edit", row=1, values={"Count": 3, "Part": "Nut"})
        self.do("import", csv="Part,Count\nOne,1\nTwo,2\n")
        self.do("remove", ids=[1, 3])
        for left in ([1, 2, 3], [1], [1], []):
            self.do("undo")
            self.assertEqual([r[0] for r in self.rows()], left)
            if left == [1] and self.rows()[0][3] != 3:
                self.assertEqual(self.rows()[0][1:], list(FULL.values()))
        with self.assertRaisesRegex(ValueError, "nothing to undo"):
            self.do("undo")
        # The Python checker reads the log that Rust wrote, with its hashes.
        file = self.held.file(self.id)
        self.assertEqual(store.verify(file)["changes"], 9)
        with sqlite3.connect(file) as db:
            db.execute("DROP TRIGGER changes_stay")
            db.execute("UPDATE changes SET result='Nothing' WHERE id=3")
        db.close()
        with self.assertRaisesRegex(store.Damaged, "altered at entry 3"):
            store.verify(file)

    def test_a_bad_line_adds_nothing(self):
        with self.assertRaisesRegex(ValueError, "Row 3, Count: “x”. It isn't a number. Row 5, Due: “soon”. It isn't a date. Nothing was added"):
            self.do("import", csv="Part;Count;Due\nOne;1;\nTwo;x;\nThree;3;1/2/2027\nFour;4;soon\n")
        self.assertEqual(self.rows(), [])

    def test_a_column_is_read_as_one_hand_wrote_it(self):
        said = self.do("import", csv="Part,Weight (kg),Count,Due,Checked,Grade,Shelf\nA,\"1,250.5\",$3,25/12/2026,x,A,7\nB,12,4,3/1/2027,,B's,8\n")
        self.assertEqual((said["added"], said["unused"]), (2, ["Shelf"]))
        self.assertEqual(self.rows(), [[1, "A", 1250.5, 3, "2026-12-25", True, "A"], [2, "B", 12, 4, "2027-01-03", None, "B's"]], "25/12 settles that 3/1 is January 3")
        said = self.do("import", csv="Part,Due\nC,3/4/2027\n")
        self.assertEqual([(n["value"], n["date"]) for n in said["notes"]], [("3/4/2027", "2027-03-04")], "nothing settles it here, so it is said")

    def test_conditions_and_questions_find_the_same_rows(self):
        self.do("import", csv="Part,Weight (kg),Count,Due,Checked,Grade\nBolt M8,1.5,10,2027-01-10,yes,A\nBolt M10,2.5,,2027-02-10,no,B's\nNut,0.5,30,,,A\n")
        ids = lambda **how: [r[0] for r in self.rows(**how)]  # noqa: E731
        for where, found in (([{"column": "Due", "is": "between", "from": "2027-01-01", "to": "2027-01-31"}], [1]), ([{"column": "Due", "is": "empty"}], [3]), ([{"column": "Due", "is": "filled"}], [1, 2]), ([{"column": "Count", "is": "over", "value": 10}], [3]),
                             ([{"column": "Count", "is": "least", "value": 10}], [1, 3]), ([{"column": "Weight (kg)", "is": "under", "value": 1}], [3]), ([{"column": "Weight (kg)", "is": "most", "value": 1.5}], [1, 3]), ([{"column": "Checked", "is": "yes"}], [1]),
                             ([{"column": "Checked", "is": "not yes"}], [2, 3]), ([{"column": "Grade", "is": "equals", "values": ["A"]}], [1, 3]), ([{"column": "Grade", "is": "not", "values": ["A"]}], [2]), ([{"column": "Part", "is": "has", "value": "bolt"}], [1, 2])):
            self.assertEqual(ids(where=where), found, where)
        self.assertEqual(ids(search="bolt feb"), [2], "each word has to be in the row, and a day is found as people write it")
        self.assertEqual(ids(search="bolt", where=[{"column": "Checked", "is": "yes"}]), [1])
        for bad in ([{"column": "Nope", "is": "empty"}], [{"column": "Part", "is": "like", "value": "x"}], [{"column": "Due", "is": "between", "from": "soon"}], "x", [7]):
            with self.assertRaises(ValueError, msg=bad):
                self.rows(where=bad)
        [said] = self.do("asked", question="parts due in january 2027")["answers"]
        self.assertEqual((said["where"], said["count"], said["of"], said["blind"][0]["count"]), ([{"column": "Due", "is": "between", "from": "2027-01-01", "to": "2027-01-31"}], 1, 3, 1))
        self.assertEqual(self.do("asked", question="parts from Mars")["answers"][0]["unknown"], ["mars"])

    def test_a_removed_database_and_an_old_copy_come_back(self):
        self.do("add", values=FULL)
        copy = self.do("backups", make=True)["made"]
        self.do("remove", ids=[1])
        self.do("backups", restore=copy)
        self.assertEqual(len(self.rows()), 1)
        gone = self.held.do({"do": "delete", "id": self.id})
        self.assertEqual(gone["bases"], [])
        self.held.do({"do": "back", "name": gone["removed"][0]})
        self.assertEqual(len(self.rows()), 1)
        for bad in ("../parts-1234567890", "parts", None):
            with self.assertRaises(ValueError):
                self.held.do({"do": "back", "name": bad})

    def test_exports_hold_the_same_rows(self):
        self.do("add", values=FULL)
        self.do("add", values={"Part": "Empty", "Checked": False})
        files = {f: Path(self.do("export", format=f)["files"][0]) for f in ("csv", "json", "postgres", "mysql", "sqlite", "parquet")}
        read = list(csv.reader(io.StringIO(files["csv"].read_text())))
        self.assertEqual(read[1], ["1", FULL["Part"], "1.5", "9007199254740991", "2028-02-29", "yes", "B's"])
        self.assertEqual(json.loads(files["json"].read_text())["Incoming parts"][0], {"id": 1, **FULL})
        fresh = sqlite3.connect(":memory:")
        fresh.executescript(files["postgres"].read_text())
        copy = sqlite3.connect(files["sqlite"])
        want = [(1, *[int(v) if v is True else v for v in FULL.values()]), (2, "Empty", None, None, None, 0, None)]
        for db in (fresh, copy):
            self.assertEqual(db.execute('SELECT * FROM "Incoming parts" ORDER BY id').fetchall(), want)
            db.close()
        self.assertIn("`Weight (kg)` DOUBLE", files["mysql"].read_text())
        raw = files["parquet"].read_bytes()
        columns = parquet(raw)
        self.assertEqual([(c[0], c[1]) for c in columns], [(n, i) for i, n in enumerate(["id", *FULL], 1)])
        self.assertEqual([c[2] for c in columns], [[1, 2], [FULL["Part"], "Empty"], [1.5, None], [9007199254740991, None], [21243, None], [True, False], ["B's", None]])
        self.assertNotEqual(self.do("export", format="csv")["files"][0], str(files["csv"]))  # Nothing is replaced.

    def test_iceberg_tables_lead_to_every_row(self):
        self.do("table", name=None, table={"name": "Nothing yet", "columns": [{"name": "A", "kind": "text"}]})
        self.do("import", csv="Part,Count,Due\n" + "\n".join(f"P{i},{i},2026-12-{i % 28 + 1:02}" for i in range(60_001)))
        with self.assertRaisesRegex(ValueError, "s3://bucket"):
            self.do("export", format="iceberg", location="bucket")
        for location in (None, "s3://factory/tables/"):
            full, empty = (Path(f) for f in self.do("export", format="iceberg", location=location)["files"])
            root = f"file://{full.parent}" if location is None else "s3://factory/tables"
            here = lambda address: full.parent / address[len(root) + 1:]
            self.assertEqual((full / "metadata/version-hint.text").read_text(), "1")
            held = json.loads((full / "metadata/v1.metadata.json").read_text())
            self.assertEqual((held["format-version"], held["location"], held["last-column-id"]), (2, f"{root}/{full.name}", 7))
            self.assertEqual([f["type"] for f in held["schemas"][0]["fields"]], ["long", "string", "double", "long", "date", "boolean", "string"])
            snapshot = held["snapshots"][0]
            self.assertEqual(held["current-snapshot-id"], snapshot["snapshot-id"])
            # From the snapshot to the list, from the list to the manifest, and from there to the rows.
            notes, schema, (one,) = Avro(here(snapshot["manifest-list"]).read_bytes()).file()
            self.assertEqual([f["field-id"] for f in schema["fields"]], [500, 501, 502, 517, 515, 516, 503, 504, 505, 506, 512, 513, 514])
            manifest = here(one["manifest_path"])
            self.assertEqual((one["manifest_length"], one["added_snapshot_id"], one["added_rows_count"]), (manifest.stat().st_size, snapshot["snapshot-id"], 60_001))
            notes, schema, (entry,) = Avro(manifest.read_bytes()).file()
            self.assertEqual((json.loads(notes["schema"]), notes["content"], notes["format-version"]), (held["schemas"][0], "data", "2"))
            data = entry["data_file"]
            self.assertEqual((entry["status"], data["content"], data["file_format"], data["record_count"]), (1, 0, "PARQUET", 60_001))
            self.assertEqual(data["file_size_in_bytes"], here(data["file_path"]).stat().st_size)
            columns = {name: (number, values) for name, number, values in parquet(here(data["file_path"]).read_bytes())}
            self.assertEqual({n: c[0] for n, c in columns.items()}, {f["name"]: f["id"] for f in held["schemas"][0]["fields"]})
            self.assertEqual((columns["Count"][1], columns["Part"][1][-1]), (list(range(60_001)), "P60000"))
            held = json.loads((empty / "metadata/v1.metadata.json").read_text())
            self.assertEqual((held["snapshots"], "current-snapshot-id" in held), ([], False))

    def test_a_model_says_whether_it_learned_anything(self):
        made = self.held.do({"do": "create", "sample": True})["id"]
        ask = lambda what, **more: self.held.do({"do": what, "id": made, "table": "Readings", **more})
        said = ask("train", target="Stopped next day")
        self.assertTrue(said["better"])
        self.assertLess(said["error"], said["simple"])
        self.assertEqual((said["newest"], said["tested"]), ("Day", 400))
        self.assertEqual({m["name"] for m in said["matters"][:2]}, {"Temperature", "Vibration"})
        hot = ask("predict", model=said["id"], values={"Temperature": 95, "Vibration": 6, "Hours since service": 850, "Shift": "Night"})
        cool = ask("predict", model=said["id"], values={"Temperature": 50, "Vibration": 1, "Hours since service": 10, "Shift": "Morning"})
        self.assertEqual((hot["guess"], cool["guess"]), ("yes", "no"))
        self.assertTrue(ask("train", target="Temperature")["better"])
        self.assertEqual(ask("train", target="Stopped next day")["error"], said["error"])  # The same rows give the same model.
        # The shift is pure chance here, so an honest report says that nothing was learned.
        self.assertFalse(ask("train", target="Shift")["better"])
        with self.assertRaisesRegex(ValueError, "at least 50"):
            self.do("train", target="Checked")

    def test_a_network_learns_and_keeps_heats_together(self):
        made = self.held.do({"do": "create", "sample": "castings"})["id"]
        ask = lambda what, **more: self.held.do({"do": what, "id": made, "table": "Castings", **more})
        for way in ("trees", "network"):
            said = ask("train", target="Strength", way=way, together="Heat", skip=["Passed"])
            self.assertEqual((said["way"], said["together"], said["groups"]), (way, "Heat", 60))
            self.assertTrue(said["better"], way)
            self.assertNotIn("Heat", [m["name"] for m in said["matters"]])
            guess = lambda pour: ask("predict", model=said["id"], values={"Pour temperature": pour, "Magnesium": .35, "Cooling rate": 42, "Silicon": 7, "Degassing": 7, "Alloy": "B"})["guess"]
            self.assertGreater(guess(720), guess(755))
        self.assertEqual(ask("train", target="Strength", way="network", together="Heat", skip=["Passed"])["error"], said["error"])
        # Fewer mistakes than guessing, but a dozen heats in the test are too few to rule out chance. So it isn't claimed.
        said = ask("train", target="Passed", way="network", together="Heat", skip=["Strength"])
        self.assertLess(said["error"], said["simple"])
        self.assertFalse(said["better"])
        low, high = said["low"], said["high"]
        self.assertTrue(0 <= low < said["error"] < high <= 1)

    def test_mixing_heats_looks_better_than_it_is(self):
        # Each heat has a level of its own, and X only says which heat it is. For a new heat it says nothing.
        dice, rows = random.Random(3), []
        for heat in range(12):
            level, x = dice.gauss(0, 1), dice.gauss(0, 1)
            rows += [f"H{heat},{x + dice.gauss(0, .01):.3f},{level + dice.gauss(0, .2):.3f}" for _ in range(30)]
        dice.shuffle(rows)
        made = self.held.do({"do": "create", "name": "Levels", "csv": "Heat,X,Level\n" + "\n".join(rows) + "\n"})["id"]
        ask = lambda **more: self.held.do({"do": "train", "id": made, "table": self.held.view()["bases"][0]["tables"][0]["name"], "target": "Level", "way": "trees", **more})
        mixed, kept = ask(skip=["Heat"]), ask(together="Heat")
        self.assertEqual((mixed["better"], kept["better"], kept["gap"]["test"]), (True, False, "groups"))

    def test_groups_need_enough_values(self):
        made = self.held.do({"do": "create", "sample": "castings"})["id"]
        ask = lambda what, **more: self.held.do({"do": what, "id": made, "table": "Castings", **more})
        with self.assertRaisesRegex(ValueError, "at least 10"):
            ask("train", target="Strength", together="Alloy")

    def test_a_giveaway_column_is_pointed_out(self):
        lines = "\n".join(f"{i % 7},{'late' if i % 3 else 'fine'},{'yes' if i % 3 else 'no'}" for i in range(400))
        made = self.held.do({"do": "create", "name": "Leaky", "csv": "Size,Outcome,Late\n" + lines})["id"]
        self.assertEqual(self.held.do({"do": "train", "id": made, "table": "Leaky", "target": "Late"})["leak"], "Outcome")

    # The API

    def call(self, key, method="GET", path="/tables", body=None, **headers):
        request = urllib.request.Request(f"{self.held.address()}/{self.id}{path}", None if body is None else json.dumps(body).encode(), {"Authorization": f"Bearer {key}", **headers}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status, json.load(answer)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)

    @unittest.skipUnless(HOST.is_file(), "needs make host")
    def test_the_api_does_what_each_key_may(self):
        self.held.start(0)
        reader = self.do("keys", make={"name": "Dashboard", "allow": {"Incoming parts": ["find"], "Gone": ["find"]}})["made"]
        writer = self.do("keys", make={"name": "Scanner", "allow": {"Incoming parts": ["find", "add", "edit"]}})
        self.assertNotIn(writer["made"], (self.held.folder / self.id / "keys.json").read_text())
        writer, table = writer["made"], "/tables/Incoming%20parts"
        self.assertEqual(self.call(writer, "POST", table, FULL), (201, {"id": 1}))
        self.assertEqual(self.call(reader, path=f"{table}/1"), (200, {"id": 1, **FULL}))
        self.assertEqual(self.call(reader, path=f"{table}?search=M8&limit=5")[1]["total"], 1)
        self.assertEqual(self.call(writer, "PATCH", f"{table}/1", {"Count": 4})[0], 200)
        self.assertEqual(self.call(reader, path=f"{table}/1")[1]["Count"], 4)
        for key, method, path, body, code in ((reader, "POST", table, FULL, 403), (writer, "DELETE", f"{table}/1", None, 403), ("ros_no", "GET", table, None, 401), (reader, "GET", "/tables/Other", None, 403),
                                              (writer, "POST", table, {"Count": "x"}, 400), (reader, "GET", f"{table}/9", None, 404), (writer, "PATCH", f"{table}/9", {"Count": 1}, 404)):
            self.assertEqual(self.call(key, method, path, body)[0], code, (method, path))
        self.assertEqual(self.call(reader, Host="evil.example")[0], 403)
        self.assertEqual(self.call(reader, Origin="https://evil.example")[0], 403)
        self.do("keys", remove=1)
        self.assertEqual(self.call(reader)[0], 401)
        with sqlite3.connect(self.held.file(self.id)) as db:
            self.assertEqual([json.loads(a).get("key") for a, in db.execute("SELECT arguments FROM changes WHERE id>1")], ["Scanner", "Scanner"])
        db.close()

    @unittest.skipUnless(HOST.is_file() and shutil.which("node"), "needs make host and node")
    def test_the_generated_clients_work(self):
        self.held.start(0)
        key = self.do("keys", make={"name": "All", "allow": {"Incoming parts": ["find", "add", "edit", "remove"]}})["made"]
        address = f"{self.held.address()}/{self.id}"
        for language, use, runs in (
            ("typescript", "import { connect } from './database.ts';\nconst t = connect(process.argv[2], process.argv[3])('Incoming parts');\n"
             "const { id } = await t.add({ Part: 'Nut', Count: 2, Grade: 'A' });\nawait t.edit(id, { Count: 3 });\nconst { rows } = await t.find({ search: 'nut', limit: 1 });\n"
             "await t.remove(id);\nconsole.log(rows[0].Count, (await t.find()).total);\n", ["node", "--experimental-strip-types", "--no-warnings", "use.ts"]),
            ("python", "import sys\nfrom database import Database\nd = Database(*sys.argv[1:])\ni = d.add('Incoming parts', {'Part': 'Nut', 'Count': 2})\nd.edit('Incoming parts', i, {'Count': 3})\n"
             "r = d.find('Incoming parts', search='nut', from_=0)\nd.remove('Incoming parts', i)\nprint(r['rows'][0]['Count'], d.find('Incoming parts')['total'])\n", ["python3", "use.py"])):
            made = self.do("code", language=language)
            place = self.home / language
            place.mkdir()
            (place / made["name"]).write_text(made["text"])
            (place / runs[-1]).write_text(use)
            (place / "package.json").write_text('{"type": "module"}')
            done = subprocess.run([*runs, address, key], cwd=place, capture_output=True, text=True)
            self.assertEqual(done.stdout.split(), ["3", "0"], done.stderr)
        self.assertEqual(json.loads(self.do("code", language="openapi")["text"])["openapi"], "3.1.0")

    @unittest.skipUnless(HOST.is_file(), "needs make host")
    def test_an_app_is_served_and_goes_back_to_an_earlier_version(self):
        self.held.start(0)
        made = self.do("make app", name="Parts desk", may=["add"])
        address, key = made["address"].split("#")
        self.assertIn(f"//{self.id}.localhost:", address)
        # Not every system knows names under localhost, so the test asks by number, as a browser would.
        plain = address.replace(f"{self.id}.localhost", "127.0.0.1")
        def get(path, name=self.id):
            return urllib.request.urlopen(urllib.request.Request(plain + path, headers={"Host": f"{name}.localhost"}), timeout=10)
        with self.assertRaises(urllib.error.HTTPError) as refused:
            get("", "another-app")
        self.assertEqual(refused.exception.code, 403)
        refused.exception.close()
        with get("") as page:
            self.assertIn("default-src 'self'", page.headers["Content-Security-Policy"])
            self.assertIn(b"app.js", page.read())
        with get("app.json") as page:
            self.assertEqual(json.load(page)["may"], ["find", "add"])
        self.assertEqual(self.call(key, "POST", "/tables/Incoming%20parts", {"Part": "Nut"})[0], 201)
        self.assertEqual(self.call(key, "DELETE", "/tables/Incoming%20parts/1")[0], 403)
        folder = Path(made["app"]["folder"])
        (folder / "leak.json").symlink_to(self.held.folder / self.id / "app.json")  # The key must not be served.
        for path in ("leak.json", "../app.json", "%2e%2e/app.json", "..%2fapp.json", ".git", "nothing.js"):
            with self.assertRaises(urllib.error.HTTPError, msg=path) as refused:
                get(path)
            refused.exception.close()
        (folder / "leak.json").unlink()
        kept = self.do("keep app")["kept"]
        (folder / "app.js").write_text("broken")
        self.do("earlier app", version=kept)
        self.assertIn("Rattle OS", (folder / "app.js").read_text())
        self.do("make app", name="Again")  # A new app gets a new key, and the old one stops working.
        self.assertEqual(self.call(key)[0], 401)

    @unittest.skipUnless(HOST.is_file(), "needs make host")
    def test_changes_arrive_as_they_happen(self):
        self.held.start(0)
        key = self.do("keys", make={"name": "Screen", "allow": {"Incoming parts": ["find"]}})["made"]
        with urllib.request.urlopen(urllib.request.Request(f"{self.held.address()}/{self.id}/live", headers={"Authorization": f"Bearer {key}"}), timeout=10) as stream:
            self.assertEqual(stream.readline(), b": listening\n")
            threading.Thread(target=lambda: self.do("add", values={"Part": "Nut"})).start()
            until = time.time() + 5
            while time.time() < until:
                line = stream.readline()
                if line.startswith(b"data:"):
                    self.assertEqual(json.loads(line[5:]), {"change": 2, "did": "add", "table": "Incoming parts", "id": 1})
                    return
        self.fail("Nothing arrived")


if __name__ == "__main__":
    unittest.main()
