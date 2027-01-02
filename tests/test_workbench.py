"""Capacity plans, the load test, SQL, looks, machines and proofs, without a network or a GPU."""

from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest

from apps import business
from launcher import bench, capacity, nodes, proofs, workbench
from launcher.policy import Policy

GB = 10**9
MODEL = dict(repo="a/b", revision="0" * 40, kind="Test", params=32 * GB, stored=64 * GB, layers=64, heads=64, attention="GQA 64:8", full=64 * 2 * 8 * 128, sliding=0,
             window=0, experts=0, used=0, inside=0, context=40960, precision="bfloat16", notes=[])


class Server(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body["model"] == "gone":
            self.send_error(404)
            return
        self.send_response(200)
        self.end_headers()
        for i in range(5):
            time.sleep(.01)
            self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": "a"}}]}).encode() + b"\n\n")
            self.wfile.flush()
        self.wfile.write(b'data: {"choices": [], "usage": {"completion_tokens": 10}}\n\ndata: [DONE]\n\n')


class WorkbenchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = Policy(True)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/v1"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.file = self.home / "company.sqlite"
        business.start(self.file, "Test", sample=True)
        self.bench = workbench.Workbench(self.home, self.file, self.policy)

    # Plans

    def test_a_plan_uses_the_fewest_that_fit_and_the_kernel_agrees(self):
        with self.policy.port() as port:
            for row in capacity.plan(MODEL, {}, port)["rows"]:
                if row["ok"]:
                    self.assertLessEqual(row["weights"] + row["cache"] + 2 * GB, row["usable"])
                    self.assertFalse(any(t["ok"] for t in row["tried"] if t["count"] < row["count"]))
                    self.assertLessEqual(row["itl_ms"], 25)

    def test_a_model_that_cannot_fit_says_so(self):
        with self.policy.port() as port:
            for row in capacity.plan({**MODEL, "params": 10**14, "stored": 2 * 10**14}, {}, port)["rows"]:
                self.assertEqual((row["ok"], row["memory"], row["why"]), (False, False, "memory"))

    def test_the_memory_of_a_request_is_what_the_makers_measured(self):
        base = {"hidden_size": 6144, "num_attention_heads": 64, "max_position_embeddings": 2**20}
        each = lambda config: capacity.cache(capacity.architecture("a/b", "0" * 40, {**base, **config}, {"total": 10**9}), 1, 2.0)
        # GLM-5.2 keeps 95.23 kB for each token, of which 5.38 kB are the index that 21 of its 78 layers have: https://arxiv.org/abs/2611.07542, equation 1.
        glm = {"num_hidden_layers": 78, "kv_lora_rank": 512, "qk_rope_head_dim": 64, "index_head_dim": 128, "indexer_types": ["full"] * 21 + ["shared"] * 57}
        self.assertEqual(each(glm), 95_232)
        self.assertEqual(round(each(glm) * 2**20 / 2**30), 93)  # A million tokens don't fit on one card, however few people ask.
        self.assertEqual(each({**glm, "indexer_types": None}), (78 * 576 + 78 * 128) * 2)  # Without a word about it, every layer has its own.
        self.assertEqual(each({"num_hidden_layers": 61, "kv_lora_rank": 512, "qk_rope_head_dim": 64}), 61 * 576 * 2)
        self.assertEqual(each({"num_hidden_layers": 64, "num_key_value_heads": 8, "head_dim": 128}), 64 * 2 * 8 * 128 * 2)  # Qwen3-32B.

    def test_plans_refuse_nonsense(self):
        with self.policy.port() as port:
            for body in ({"prompt": 0}, {"itl_ms": "5"}, {"weights": "fp3"}, {"prompt": 40000, "output": 2000}):
                with self.assertRaises(ValueError):
                    capacity.plan(MODEL, body, port)

    # Load tests

    def test_tokens_rent_or_buy_starts_from_dated_prices_and_needs_no_network(self):
        known = self.bench.pages()["ways"]()
        self.assertRegex(known["prices"]["read"], r"^20\d\d-\d\d-\d\d$")
        for kind in ("rent", "buy"):
            self.assertTrue(all(p["source"].startswith("https://") and p["from"] for p in known["prices"][kind].values()))
        ask = {"read": 0, "write": 100, "speed": 1111.111, "busy": 1, "gpus": 1, "read_price": 0, "write_price": 2, "rent": 4.5, "price": 36000, "years": 3, "watts": 1000, "power": .1, "care": 0}
        said = self.bench.actions()["ways"](ask)
        self.assertEqual((said["best"], round(said["even"]["rent"], 2)), ("token", .56))
        for wrong in ({"write": "x"}, {"speed": 0}, {"years": None}, {"rent": True}):
            with self.assertRaises(ValueError):
                self.bench.actions()["ways"]({**ask, **wrong})

    def test_a_load_test_counts_and_times_every_request(self):
        for mode in ("closed", "open"):
            load = bench.Load({"url": self.url, "model": "m", "requests": 6, "concurrency": 3, "mode": mode, "rate": 50})
            load.run()
            seen = load.view()
            self.assertEqual((seen["state"], seen["finished"], seen["failed"]), ("done", 6, 0))
            self.assertGreaterEqual(seen["ttft"]["p50"], 10)
            self.assertGreaterEqual(seen["e2e"]["p50"], 50)
            self.assertEqual(seen["itl"]["n"], 24)
            self.assertEqual(seen["per_chunk"], 2)

    def test_percentiles_are_times_that_happened(self):
        s = bench.spread([i / 1000 for i in range(1, 1001)])
        self.assertEqual([round(s[k], 6) for k in ("p50", "p90", "p99", "p999", "max")], [500, 900, 990, 999, 1000])

    def test_a_load_test_that_fails_says_why(self):
        load = bench.Load({"url": self.url, "model": "gone"})
        load.run()
        self.assertEqual(load.view()["state"], "failed")
        self.assertIn("404", load.view()["error"])

    def test_keys_and_plain_text_stay_on_your_network(self):
        for body in ({"url": "http://8.8.8.8/v1", "model": "m"}, {"url": self.url, "model": "m", "key": "sk-secret"}, {"url": "file:///etc/passwd", "model": "m"}):
            with self.assertRaises(ValueError):
                bench.Load(body)

    # Records as SQL

    def test_sql_reads_and_cannot_write(self):
        self.assertEqual(self.bench.sql({"text": "SELECT count(*) AS n FROM products"})["rows"], [[12]])
        before = self.file.read_bytes()
        for text in ("DELETE FROM products", "UPDATE products SET stock=0 RETURNING id", "DROP TABLE products", "PRAGMA writable_schema=1", "ATTACH 'x' AS y",
                     "SELECT 1; DELETE FROM products", "SELECT load_extension('x')", "VACUUM INTO 'copy'", ""):
            with self.assertRaises(ValueError):
                self.bench.sql({"text": text})
        self.assertEqual(before, self.file.read_bytes())

    def test_sql_shows_a_limited_number_of_rows(self):
        found = self.bench.sql({"text": "WITH RECURSIVE a(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM a WHERE n<900) SELECT n FROM a"})
        self.assertEqual((len(found["rows"]), found["more"]), (500, True))

    # Looks

    def test_the_look_is_kept_in_a_file_that_people_can_edit(self):
        self.bench.look({"theme": "light", "overview": ["calls"]})
        kept = json.loads((self.home / "desktop.json").read_text())
        self.assertEqual((kept["theme"], kept["overview"]), ("light", ["calls"]))
        (self.home / "desktop.json").write_text('{"theme": "pink"}')
        self.assertEqual(self.bench.look()["theme"], "light")  # White and gold, as at the start.
        self.assertIn("theme", self.bench.look()["error"])
        for bad in ({"theme": "pink"}, {"overview": ["calls", "calls"]}, {"overview": ["x"]}, {"other": 1}):
            with self.assertRaises(ValueError):
                self.bench.look(bad)

    # Machines, health and proofs

    def test_a_linux_machine_is_read(self):
        found = nodes.parse("#host\ngpu-7\n#cpu\n96\n#memory\nMemTotal: 1024 kB\n#numa\n2\n#gpus\n" + ", ".join(["1"] * len(nodes.FIELDS)) + "\n#rdma\nmlx5_0\n#end\n")
        self.assertEqual((found["system"], found["cores"], found["memory"], len(found["gpus"]), found["rdma"]), ("gpu-7", 96, 1024 * 1024, 1, ["mlx5_0"]))
        with self.assertRaises(ValueError):
            nodes.read("-oProxyCommand=x", ["safe"])

    def test_health_notices_damage(self):
        state = lambda: {c["name"]: c["state"] for c in proofs.health(self.policy, self.file)}
        self.assertEqual(state()["Company records"], "ok")
        with closing(sqlite3.connect(self.file)) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("DELETE FROM customers WHERE id=1")
            db.commit()
        self.assertEqual(state()["Company records"], "bad")

    @unittest.skipUnless(proofs.CHECKER.is_file(), "needs the AnTT checker")
    def test_every_theorem_is_checked_and_explained(self):
        found = proofs.prove()
        self.assertTrue(found["ok"], found["why"])
        self.assertEqual([t["name"] for t in found["theorems"] if not t["means"]], [])


if __name__ == "__main__":
    unittest.main()
