import hashlib, json, os, struct, subprocess, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa, ec, padding, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from infra.core import Port, Journal, MAX, canonical, decode
from infra.cloud import select, Model, invoke, request_for
from infra.fabric import placement
from infra.fabric.migration import Workload
from infra.pager import Pager, Disk
from infra.shield import verify, Appraiser
from infra.cloud.claims import Claims
from infra.token import Token
from infra.mcp import SnapshotGate
from infra.core import HEADER, MAGIC

BINARY = os.environ.get("RATTLEOS_TEST_BINARY", ".build/host/policy-host")


def signed(key, body):
    r, s = utils.decode_dss_signature(key.sign(body, ec.ECDSA(hashes.SHA256())))
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


class SyntheticPages:
    """Ephemeral software AES for test vectors only. Never installed by the broker."""

    def __init__(self, port):
        self.provider = AESGCM(AESGCM.generate_key(256))
        self.port = port
        self.key_id = "ephemeral"
        self.n = 0

    def seal(self, aad, raw):
        self.n = self.port.call(
            "seal_context_page", self.n, 64, len(raw), 1048576, 1, 1
        )
        assert self.n
        nonce = self.n.to_bytes(12, "big")
        return nonce + self.provider.encrypt(nonce, raw, aad)

    def open(self, aad, blob):
        return self.provider.decrypt(blob[:12], blob[12:], aad)


class Runtime(unittest.TestCase):
    def setUp(self):
        self.p = Port(BINARY, 7, 100)
        self.addCleanup(self.p.close)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.j = Journal(self.path / "state.sqlite")
        self.addCleanup(self.j.db.close)
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.pub = self.key.public_key()
        self.now = int(time.time())

    def grant(self, rights=31):
        self.assertEqual(self.p.call(66, 0, 88, rights, self.now, self.now + 90), 1)

    def pager(self):
        self.grant()
        return Pager(
            self.p,
            Disk(self.path / "kv"),
            SyntheticPages(self.p),
            88,
            dict(layers=1, heads=1, width=1, scalar=1, model="test"),
            4,
            16,
            1,
        )

    def test_framing(self):
        expected = HEADER.pack(
            MAGIC, 1, 1, (1).to_bytes(16, "little"), 7, 72
        ) + struct.pack("<9Q", 64, 7, 100, *([0] * 6))
        self.assertEqual(
            expected, bytes.fromhex(Path("tests/ipc/start.hex").read_text())
        )

        def run(data):
            return subprocess.run(
                [BINARY], input=data, capture_output=True, check=True, timeout=5
            ).stdout

        self.assertEqual(len(run(expected * 2)), 48)
        for n in (0, 1, 39, 40, 65, 111):
            self.assertEqual(run(expected[:n]), b"")
        for i in (0, 4, 6, 16, 32, 36):
            bad = bytearray(expected)
            bad[i] ^= 1
            self.assertEqual(run(bad), b"")

    def test_malformed(self):
        for data in (
            b'{"a":1,"a":2}',
            b"\xff",
            b"[NaN]",
            b"[" * 20 + b"]" * 20,
            b'{"a":0.1}',
        ):
            with self.assertRaises((PermissionError, ValueError)):
                decode(data)

    def test_checked_prices(self):
        for a in (0, 1, 9, 100, 4294967295):
            for b in (0, 7, 100):
                self.assertEqual(
                    self.p.call(72, a, b, 9, 11, 5, 7), (a * 9 + b * 11 + 4) // 5 + 7
                )
        self.assertEqual(self.p.call(72, MAX, 1, 2, 2, 1, 0), MAX)
        self.assertEqual(self.p.call(73, 50, 0, 2), MAX)
        self.assertEqual(self.p.call(74, MAX, 2, 2, 2), 0)

    def test_bounds(self):
        for off in range(8):
            for n in range(8):
                self.assertEqual(
                    self.p.call("read_context_slice", off, n, 5, 4, 1, 1),
                    int(off + n <= 5 and n <= 4),
                )
        self.assertEqual(self.p.call("read_context_slice", MAX, 1, MAX, 3, 1, 1), 0)
        self.assertEqual(self.p.call("sys_context_page", 2, 2, 1, 1, 1, 1, 1, 1), 0)
        self.assertEqual(self.p.call("sys_context_page", 1, 2, 1, 1, 1, 1, 2, 1), 0)

    def test_pager(self):
        pager = self.pager()
        self.assertEqual(pager.append(0, b"abcdefgh"), 0)
        pager.spill(0, 0)
        self.assertEqual(pager.append(0, b"xy"), 1)
        with self.assertRaises(PermissionError):
            pager.fault(0, 0)
        with self.assertRaises(PermissionError):
            pager.read(0, 1, 0, 3)
        pager.spill(0, 1)
        self.assertEqual(pager.read(0, 0, 2, 4), b"cdef")
        self.p.call(67, 0)
        with self.assertRaises(PermissionError):
            pager.read(0, 0, 0, 1)

    def test_bad_backing(self):
        pager = self.pager()
        pager.append(0, b"xy")
        with patch.object(pager.store, "put", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                pager.spill(0, 0)
        self.assertEqual(pager.read(0, 0, 0, 2), b"xy")
        pager.spill(0, 0)
        key, version, nonce = pager.refs[0]
        path = pager.store.path / key
        blob = bytearray(path.read_bytes())
        blob[-1] ^= 1
        path.write_bytes(blob)
        pager.refs[0] = (key, hashlib.sha256(blob).hexdigest(), nonce)
        with self.assertRaises(InvalidTag):
            pager.fault(0, 0)
        self.assertNotIn(0, pager.images)

    def test_large_page(self):
        self.grant()
        pager = Pager(
            self.p,
            Disk(self.path / "kv"),
            SyntheticPages(self.p),
            88,
            dict(layers=8, heads=8, width=64, scalar=2),
            16,
            32,
            1,
        )
        data = bytes(range(256)) * 1024
        pager.append(0, data)
        self.assertEqual(pager.read(0, 0, 0, len(data)), data)
        pager.spill(0, 0)
        self.assertEqual(pager.read(0, 0, 0, len(data)), data)

    def test_denied_unpinned_read(self):
        pager = self.pager()
        pager.append(0, b"xy")
        with self.assertRaises(PermissionError):
            self.p.call(81, 0, 7, 0, 2, 0, 88, self.now, 2, read=2)
        self.assertEqual(pager.read(0, 0, 0, 2), b"xy")

    def test_revocation_at_release(self):
        self.grant(8)

        def step(event, binding=18):
            return self.p.call(78, 0, 88, event, 1, binding, self.now, self.now + 60, 1)

        self.assertEqual(step(1), 1)
        self.assertEqual(step(2, 19), 0)
        self.assertEqual(step(2), 2)
        self.assertEqual(step(2), 0)
        self.assertEqual(self.p.call(67, 0), 1)
        self.assertEqual(step(3), 7)
        self.assertEqual(step(3), 0)

    def test_budget(self):
        self.assertEqual(self.p.call(65, 1, 1, 90), 1)
        self.assertEqual(self.p.call(65, 2, 1, 20), 0)
        self.assertEqual(self.p.call(65, 1, 2, 30), 1)
        self.assertEqual(self.p.call(65, 1, 2, 0), 0)
        self.assertEqual(self.p.call(65, 0, 0, 0), 70)
        uid = self.j.reserve("model", 70, 100)
        self.j.transition(uid, 1, 2)
        self.assertEqual(self.j.recover(), 70)
        with self.assertRaises(PermissionError):
            self.j.reserve("model", 31, 100)
        self.j.transition(uid, 5, 3, 42)
        with self.assertRaises(PermissionError):
            self.j.transition(uid, 5, 3, 42)

    def test_gate(self):
        self.grant(8)
        self.assertEqual(self.p.call(68, 0, 88, 8, self.now), 1)
        for subject, right in ((88, 16), (89, 8), (88, 0)):
            self.assertEqual(self.p.call(68, 0, subject, right, self.now), 0)
        self.assertEqual(self.p.call(68, 0, 88, 8, self.now + 90), 0)
        self.assertEqual(self.p.call("dispatch_mcp_call", 2, 1, 1, 1, 1, 1, 9, 1), 0)
        self.assertEqual(self.p.call("sys_mcp_call", 3, 88, 88, 1, 1, 0, 12, 20), 0)
        gate = SnapshotGate(self.p, self.j, BINARY, "digest", 88, 0, self.pub)
        raw = gate.prepare("tests/ipc/start.hex")
        sig = signed(self.key, b"RattleOS.MCP.v1\x00" + raw)
        changed = raw.replace(b"read_snapshot", b"run_command")
        with self.assertRaises(PermissionError):
            gate.execute(changed, sig)
        with self.assertRaises(PermissionError):
            gate.execute(raw, sig)
        gate.revoke()
        self.assertEqual(self.p.call(68, 0, 88, 8, self.now), 0)

    def test_model(self):
        local = Model(
            "local", "qwen2.5:14b", 0, 0, 150, 1024, 3, 1, self.now + 60, "edge"
        )
        cloud = Model(
            "openai", "gpt-4o", 1, 1, 10, 1024, 3, 1, self.now + 60, "us", unit=1
        )
        approved = {("openai", "gpt-4o", "us")}

        def route(label, consent):
            return select(
                self.p,
                [cloud, local],
                20,
                10,
                label,
                consent,
                {"edge", "us"},
                100,
                200,
                1,
                1,
                1,
            )[2]

        self.assertEqual(route(1, approved), local)
        self.assertEqual(route(2, set()), local)
        self.assertEqual(route(2, approved), cloud)
        with patch("infra.cloud.HTTPConnection") as http:
            response = http.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = (
                b'{"done":true,"response":"test","prompt_eval_count":1,"eval_count":1}'
            )
            result = invoke(
                self.p, self.j, local, "a", 10, 20, 0, 100, 1, 1, set(), {"edge"}
            )
            self.assertEqual(result["text"], "test")
            self.assertEqual(result["label"], "UNTRUSTED_DATA")
        with patch.dict(os.environ, OPENAI_API_KEY="synthetic"):
            host, path, headers, body = request_for(cloud, "a", 10)
            self.assertFalse(body["store"])
            self.assertEqual((host, path), ("api.openai.com", "/v1/responses"))

    def test_placement(self):
        offer = dict(
            region="rack1",
            approved=True,
            valid_until=self.now + 60,
            free=100,
            bandwidth=2000000,
            power=400,
            temperature=50,
            bytes=4,
            link_us=1,
            runtime_us=100,
            cost=1,
            intensity=100,
            restart_penalty=0,
            id="a",
        )
        winner = placement(
            self.p,
            [dict(offer, id="b", temperature=99), offer],
            "rack1",
            99,
            100,
            400,
            60,
            2,
            300,
            (1, 1, 1, 1, 1),
        )
        self.assertEqual(winner["id"], "a")

    def test_signatures(self):
        msg = b"approved"
        sig = signed(self.key, msg)
        self.assertTrue(verify(self.p, self.pub, msg, sig))
        self.assertFalse(verify(self.p, self.pub, msg + b"!", sig))
        key = rsa.generate_private_key(65537, 4096)
        rsa_sig = key.sign(
            msg,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32),
            hashes.SHA256(),
        )
        self.assertTrue(verify(self.p, key.public_key(), msg, rsa_sig))
        self.assertFalse(verify(self.p, key.public_key(), msg, rsa_sig[:-1]))
        with self.assertRaises(PermissionError):
            Token(
                self.p,
                self.j,
                BINARY,
                BINARY,
                lambda: b"",
                self.pub,
                {},
                sig,
                "host",
                88,
            )

    def test_attestation(self):
        verifier = Appraiser(self.p, self.pub)
        nonce = verifier.challenge("worker", "image", "channel", ["dev"])
        report = dict(
            challenge=nonce,
            identity="worker",
            measurement="image",
            channel="channel",
            devices=["dev"],
            debug=False,
            expires=self.now + 30,
        )
        sig = signed(self.key, b"RattleOS.Attestation.v1\x00" + canonical(report))
        self.assertEqual(verifier.consume(report, sig), report["expires"])
        with self.assertRaises(PermissionError):
            verifier.consume(report, sig)

    def test_migration(self):
        w = Workload(
            self.p,
            self.j,
            Disk(self.path / "backing"),
            SyntheticPages(self.p),
            "job",
            self.pub,
        )
        receipt = w.checkpoint(1, "layout", 4, [], {"seed": 4})
        appraisal = dict(
            workload="job",
            epoch=1,
            digest=w.head()[2],
            destination=7,
            expires=self.now + 60,
            cursor=4,
            source_fenced=True,
            destination_active=True,
            effects_reconciled=True,
        )
        sig = signed(self.key, b"RattleOS.Migrate.v1\x00" + canonical(appraisal))
        self.assertEqual(w.migrate(receipt, "layout", appraisal, sig)[0], 2)
        with self.assertRaises(PermissionError):
            w.migrate(receipt, "layout", appraisal, sig)

    def test_claim(self):
        self.grant(16)
        with patch("infra.cloud.claims.ssl.create_default_context"):
            adapter = Claims(
                self.p,
                self.j,
                "cluster.example",
                "/ca",
                "/token",
                "workers",
                {"gpu": {"max": 1, "ttl": 120, "hard_stop": True}},
                self.pub,
                100,
                88,
            )
        plan = dict(
            namespace="workers",
            api="cluster.example",
            tenant=88,
            device_class="gpu",
            count=1,
            expiry=self.now + 60,
            charge=10,
            boot=7,
            id="a" * 32,
            cleanup=True,
        )
        sig = signed(self.key, b"RattleOS.Claim.v1\x00" + canonical(plan))

        def reply(method, body):
            self.assertEqual(method, "POST")
            return {"metadata": dict(body["metadata"], uid="uid")}

        with patch.object(adapter, "_request", side_effect=reply):
            self.assertEqual(adapter.create(0, plan, sig)[1], "uid")
            with self.assertRaises(PermissionError):
                adapter.create(0, plan, sig)
