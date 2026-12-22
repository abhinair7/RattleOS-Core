"""Rely on a separately signed provider verdict. Never synthesize approval locally."""

import hashlib, struct, subprocess, time
from pathlib import Path
from .shield import verify
from .core import canonical, require


def fingerprint(path):
    with open(path, "rb") as src:
        digest = hashlib.sha256()
        for chunk in iter(lambda: src.read(1 << 20), b""):
            digest.update(chunk)
        return digest.hexdigest()


class Token:
    def __init__(
        self,
        port,
        journal,
        worker,
        module,
        pin_reader,
        authority,
        verdict,
        signature,
        platform,
        tenant,
    ):
        self.port, self.journal, self.pin_reader = port, journal, pin_reader
        self.worker, self.module = Path(worker).resolve(strict=True), Path(
            module
        ).resolve(strict=True)
        self.v = dict(verdict)
        self.authority = authority
        self.signature = signature
        self.platform, self.tenant = platform, tenant
        self._admit()
        self.key_id = self.v["material_id"]
        require(self.key_id and 0 < self.v["limit"] <= 2**32 - 1)

    def _admit(self):
        v = self.v
        require(
            verify(
                self.port,
                self.authority,
                b"RattleOS.Provider.v1\x00" + canonical(v),
                self.signature,
            )
        )
        require(
            v["platform"] == self.platform
            and v["tenant"] == self.tenant
            and time.time() < v["expiry"]
        )
        require(
            v["worker"] == fingerprint(self.worker)
            and v["module"] == fingerprint(self.module)
        )
        require(v["exclusive_key"] is True and v["rollback_protected"] is True)
        require(
            v["isolated"] is True
            and v["trace_verified"] is True
            and len(v["verdict_digest"]) == 64
        )
        digest = int(v["worker"][:16], 16)
        target = int(hashlib.sha256(self.platform.encode()).hexdigest()[:16], 16)
        require(
            self.port.call(
                "admit_crypto_backend",
                digest,
                digest,
                target,
                target,
                v["trace_verified"],
                v["isolated"],
                1,
            )
        )

    def _run(self, op, iv, aad, payload):
        self._admit()
        require(op in self.v["operations"])
        args = [
            str(self.worker),
            str(self.module),
            self.v["serial"],
            self.v["label"],
            op,
            self.v["profile"],
        ]
        data = b"".join(
            struct.pack("<I", len(x)) + x for x in (self.pin_reader(), iv, aad, payload)
        )
        result = subprocess.run(
            args,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={},
            close_fds=True,
            timeout=15,
            check=False,
        )
        require(
            result.returncode == 0 and time.time() < self.v["expiry"],
            "provider operation failed",
        )
        return result.stdout

    def seal(self, aad, payload):
        require(self.v["profile"] == "aes256" and len(aad) <= 16384)
        n = self.journal.increment("seal:" + self.key_id)
        require(
            self.port.call(
                "seal_context_page",
                n - 1,
                self.v["limit"],
                len(payload),
                67108864,
                1,
                1,
            )
            == n
        )
        nonce = n.to_bytes(12, "big")
        data = self._run("seal", nonce, aad, payload)
        require(len(data) == len(payload) + 16)
        return nonce + data

    def open(self, aad, blob):
        require(self.v["profile"] == "aes256" and 28 < len(blob) <= 67108892)
        require(self.journal.increment("open:" + self.key_id) <= self.v["limit"])
        return self._run("open", blob[:12], aad, blob[12:])

    def sign(self, kind, record, approval, public):
        require(
            kind in ("checkpoint", "journal") and self.v["profile"] in ("p256", "pss")
        )
        message = canonical(["RattleOS.Core.v1", self.tenant, kind, record])
        require(
            verify(
                self.port,
                self.authority,
                b"RattleOS.Approve.v1\x00" + message,
                approval,
            )
        )
        digest = hashlib.sha256(message).digest()
        require(self.journal.increment("approval:" + digest.hex()) == 1)
        n = self.journal.increment("sign:" + self.key_id)
        require(
            self.port.call(
                "sign_authorized_record", 1, 1, n - 1, self.v["limit"], 1, 1, 1
            )
            == n
        )
        signature = self._run("sign", b"", b"", digest)
        require(verify(self.port, public, message, signature))
        return signature
