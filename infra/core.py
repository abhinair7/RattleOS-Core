"""One authenticated supervisor owns a private process and journal per tenant."""

import json, os, pathlib, secrets, selectors, sqlite3, struct, subprocess, time
import threading
from contextlib import contextmanager

BASE = pathlib.Path(__file__).resolve().parent
OPS = json.loads((BASE / "operations.json").read_text())
HEADER = struct.Struct("<IHH16sQI4x")
MAX = 2**64 - 1
MAGIC = 0x31534F52


def require(predicate, what="policy denied"):
    if not predicate:
        raise PermissionError(what)


def canonical(value):
    return json.dumps(
        value, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()


def decode(raw, limit=65536, fractions=False):
    require(0 < len(raw) <= limit)

    def unique(items):
        require(len(items) == len(dict(items)), "duplicate key")
        return dict(items)

    def reject(_):
        raise ValueError("unsupported JSON scalar")

    def fraction(text):
        number = float(text)
        return number if abs(number) < 2**53 else reject(text)

    value = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=reject,
        parse_float=fraction if fractions else reject,
    )

    def bounded(v, level):
        require(level <= 16)
        if isinstance(v, dict):
            require(len(v) <= 128)
            for k, x in v.items():
                require(len(k.encode()) <= 256)
                bounded(x, level + 1)
        elif isinstance(v, list):
            require(len(v) <= 1024)
            for x in v:
                bounded(x, level + 1)
        elif type(v) is int:
            require(-(2**53) < v < 2**53)
        elif isinstance(v, str):
            require(len(v.encode()) <= limit)

    bounded(value, 0)
    return value


class Port:
    def __init__(self, binary, boot, balance):
        self.lock = threading.RLock()
        self.boot, self.seq = boot, 0
        self.p = subprocess.Popen(
            [str(pathlib.Path(binary).resolve(strict=True))],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            bufsize=0,
            env={},
            close_fds=True,
        )
        os.set_blocking(self.p.stdin.fileno(), False)
        try:
            require(self.call(64, boot, balance) == 1)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()

    def call(self, name, *args, payload=b"", read=None):
        if isinstance(name, str):
            op = OPS[name]
            require(len(args) == len(op["args"]), "wrong arity")
            name = op["opcode"]
        require(
            len(args) <= 8
            and all(type(a) in (bool, int) and 0 <= a <= MAX for a in args)
        )
        require((not payload or name in (80, 83)) and len(payload) <= 67108864)
        require(read is None or (name == 81 and 0 <= read <= 67108864))
        with self.lock:
            self.seq += 1
            corr = self.seq.to_bytes(16, "little")
            wire = HEADER.pack(
                MAGIC, 1, 1, corr, self.boot, 72 + len(payload)
            ) + struct.pack("<9Q", name, *args, *([0] * (8 - len(args))))
            try:
                until = time.monotonic() + 15
                with selectors.DefaultSelector() as writable:
                    writable.register(self.p.stdin, selectors.EVENT_WRITE)
                    for block in (wire, payload):
                        remaining = memoryview(block)
                        while remaining:
                            require(
                                writable.select(max(0, until - time.monotonic())),
                                "kernel write timeout",
                            )
                            count = self.p.stdin.write(remaining[:65536])
                            require(count)
                            remaining = remaining[count:]
                reply = bytearray()
                with selectors.DefaultSelector() as poll:
                    poll.register(self.p.stdout, selectors.EVENT_READ)
                    expected = 48
                    while len(reply) < expected:
                        require(
                            poll.select(max(0, until - time.monotonic())),
                            "kernel timeout",
                        )
                        part = os.read(
                            self.p.stdout.fileno(), min(65536, expected - len(reply))
                        )
                        require(part, "kernel disconnected")
                        reply.extend(part)
                        if (
                            len(reply) == 48
                            and read is not None
                            and struct.unpack_from("<Q", reply, 40)[0] == 1
                        ):
                            expected = 48 + read
                require(
                    reply[:40]
                    == HEADER.pack(MAGIC, 1, 4, corr, self.boot, expected - 40),
                    "correlation mismatch",
                )
                status = struct.unpack_from("<Q", reply, 40)[0]
            except BaseException:
                self.close()
                raise
            if read is None:
                return status
            require(status == 1 and len(reply) == 48 + read)
            return bytes(reply[48:])


class Journal:
    """Local crash consistency. A disk snapshot is not an anti-rollback authority."""

    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.executescript(
            """
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS intents(id TEXT PRIMARY KEY, kind TEXT NOT NULL,
            phase INTEGER NOT NULL, hold INTEGER NOT NULL CHECK(hold>=0), charge INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY, id TEXT, kind TEXT, phase INTEGER);
        CREATE TABLE IF NOT EXISTS counters(domain TEXT PRIMARY KEY,value INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS heads(id TEXT PRIMARY KEY,epoch INTEGER,head INTEGER,digest TEXT);
        """
        )

    @contextmanager
    def txn(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
                self.db.execute("COMMIT")
            except BaseException:
                if self.db.in_transaction:
                    self.db.rollback()
                raise

    def increment(self, domain):
        with self.txn() as db:
            db.execute(
                "INSERT INTO counters VALUES(?,1) ON CONFLICT(domain) DO UPDATE SET value=value+1",
                (domain,),
            )
            value = db.execute(
                "SELECT value FROM counters WHERE domain=?", (domain,)
            ).fetchone()[0]
            require(type(value) is int and 0 < value < 2**63)
            return value

    def reserve(self, kind, cost, budget):
        require(0 <= cost <= budget < 2**63)
        uid = secrets.token_hex(16)
        with self.txn() as db:
            used = db.execute(
                "SELECT coalesce(sum(hold+charge),0) FROM intents"
            ).fetchone()[0]
            require(cost <= budget - used, "insufficient funds")
            db.execute("INSERT INTO intents VALUES(?,?,1,?,0)", (uid, kind, cost))
            db.execute("INSERT INTO audit(id,kind,phase) VALUES(?,?,1)", (uid, kind))
        return uid

    def transition(self, uid, old, new, charge=None):
        with self.txn() as db:
            row = db.execute(
                "SELECT kind,phase,hold FROM intents WHERE id=?", (uid,)
            ).fetchone()
            require(row and row[1] == old, "stale intent")
            kind, _, held = row
            require(
                (old, new)
                in {
                    (1, 2),
                    (1, 4),
                    (2, 3),
                    (2, 4),
                    (2, 5),
                    (2, 6),
                    (5, 3),
                    (6, 3),
                    (6, 4),
                }
            )
            if charge is None:
                require(not held or new in (2, 5, 6))
            else:
                require(
                    0 <= charge <= held
                    and (new == 3 or (old == 1 and new == 4 and charge == 0))
                )
                held = 0
            db.execute(
                "UPDATE intents SET phase=?,hold=?,charge=? WHERE id=?",
                (new, held, charge or 0, uid),
            )
            db.execute(
                "INSERT INTO audit(id,kind,phase) VALUES(?,?,?)", (uid, kind, new)
            )

    def recover(self):
        with self.txn() as db:
            db.execute("UPDATE intents SET phase=4,hold=0 WHERE phase=1")
            db.execute(
                "UPDATE intents SET phase=CASE WHEN kind='mcp' THEN 6 ELSE 5 END WHERE phase=2"
            )
            db.execute("INSERT INTO audit(id,kind,phase) VALUES('boot','recovery',1)")
            return db.execute(
                "SELECT coalesce(sum(charge+hold),0) FROM intents"
            ).fetchone()[0]
