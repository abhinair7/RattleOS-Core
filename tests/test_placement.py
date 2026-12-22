"""Offline Ollama, registry and Core fixtures. No models or accelerator required."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import threading
import time
import unittest
from unittest.mock import Mock, patch

from launcher import placement as p

GB = 10**9
DIGEST = "sha256:" + "a" * 64
CHILD = "sha256:" + "b" * 64
LAYERS = [dict(mediaType="application/vnd.ollama.image.model", size=4 * GB, digest="weight"),
          dict(mediaType="application/vnd.ollama.image.template", size=100, digest="template")]
METAL = dict(id="metal", label="Apple M4", available=12 * GB)
CPU = dict(id="cpu", label="arm64 SIMD", available=10 * GB)
INFO = {"general.architecture": "qwen2", "general.parameter_count": 7615616512,
        "qwen2.block_count": 28, "qwen2.context_length": 32768, "qwen2.embedding_length": 3584,
        "qwen2.attention.head_count": 28, "qwen2.attention.head_count_kv": 4}
SIZE = 4 * GB + 200


class Ollama(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, data):
        self.wfile.write(json.dumps(data).encode() + b"\n")
        self.wfile.flush()

    def do_GET(self):
        s = self.server
        s.paths.append(self.path)
        self.send_response(200)
        self.end_headers()
        if self.path == "/api/tags":
            self.send(dict(models=s.tags))
        elif self.path == "/api/ps":
            self.send(dict(models=s.live))
        elif "/manifests/" in self.path and s.index:
            self.send(dict(mediaType=p.INDEX, manifests=[dict(mediaType=p.MANIFEST, runner="llamacpp", digest=CHILD)]))
        elif "/manifests/" in self.path or self.path.endswith("/blobs/" + CHILD):
            self.send(dict(config=s.descriptor, layers=LAYERS))
        elif self.path.endswith("/blobs/" + DIGEST):
            self.send(s.config)

    def do_POST(self):
        s = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s.paths.append(self.path)
        self.send_response(200)
        self.end_headers()
        if self.path == "/api/show":
            self.send(s.config)
        elif self.path == "/api/pull" and body["stream"]:
            s.runner = body.get("runner")
            if s.mode == "broken":
                self.send(dict(status="pulling manifest"))
                return
            if s.mode == "bad":
                self.wfile.write(b"{oops}\n")
                return
            if s.mode == "error":
                self.send(dict(error="internal error"))
                return
            self.send(dict(digest="weight", total=4 * GB, completed=s.partial))
            if s.mode == "pause":
                s.partial = GB
                self.send(dict(digest="weight", total=4 * GB, completed=s.partial))
                self.rfile.read(1)  # Even with no further progress cancellation must disconnect.
                s.closed.set()
                return
            if s.mode == "resume":
                s.resume.wait(3)
            self.send(dict(digest="weight", total=4 * GB, completed=4 * GB))
            for part in ("template", DIGEST):
                self.send(dict(digest=part, total=100, completed=100))
            self.send(dict(status="verifying sha256 digest"))
            s.check.wait(3)
            self.send(dict(status="success"))

    def do_DELETE(self):
        self.server.paths.append(self.path)
        self.send_response(200)
        self.end_headers()


class Placement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
        cls.url = f"http://127.0.0.1:{cls.s.server_port}"
        threading.Thread(target=cls.s.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown()
        cls.s.server_close()

    def setUp(self):
        s = self.s
        s.paths, s.tags, s.live = [], [], []
        s.index, s.descriptor = False, dict(size=100, digest=DIGEST)
        s.config = dict(model_info=INFO.copy(), file_type="Q4_K_M")
        s.mode, s.partial = "pause", 0
        s.resume, s.check, s.closed = threading.Event(), threading.Event(), threading.Event()
        self.free = Mock(return_value=20 * GB)
        fake = patch.multiple(p, OLLAMA=self.url, REGISTRY=self.url, _free=self.free)
        fake.start()
        self.addCleanup(fake.stop)
        self.pulls = p.Pulls()

    def wait(self, state, done=None):
        until = time.monotonic() + 3
        while time.monotonic() < until:
            row = self.pulls.view()["demo"]
            if row["state"] == state and (done is None or row["done"] == done):
                return row
            time.sleep(.005)
        self.fail(str(row))

    def test_registry_only_reads_manifest_and_config(self):
        d = p.inspect("acme/model:7b", [METAL, CPU])
        self.assertEqual(self.s.paths, ["/api/tags", "/v2/acme/model/manifests/7b", "/v2/acme/model/blobs/" + DIGEST, "/api/ps"])
        self.assertFalse(d["installed"])
        self.assertEqual((d["bytes"], d["weights_bytes"], d["parameters"]), (SIZE, 4 * GB, 7615616512))
        self.assertEqual(d["kv_bytes"], 28 * 4 * 128 * 4 * 16384)
        self.assertEqual((d["fits"], d["context_safe"]), ("yes", 32768))
        self.assertTrue(0 < d["speed"]["low"] < d["speed"]["high"])
        self.assertIn("Estimated", d["speed"]["basis"])
        self.assertIsNone(p.inspect("demo", [CPU])["speed"])
        self.assertIn("/v2/library/demo/manifests/latest", self.s.paths)

    def test_installed_never_calls_registry(self):
        self.s.tags = [dict(name="demo:latest", size=SIZE, digest="b" * 64, details=dict(quantization_level="Q4_K_M"))]
        raw = json.dumps(dict(layers=LAYERS + [dict(mediaType=p.MANIFEST, digest=CHILD)])).encode()
        with patch.object(p.Path, "open", return_value=BytesIO(raw)):
            d = p.inspect("demo", [METAL], 4096)
        self.assertEqual(self.s.paths, ["/api/tags", "/api/show", "/api/ps"])
        self.assertTrue(d["installed"])
        self.assertEqual(d["weights_bytes"], 4 * GB)
        self.assertEqual(d["kv_bytes"], 224 * 2**20)
        self.assertEqual(d["precision"], "Q4_K_M")

    def test_manifest_list_pins_runner(self):
        self.s.index, self.s.mode = True, "good"
        self.assertEqual(p.inspect("demo", [CPU])["bytes"], SIZE)
        self.assertIn("/v2/library/demo/blobs/" + CHILD, self.s.paths)
        self.s.check.set()
        self.pulls.start("demo")
        self.wait("done")
        self.assertEqual(self.s.runner, "llamacpp")

    def test_bounded_config_only(self):
        for change in (dict(size=1_000_001), dict(digest="../bad"), dict(mediaType="application/vnd.ollama.image.model")):
            self.s.descriptor = dict(size=100, digest=DIGEST)
            self.s.descriptor.update(change)
            self.assertIsNone(p.inspect("demo", [CPU])["layers"])
        self.assertFalse(any("/blobs/" in path for path in self.s.paths))
        with self.assertRaises(ValueError):
            p._read(BytesIO(b'{"value":1}'), 10)

    def test_no_simple_formula(self):
        for field in ("qwen2.expert_count", "qwen2.attention.sliding_window", "qwen2.attention.shared_kv_layers",
                      "qwen2.attention.kv_shared_count", "qwen2.ssm.state_size"):
            with self.subTest(field=field):
                self.s.config["model_info"] = {**INFO, field: 4}
                d = p.inspect("demo", [METAL])
                self.assertEqual(d["weights_bytes"], 4 * GB)
                self.assertIsNone(d["speed"])
                self.assertIsNone(d["kv_bytes"])
                self.assertIsNone(d["context_safe"])
                self.assertEqual(d["fits"], "unknown")

    def test_unknown_architecture_and_sparse_registry_metadata(self):
        for info in ({"general.architecture": "unknown"}, {"model_family": "qwen2", "model_type": "7.6B"}):
            self.s.config = info
            d = p.inspect("demo", [METAL])
            self.assertEqual(d["fits"], "unknown")
            for field in ("parameters", "kv_bytes", "context_safe", "speed"):
                self.assertIsNone(d[field])

    def test_shared_memory_reserve_and_running_models(self):
        self.s.live = [dict(name="other", size=5500000000)]
        d = p.inspect("demo", [METAL, CPU])
        self.assertEqual((d["fits"], d["context_safe"]), ("no", 8192))
        self.assertEqual(p.inspect("demo", [METAL, CPU], 8192)["fits"], "tight")
        self.s.live = [dict(name="demo", size=6 * GB)]
        self.assertEqual(p.inspect("demo", [METAL, CPU])["fits"], "yes")
        self.assertEqual(p.inspect("demo", [METAL, CPU], 32769)["fits"], "no")
        self.s.live = [dict(name="other", size=6 * GB)]
        self.assertEqual(p.inspect("demo", [dict(METAL, available=20 * GB), dict(CPU, available=6 * GB)])["fits"], "no")
        self.assertEqual(p.inspect("demo", [dict(CPU, id="cuda:abc")])["fits"], "yes")

    def test_cancel_duplicate_and_resume(self):
        self.assertEqual(self.pulls.start("demo")["state"], "waiting")
        row = self.wait("downloading", GB)
        self.assertGreater(row["bytes_per_second"], 0)
        self.assertIsNotNone(row["seconds_left"])
        with self.assertRaises(ValueError):
            self.pulls.start("library/demo:latest")
        self.pulls.cancel("demo")
        self.wait("cancelled")
        self.assertTrue(self.s.closed.wait(2))
        self.assertNotIn("/api/delete", self.s.paths)
        self.s.mode = "resume"
        self.pulls.start("demo")
        self.assertIsNone(self.wait("downloading", GB)["bytes_per_second"])
        self.s.resume.set()
        self.assertEqual(self.wait("checking", SIZE)["total"], SIZE)
        self.s.check.set()
        self.assertEqual(self.wait("done", SIZE)["seconds_left"], 0)
        self.assertEqual(self.s.paths.count("/api/pull"), 2)

    def test_disk_margin_and_names(self):
        for name in ("", "a/b/c", "../foo", "/x", "a:tag?x", "a:../x", "a:b:c", "x\n", "host.com/x", "a" * 81, None):
            with self.assertRaises(ValueError):
                self.pulls.start(name)
        self.assertEqual(self.s.paths, [])
        minimum = SIZE * 11 // 10 + 5 * GB
        self.free.return_value = minimum - 1
        with self.assertRaisesRegex(ValueError, "10%"):
            self.pulls.start("demo")
        self.assertNotIn("/api/pull", self.s.paths)
        self.free.return_value = minimum
        self.s.mode = "good"
        self.s.check.set()
        self.pulls.start("demo")
        self.wait("done")

    def test_broken_streams_never_succeed(self):
        for self.s.mode in ("broken", "bad", "error"):
            self.pulls.start("demo")
            self.assertTrue(self.wait("failed")["error"])

    def test_rate_counts_deltas_across_layers_and_expires(self):
        job = p._Pull("demo", 1000)
        with patch.object(p.time, "monotonic", side_effect=[0, 1, 2, 3, 4, 10]):
            job.update(dict(digest="a", total=700, completed=500))
            job.update(dict(digest="a", total=700, completed=600))
            job.update(dict(digest="b", total=300, completed=100))
            job.update(dict(digest="b", total=300, completed=200))
            row = job.view()
            self.assertEqual((row["done"], row["total"], row["bytes_per_second"], row["seconds_left"]), (800, 1000, 50, 4))
            self.assertIsNone(job.view()["seconds_left"])

    def test_removal(self):
        self.s.live = [dict(name="demo:latest")]
        with self.assertRaisesRegex(ValueError, "in use"):
            self.pulls.remove("demo")
        self.assertNotIn("/api/delete", self.s.paths)
        self.s.live = []
        self.pulls.remove("demo")
        self.assertEqual(self.s.paths[-1], "/api/delete")


class Choice(unittest.TestCase):
    def setUp(self):
        self.models = [dict(id=k, label=k.upper(), place=k, remote=k != "here") for k in ("here", "server", "cloud")]
        self.rule = dict(place="mix", model="here", fallback="server", private=False, consent=True)
        self.port = Mock()
        self.port.call.side_effect = lambda op, private, remote, consent: int(not remote or (consent and not private))

    def choose(self, ready=False, **changes):
        return p.choose({**self.rule, **changes}, self.models, self.port, lambda _: ready)

    def test_local_first_and_named_fallback(self):
        self.assertEqual(self.choose(True, private=True, consent=False)["id"], "here")
        self.port.call.assert_called_once_with(44, 1, 0, 0)
        self.assertEqual(self.choose()["id"], "server")
        self.port.call.assert_called_with(44, 0, 1, 1)
        self.assertEqual(self.choose(place="cloud", model=None)["id"], "cloud")
        with self.assertRaises(ValueError):
            self.choose(fallback=None)
        with self.assertRaises(ValueError):
            self.choose(place="here")

    def test_no_private_or_unapproved_remote(self):
        for place in ("cloud", "server", "mix"):
            for private, consent in ((True, True), (False, False)):
                with self.assertRaises(ValueError):
                    self.choose(place=place, model="here" if place == "mix" else place, private=private, consent=consent)
                self.port.call.assert_called_with(44, int(private), 1, int(consent))

    def test_denial_timeout_and_bad_metadata(self):
        for answer in (0, None, True, "1", RuntimeError()):
            self.port.call.side_effect = [answer]
            with self.assertRaises(ValueError):
                self.choose(True)
            self.port.call.side_effect = [answer]
            with self.assertRaises(ValueError):
                self.choose()
        self.models[2]["remote"] = False
        with self.assertRaises(ValueError):
            self.choose(place="cloud", model="cloud", private=True)
        with self.assertRaises(ValueError):
            self.choose(consent="false")

    def test_loopback_server_and_unexpected_approval(self):
        self.models[1]["remote"] = False
        self.assertEqual(self.choose(private=True, consent=False)["id"], "server")
        self.port.call.assert_called_once_with(44, 1, 0, 0)
        self.port.call.side_effect = None
        self.port.call.return_value = 1
        with self.assertRaises(ValueError):
            self.choose(place="cloud", model="cloud", private=True)

    def test_local_fallback_and_failed_capacity_check(self):
        self.models.append(dict(id="small", label="Small", place="here", remote=False))
        rule = {**self.rule, "fallback": "small", "private": True}
        chosen = p.choose(rule, self.models, self.port, lambda key: key == "small")
        self.assertEqual(chosen["id"], "small")
        self.port.call.assert_called_once_with(44, 1, 0, 1)
        with self.assertRaises(ValueError):
            self.choose(ready=None)
        self.assertEqual(self.port.call.call_count, 1)
