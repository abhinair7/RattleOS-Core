"""Fenced checkpoint ownership for workers behind a single durable broker."""

from ..core import canonical, decode, require
from ..shield import verify
import hashlib, secrets, time


class Workload:
    def __init__(self, port, journal, store, token, name, authority):
        self.port, self.journal, self.store, self.token, self.name, self.authority = (
            port,
            journal,
            store,
            token,
            name,
            authority,
        )
        with journal.txn() as db:
            db.execute("INSERT OR IGNORE INTO heads VALUES(?,1,0,'')", (name,))

    def head(self):
        with self.journal.txn() as db:
            return db.execute(
                "SELECT epoch,head,digest FROM heads WHERE id=?", (self.name,)
            ).fetchone()

    def checkpoint(self, epoch, layout, cursor, refs, sampler):
        previous = self.head()
        require(epoch == previous[0])
        require(
            all(
                isinstance(r, dict) and set(r) == {"object", "version", "nonce", "page"}
                for r in refs
            )
        )
        generation = self.port.call(
            "checkpoint_workload",
            epoch,
            previous[0],
            previous[1],
            len(refs),
            len(refs),
            1,
        )
        require(generation)
        name = secrets.token_hex(32)
        aad = canonical(
            [
                "RattleOS.Checkpoint.v1",
                self.name,
                epoch,
                generation,
                name,
                self.token.key_id,
            ]
        )
        body = canonical(
            {"layout": layout, "cursor": cursor, "pages": refs, "sampler": sampler}
        )
        require(len(body) < 1048576)
        sealed = self.token.seal(aad, body.ljust(1048576, b"\x00"))
        version = self.store.put(name, sealed)
        digest = hashlib.sha256(sealed).hexdigest()
        with self.journal.txn() as db:
            require(
                db.execute(
                    "UPDATE heads SET head=?,digest=? WHERE id=? AND epoch=? AND head=? AND digest=?",
                    (generation, digest, self.name, *previous),
                ).rowcount
                == 1
            )
        return name, version, epoch, generation

    def migrate(self, receipt, layout, appraisal, signature):
        name, version, epoch, generation = receipt
        old, head, digest = self.head()
        require(old == epoch and generation == head)
        require(
            verify(
                self.port,
                self.authority,
                b"RattleOS.Migrate.v1\x00" + canonical(appraisal),
                signature,
            )
        )
        require(
            appraisal["source_fenced"] is True
            and appraisal["destination_active"] is True
            and appraisal["effects_reconciled"] is True
        )
        require(
            appraisal["workload"] == self.name
            and appraisal["epoch"] == epoch
            and appraisal["digest"] == digest
        )
        require(
            appraisal["destination"] == self.port.boot
            and time.time() < appraisal["expires"]
        )
        sealed = self.store.get(name, version, 1048576 + 28)
        require(hashlib.sha256(sealed).hexdigest() == digest)
        aad = canonical(
            [
                "RattleOS.Checkpoint.v1",
                self.name,
                epoch,
                generation,
                name,
                self.token.key_id,
            ]
        )
        state = decode(self.token.open(aad, sealed).rstrip(b"\x00"), 1048576)
        require(state["layout"] == layout and state["cursor"] == appraisal["cursor"])
        new = self.port.call("migrate_workload", old, epoch, 1, 1, 1, generation, head)
        require(new and time.time() < appraisal["expires"])
        with self.journal.txn() as db:
            require(
                not db.execute(
                    "SELECT 1 FROM intents WHERE phase IN (1,2,5,6)"
                ).fetchone()
            )
            require(
                db.execute(
                    "UPDATE heads SET epoch=? WHERE id=? AND epoch=? AND head=? AND digest=?",
                    (new, self.name, old, head, digest),
                ).rowcount
                == 1
            )
        return new, state
