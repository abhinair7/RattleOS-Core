"""Single-context page manager. Only immutable ledger-bound ciphertext leaves the host."""

from pathlib import Path
import os, secrets, hashlib, threading, time
from .core import require, canonical


class Disk:
    def __init__(self, path):
        self.path = Path(path)
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)

    def put(self, key, value):
        require(len(key) == 64 and key.isalnum())
        path = self.path / key
        with path.open("xb") as out:
            out.write(value)
            out.flush()
            os.fsync(out.fileno())
        fd = os.open(self.path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return hashlib.sha256(value).hexdigest()

    def get(self, key, version, size):
        require(len(key) == 64 and key.isalnum())
        with (self.path / key).open("rb") as src:
            data = src.read(size + 1)
        require(len(data) == size and hashlib.sha256(data).hexdigest() == version)
        return data

    def delete(self, key, version):
        require(len(key) == 64 and key.isalnum())
        path = self.path / key
        require(hashlib.sha256(path.read_bytes()).hexdigest() == version)
        path.unlink()


class Pager:
    """One exclusive policy port per context. Trusted callers hold a live grant slot."""

    def __init__(self, port, store, shield, tenant, layout, page_tokens, limit, frames):
        self.port, self.store, self.shield = port, store, shield
        self.tenant = tenant
        self.layout = canonical(layout)
        self.id = secrets.token_hex(16)
        self.generation = port.boot
        self.stride = port.call(
            74, layout["layers"], layout["heads"], layout["width"], layout["scalar"]
        )
        self.size = page_tokens * self.stride
        require(
            0 < self.size <= 64 * 1024 * 1024
            and 1 <= frames <= 256
            and limit <= 256 * page_tokens
        )
        require(
            port.call(
                "create_context",
                layout["layers"],
                layout["heads"],
                layout["width"],
                layout["scalar"],
                page_tokens,
                limit,
                self.size,
                self.stride,
            )
        )
        self.page_tokens, self.limit, self.frames = page_tokens, limit, frames
        self.images, self.refs, self.lengths = set(), {}, []
        self.total = self.ticket = 0
        self.lock = threading.RLock()

    def allow(self, grant, rights):
        import time

        require(self.port.call(68, grant, self.tenant, rights, int(time.time())) == 1)

    def transition(self, i, event, ticket, expected):
        require(
            self.port.call(69, i, self.generation, event, ticket) == expected,
            "invalid page transition",
        )

    def append(self, grant, raw):
        with self.lock:
            self.allow(grant, 1)
            require(len(self.images) < self.frames and len(raw) % self.stride == 0)
            count = len(raw) // self.stride
            new = self.port.call(
                "append_kv_page",
                self.total,
                count,
                self.page_tokens,
                self.limit,
                self.total % self.page_tokens,
                self.limit - self.total,
            )
            require(new > self.total)
            i = len(self.lengths)
            image = bytearray(self.size)
            image[: len(raw)] = raw
            require(
                self.port.call(
                    80,
                    i,
                    self.generation,
                    0,
                    grant,
                    self.tenant,
                    int(time.time()),
                    len(raw),
                    payload=image,
                )
            )
            self.images.add(i)
            self.lengths.append(len(raw))
            self.total = new
            return i

    def aad(self, i, key):
        return canonical(
            [
                "RattleOS.KV.v1",
                self.tenant,
                self.id,
                self.generation,
                i,
                self.lengths[i],
                hashlib.sha256(self.layout).hexdigest(),
                self.shield.key_id,
                key,
                self.size,
            ]
        )

    def spill(self, grant, i):
        with self.lock:
            self.allow(grant, 4)
            require(i in self.images)
            key = secrets.token_hex(32)
            raw = self.port.call(
                81,
                i,
                self.generation,
                0,
                self.size,
                grant,
                self.tenant,
                int(time.time()),
                4,
                read=self.size,
            )
            sealed = self.shield.seal(self.aad(i, key), raw)
            require(len(sealed) == self.size + 28)
            self.ticket += 1
            self.transition(i, 4, self.ticket, 2)
            try:
                version = self.store.put(key, sealed)
                self.allow(grant, 4)
            except BaseException:
                self.transition(i, 7, self.ticket, 1)
                raise
            require(self.port.call(82, i, self.generation, self.ticket))
            old = self.refs.get(i)
            self.refs[i] = (key, version, sealed[:12])
            self.images.remove(i)
            if old:
                self.store.delete(*old[:2])

    def fault(self, grant, i):
        with self.lock:
            self.allow(grant, 2)
            require(0 <= i < len(self.lengths))
            state = 1 if i in self.images else 3
            action = self.port.call(
                "sys_context_page",
                i,
                len(self.lengths),
                state,
                self.frames - len(self.images),
                1,
                self.generation,
                self.port.boot,
                i in self.refs,
            )
            if action == 1:
                return
            require(action == 4, "no free frame or invalid backing")
            key, version, nonce = self.refs[i]
            self.ticket += 1
            self.transition(i, 5, self.ticket, 4)
            try:
                envelope = self.store.get(key, version, self.size + 28)
                require(envelope[:12] == nonce)
                image = bytearray(self.shield.open(self.aad(i, key), envelope))
                require(
                    self.port.call(
                        "open_context_page",
                        len(image),
                        self.size,
                        self.generation,
                        self.port.boot,
                        1,
                        1,
                        not any(image[self.lengths[i] :]),
                    )
                )
                self.allow(grant, 2)
            except BaseException:
                self.transition(i, 7, self.ticket, 3)
                raise
            require(
                self.port.call(
                    83,
                    i,
                    self.generation,
                    self.ticket,
                    grant,
                    self.tenant,
                    int(time.time()),
                    self.lengths[i],
                    payload=image,
                )
            )
            self.images.add(i)

    def read(self, grant, i, offset, count):
        with self.lock:
            self.fault(grant, i)
            self.transition(i, 2, 0, 1)
            try:
                require(
                    self.port.call(
                        "read_context_slice",
                        offset,
                        count,
                        self.lengths[i],
                        self.size,
                        self.generation,
                        self.port.boot,
                    )
                )
                return self.port.call(
                    81,
                    i,
                    self.generation,
                    offset,
                    count,
                    grant,
                    self.tenant,
                    int(time.time()),
                    2,
                    read=count,
                )
            finally:
                self.transition(i, 3, 0, 1)
