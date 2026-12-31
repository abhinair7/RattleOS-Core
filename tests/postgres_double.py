"""A stand-in for a PostgreSQL server, for tests without one: the protocol for real, with SCRAM and TLS, and SQLite underneath.

It knows only the statements that engine/src uses, and refuses all others, so that a new one is noticed. What it can't show is whether
PostgreSQL itself takes a statement. tests/test_servers.py runs the same tests on a real server if RATTLEOS_POSTGRES names its programs.
"""

import base64
from contextlib import closing
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import ssl
import struct
import threading

OIDS = {bool: 16, int: 20, float: 701, str: 25}
ALLOWED = re.compile(r"(SELECT|INSERT INTO|UPDATE|DELETE FROM|CREATE TABLE|ALTER TABLE) ")
SETTINGS = {"fsync": "on", "full_page_writes": "on", "is_superuser": "off"}


class Wrong(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class Double:
    def __init__(self, folder, password="s3cret-word", tls=None, **more):
        self.folder, self.password, self.tls = Path(folder), password, tls
        self.version, self.rounds, self.liar, self.settings = more.get("version", "17.2"), more.get("rounds", 4096), more.get("liar", False), {**SETTINGS, **more.get("settings", {})}
        self.schemas, self.seen, self.opened, self.lock = {"public"}, [], 0, threading.Lock()
        self.owned = {}  # Tables with code of somebody else: 1 for another owner while the administrator reads, 2 for rules on the rows.
        self.strangers = set()  # Schemas that belong to somebody else.
        self.live, self.ages = set(), {}  # How often each schema was dropped, so that an old connection looks again.
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.stopping = threading.Event()
        self.server.settimeout(0.25)
        self.listener = threading.Thread(target=self.wait, daemon=True)
        self.listener.start()

    def wait(self):
        while not self.stopping.is_set():
            try:
                one, _ = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            if self.stopping.is_set():
                one.close()
                return
            threading.Thread(target=self.talk, args=(one,), daemon=True).start()

    def close(self):
        # On Linux a blocked accept can outlive close() in another thread.
        # Wake it now, with a bounded polling fallback on other platforms.
        self.stopping.set()
        try:
            self.server.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.server.close()
        self.listener.join(2)
        self.cut()
        if self.listener.is_alive():
            raise RuntimeError("The test database listener did not stop.")

    def cut(self):
        """Break every connection off, as a restart does."""
        for s in list(self.live):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def file(self, schema):
        return self.folder / f"{schema}.sqlite"

    def talk(self, wire):
        one = Talk(self, wire)
        try:
            one.run()
        except (OSError, EOFError, ssl.SSLError):
            pass
        finally:
            if one.db:
                one.db.close()  # What wasn't finished is taken back.
            one.wire.close()


class Talk:
    def __init__(self, server, wire):
        self.server, self.wire, self.state, self.begun, self.made, self.db = server, wire, b"I", None, [], None
        server.live.add(wire)

    def read(self, n):
        out = b""
        while len(out) < n:
            part = self.wire.recv(n - len(out))
            if not part:
                raise EOFError
            out += part
        return out

    def say(self, kind, body=b""):
        self.wire.sendall(kind + struct.pack("!i", len(body) + 4) + body)

    def fail(self, code, text):
        self.say(b"E", b"SERROR\0VERROR\0C" + code.encode() + b"\0M" + text.encode() + b"\0\0")

    def run(self):
        long, code = struct.unpack("!ii", self.read(8))
        if code == 80877103:  # Asks for TLS.
            if not self.server.tls:
                self.wire.sendall(b"N")
                return
            self.wire.sendall(b"S")
            self.server.live.discard(self.wire)
            self.wire = self.server.tls.wrap_socket(self.wire, server_side=True)
            self.server.live.add(self.wire)
            long, code = struct.unpack("!ii", self.read(8))
        elif self.server.tls:
            return self.fail("28000", "no encryption")
        assert code == 196608, code
        words = self.read(long - 8).split(b"\0")
        self.given = {k.decode(): v.decode() for k, v in zip(words[::2], words[1::2]) if k}
        self.server.opened += 1
        if self.server.password is not None and not self.scram():
            return self.fail("28P01", "password authentication failed")
        self.say(b"R", struct.pack("!i", 0))
        for key, value in (("server_version", self.server.version), ("server_encoding", "UTF8"), ("client_encoding", "UTF8")):
            self.say(b"S", f"{key}\0{value}\0".encode())
        assert self.given["search_path"] == "pg_catalog", "Nothing of a schema counts before it was looked at."
        self.schema, self.looked = None, set()
        self.say(b"K", bytes(8))
        self.say(b"Z", b"I")
        self.serve()

    def scram(self):
        """The server's side of RFC 7677. A liar doesn't know the password and hopes that nobody checks."""
        self.say(b"R", struct.pack("!i", 10) + b"SCRAM-SHA-256\0\0")
        kind, body = self.message()
        assert kind == b"p" and body.startswith(b"SCRAM-SHA-256\0"), body
        first = body[14 + 4:].decode()
        assert first.startswith("n,,"), first
        bare, salt, rounds = first[3:], os.urandom(16), self.server.rounds
        nonce = bare.split("r=")[1] + base64.b64encode(os.urandom(18)).decode()
        said = f"r={nonce},s={base64.b64encode(salt).decode()},i={rounds}"
        self.say(b"R", struct.pack("!i", 11) + said.encode())
        kind, body = self.message()
        plain, proof = body.decode().rsplit(",p=", 1)
        assert plain == f"c=biws,r={nonce}", plain
        salted = hashlib.pbkdf2_hmac("sha256", self.server.password.encode(), salt, rounds)
        sign = lambda key, text: hmac.new(key, text, hashlib.sha256).digest()
        whole, key = f"{bare},{said},{plain}".encode(), sign(salted, b"Client Key")
        fine = base64.b64decode(proof) == bytes(a ^ b for a, b in zip(key, sign(hashlib.sha256(key).digest(), whole)))
        proves = os.urandom(32) if self.server.liar else sign(sign(salted, b"Server Key"), whole)
        if fine or self.server.liar:
            self.say(b"R", struct.pack("!i", 12) + b"v=" + base64.b64encode(proves))
        return fine or self.server.liar

    def message(self):
        kind = self.read(1)
        return kind, self.read(struct.unpack("!i", self.read(4))[0] - 4)

    def serve(self):
        sql, values, shown, bad = "", [], None, False
        while True:
            kind, body = self.message()
            if kind == b"X":
                return
            if kind == b"S":
                self.say(b"Z", self.state)
                bad = False
                continue
            if bad:
                continue
            try:
                if kind == b"P":
                    name, text, count = body.split(b"\0", 2)
                    assert name == b"" and count == b"\0\0", body
                    sql = text.decode()
                    self.server.seen.append(sql)
                    if self.state == b"E" and sql not in ("ROLLBACK", "COMMIT"):
                        raise Wrong("25P02", "current transaction is aborted, commands ignored until end of transaction block")
                    self.say(b"1")
                elif kind == b"B":
                    assert body[:4] == bytes(4), body[:4]
                    (count,), at, values = struct.unpack("!H", body[4:6]), 6, []
                    for _ in range(count):
                        (long,), at = struct.unpack("!i", body[at:at + 4]), at + 4
                        values.append(None if long < 0 else body[at:at + long].decode())
                        at += max(long, 0)
                    assert body[at:] == b"\0\0", body[at:]
                    wants = max((int(n) for n in re.findall(r"\$(\d+)", re.sub(r"""'(?:[^']|'')*'|"(?:[^"]|"")*\"""", "", sql))), default=0)
                    if wants != count:
                        raise Wrong("08P01", f"bind message supplies {count} parameters, but prepared statement requires {wants}")
                    if any("\0" in v for v in values if v is not None):
                        raise Wrong("22021", 'invalid byte sequence for encoding "UTF8": 0x00')
                    shown = None
                    self.say(b"2")
                elif kind == b"D":
                    assert body == b"P\0", body
                    shown = self.do(sql, values)
                    rows = shown[0]
                    if rows is None:
                        self.say(b"n")
                    else:
                        kinds = [next((OIDS[type(r[i])] for r in rows if r[i] is not None), 25) for i in range(len(shown[1]))]
                        self.say(b"T", struct.pack("!H", len(kinds)) + b"".join(n.encode() + b"\0" + struct.pack("!ihihih", 0, 0, k, -1, -1, 0) for n, k in zip(shown[1], kinds)))
                elif kind == b"E":
                    rows, _, did = shown or self.do(sql, values)
                    for row in rows or []:
                        cells = [None if v is None else ("t" if v else "f") if type(v) is bool else repr(v) if type(v) is float else str(v) for v in row]
                        self.say(b"D", struct.pack("!H", len(cells)) + b"".join(struct.pack("!i", -1) if c is None else struct.pack("!i", len(c.encode())) + c.encode() for c in cells))
                    self.say(b"C", did.encode() + b"\0")
                else:
                    raise AssertionError(kind)
            except Wrong as error:
                bad = True
                if self.state == b"T":
                    self.state = b"E"
                self.fail(error.code, str(error))

    # Statements

    def open(self):
        age = self.server.ages.get(self.schema, 0)
        if self.db and self.age != age:
            self.db.close()
            self.db = None
        self.age = age
        if self.db is None:
            if self.schema not in self.server.schemas and self.schema not in self.made:
                raise Wrong("42P01", 'relation "about" does not exist')
            self.db = sqlite3.connect(self.server.file(self.schema), timeout=10, isolation_level=None, check_same_thread=False, detect_types=sqlite3.PARSE_DECLTYPES)
            self.db.execute("PRAGMA journal_mode=WAL")
        return self.db

    def do(self, sql, values):
        """(rows or None, names of columns, what was done)"""
        if sql.startswith("BEGIN"):
            self.state, self.begun, self.made = b"T", False, []
            return None, [], "BEGIN"
        if sql in ("COMMIT", "ROLLBACK"):
            did = "COMMIT" if sql == "COMMIT" and self.state == b"T" else "ROLLBACK"
            if self.begun:
                self.db.execute(did)
            if did == "COMMIT":
                self.server.schemas |= set(self.made)
            else:
                for schema in self.made:
                    self.shut(schema)
            self.state, self.begun, self.made = b"I", None, []
            return None, [], did
        if sql == "LOCK TABLE changes IN EXCLUSIVE MODE":
            assert self.state == b"T" and not self.begun, "A lock comes first in a transaction."
            return self.lite("BEGIN IMMEDIATE", [], "LOCK TABLE", True)
        if sql.startswith("SHOW "):
            return [(self.server.settings[sql[5:]],)], [sql[5:]], "SHOW"
        if "has_database_privilege" in sql:
            return [(1,)], ["int4"], "SELECT 1"
        if self.given.get("default_transaction_read_only") == "on" and (found := self.theirs(sql, values)):
            return found
        if "pg_catalog.pg_namespace" in sql:
            return self.schemata(sql, values)
        found = re.fullmatch(r'SET search_path TO "([a-z0-9_]+)", pg_catalog', sql)
        if found:
            assert found[1] in self.looked, "A schema is looked at first."
            self.schema = found[1]
            return None, [], "SET"
        found = re.fullmatch(r'(CREATE|DROP) SCHEMA "([a-z0-9_]+)"( CASCADE)?', sql)
        if found:
            if found[1] == "DROP":
                self.server.schemas.discard(found[2])
                self.shut(found[2])
            elif found[2] in self.server.schemas:
                raise Wrong("42P06", f'schema "{found[2]}" already exists')
            else:
                self.made.append(found[2])
            return None, [], f"{found[1]} SCHEMA"
        if sql.startswith("CREATE FUNCTION changes_stay() RETURNS trigger LANGUAGE plpgsql AS "):
            return None, [], "CREATE FUNCTION"
        if sql == "CREATE TRIGGER changes_stay BEFORE UPDATE OR DELETE OR TRUNCATE ON changes FOR EACH STATEMENT EXECUTE FUNCTION changes_stay()":
            for what in ("UPDATE", "DELETE"):
                self.lite(f"CREATE TRIGGER stay_{what} BEFORE {what} ON changes BEGIN SELECT RAISE(ABORT, 'The change log can only grow.'); END", [], "")
            return None, [], "CREATE TRIGGER"
        if not ALLOWED.match(sql) or re.search(r"\binstr\(|INTEGER PRIMARY KEY,|\bREAL\b|\?", re.sub(r"""'(?:[^']|'')*'|"(?:[^"]|"")*\"""", "", sql)):
            raise Wrong("42601", f"The stand-in doesn't know this statement: {sql}")
        values = self.typed(sql, values)
        sql = re.sub(r"\$(\d+)", r"?\1", sql).replace("strpos(", "instr(").replace(' COLLATE "C"', "")
        return self.lite(sql, values, sql.split()[0])

    def typed(self, sql, values):
        """Values take the type of their column, as PostgreSQL decides it from the statement."""
        name = r'"((?:[^"]|"")*)"'
        into, one = re.match(rf"INSERT INTO {name}\(id, (.*)\) VALUES\(", sql), re.match(rf"UPDATE {name} SET {name}=\$1", sql)
        if not into and not one:
            return values
        kinds = {r[1]: r[2] for r in self.open().execute(f'PRAGMA table_info("{(into or one)[1]}")')}
        columns = ["id", *re.findall(name, into[2])] if into else [one[2]]
        take = {"BIGINT": int, "DOUBLE PRECISION": float, "BOOLEAN": lambda t: {"1": 1, "0": 0}[t]}
        try:
            return [v if v is None else take.get(kinds[c.replace('""', '"')], str)(v) for c, v in zip(columns, values)] + values[len(columns):]
        except (ValueError, KeyError) as error:
            raise Wrong("22P02", f"invalid input syntax: {error}") from None

    def lite(self, sql, values, did, starts=False):
        db = self.open()
        try:
            if self.state == b"T" and not self.begun:
                self.begun = True
                if not starts:
                    db.execute("BEGIN")
            at = db.execute(sql, values)
            return (at.fetchall(), [d[0] for d in at.description], did) if at.description else (None, [], did)
        except sqlite3.IntegrityError as error:
            raise Wrong("P0001" if "can only grow" in str(error) else "23505", str(error)) from None
        except sqlite3.OperationalError as error:
            raise Wrong("55P03" if "locked" in str(error) else "42P01", str(error)) from None

    def shut(self, schema):
        self.server.ages[schema] = self.server.ages.get(schema, 0) + 1
        if schema == self.schema and self.db:
            self.db.close()
            self.db = None
        for end in ("", "-wal", "-shm"):
            Path(f"{self.server.file(schema)}{end}").unlink(missing_ok=True)

    def theirs(self, sql, values):
        """What a company's own tables answer, for a connection that may only read. They stand in the schema public."""
        self.schema = "public"
        if sql.startswith("SET LOCAL TIME ZONE INTERVAL"):
            return None, [], "SET"
        if not sql.startswith("SELECT "):
            raise Wrong("25006", f"cannot execute {sql.split()[0]} in a read-only transaction")
        if "pg_catalog.pg_attribute" in sql:
            values[1] = values[1].replace('"', '""')
            fast = {r[2] for i in self.open().execute(f'PRAGMA index_list("{values[1]}")').fetchall() for r in self.db.execute(f'PRAGMA index_info("{i[1].replace(chr(34), chr(34) * 2)}")') if r[0] == 0}
            return [(r[1], r[2].lower(), int(r[1] in fast), self.server.owned.get(values[1], 0)) for r in self.db.execute(f'PRAGMA table_info("{values[1]}")')], ["attname", "typname", "fast", "code"], "SELECT"
        if "has_table_privilege" in sql:
            names = [r[0] for r in self.open().execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            return [("public", n, self.db.execute(f'SELECT count(*) FROM "{n.replace(chr(34), chr(34) * 2)}"').fetchone()[0], int(self.server.settings["is_superuser"] == "on"), self.server.owned.get(n, 0)) for n in names], ["nspname", "relname", "rows", "writes", "code"], "SELECT"
        assert ' FROM "public"."' in sql, sql
        return self.lite(re.sub(r"\$(\d+)", r"?\1", sql).replace('"public".', ""), values, "SELECT")

    def schemata(self, sql, values):
        def has(schema, table):
            if schema not in self.server.schemas or not self.server.file(schema).exists():
                return False
            with closing(sqlite3.connect(self.server.file(schema))) as db:
                return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())
        if sql.endswith("strange"):
            self.looked.add(values[0])
            return [(int(values[0] in self.server.strangers),)], ["count"], "SELECT 1"
        if values:
            return [(int(values[0] in self.server.schemas),)], ["count"], "SELECT 1"
        return [(s, int(s not in self.server.strangers)) for s in sorted(self.server.schemas) if has(s, "about") and has(s, "changes")], ["nspname", "mine"], "SELECT"


sqlite3.register_converter("BOOLEAN", lambda b: bool(int(b)))
sqlite3.register_converter("BIGINT", int)
sqlite3.register_converter("DATE", bytes.decode)

if __name__ == "__main__":
    import tempfile
    double = Double(tempfile.mkdtemp())
    print(json.dumps({"port": double.port, "password": double.password}))
    threading.Event().wait()
