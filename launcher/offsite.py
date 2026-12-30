"""Copies of the records in another place, encrypted before they leave, made with restic (github.com/restic/restic).

RattleOS only ever adds copies there and never deletes one. So the other place can refuse deletions altogether, and then
someone who takes over this computer can't destroy them. A copy counts only after it was fetched back, opened and checked.
"""

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading

from apps import business, clean, store
from infra import install, vault
from .workbench import replace

KINDS = {"folder": "A drive or shared folder", "sftp": "Another computer over SSH", "rest": "A restic server", "s3": "S3 storage"}
FILE = "company.sqlite"
ODD = "not-clean"  # The label of a copy in which something stood out. It is sent all the same, since nothing there is ever replaced.
SNAPSHOT = re.compile(r"[0-9a-f]{64}")
LETTERS = "ABCDEFGHJKMNPQRSTVWXYZ23456789"


def recovery_key():
    """About 147 bits, without letters that look alike, since a person copies it onto paper."""
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(6))


class Offsite:
    def __init__(self, records, tools, vaulted="offsite", known=None):
        """`known` is where the records are when they are on this computer's own disk. The keychain knows them by that."""
        self.records, self.tools = Path(records), Path(tools)
        self.file = self.records.parent / "offsite.json"
        self.name = f"{vaulted}-{hashlib.sha256(str(Path(known or records).resolve()).encode()).hexdigest()[:8]}"
        self.lock, self.busy, self.trouble = threading.Lock(), None, None

    def load(self):
        return json.loads(self.file.read_text()) if self.file.is_file() else None

    def view(self):
        held = self.load()
        return {
            "kinds": KINDS, "needs": install.missing("restic"), "busy": self.busy, "trouble": self.trouble,
            "place": {k: held[k] for k in ("kind", "address", "last", "checked", "size", "same", "adds")} if held else None,
        }

    def address(self, body):
        kind, said = body.get("kind"), str(body.get("address") or "").strip()
        if kind not in KINDS or not said or len(said) > 500 or re.search(r"[\x00-\x1f]", said):
            raise ValueError("Pick where the copies go, and write its address.")
        if kind == "folder":
            path = Path(said).expanduser()
            if not path.is_absolute() or not path.is_dir():
                raise ValueError(f"There is no folder {said}.")
            home = self.records.parent.resolve()
            if home in [path.resolve(), *path.resolve().parents]:
                raise ValueError("Pick a folder outside of Mellobell's own.")
            return kind, str(path.resolve())
        if kind == "sftp":
            if not re.fullmatch(r"(?!-)[\w.@-]+:[^\s]+", said):
                raise ValueError("Write it as user@computer:/folder.")
        elif not re.fullmatch(r"https://[^\s@]+" if kind == "rest" else r"[\w.-]+(:\d+)?/[^\s]+", said):
            raise ValueError("The address has to begin with https:// and hold no password." if kind == "rest" else "Write it as s3.amazonaws.com/bucket/folder.")
        return kind, said

    def run(self, place, words, output=None, seconds=900):
        """restic with its keys in the environment, where other people's programs can't see them, unlike arguments."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("RESTIC_", "AWS_"))}
        env.update(RESTIC_PASSWORD=place["password"], RESTIC_CACHE_DIR=str(self.tools / "restic-cache"))
        env["RESTIC_REPOSITORY"] = ("" if place["kind"] == "folder" else place["kind"] + ":") + (("https://" if place["kind"] == "s3" else "") + place["address"])
        if place.get("user"):
            first, second = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY") if place["kind"] == "s3" else ("RESTIC_REST_USERNAME", "RESTIC_REST_PASSWORD")
            env.update({first: place["user"], second: place["secret"]})
        more = ["-o", "sftp.args=-oBatchMode=yes -oConnectTimeout=15"] if place["kind"] == "sftp" else []
        done = subprocess.run([str(install.program(self.tools, "restic")), *more, *words], env=env, stdin=subprocess.DEVNULL, stdout=output or subprocess.PIPE, stderr=subprocess.PIPE, timeout=seconds)
        if done.returncode:
            said = done.stderr.decode(errors="replace")
            if done.returncode == 12 or "wrong password" in said:
                raise ValueError("The recovery key doesn't open the copies in this place.")
            if done.returncode == 10 or "does not exist" in said and "config" in said:
                raise LookupError("There are no Mellobell copies in this place.")
            lines = [line for line in said.strip().splitlines() if line.strip()] or ["No reason given."]
            raise ValueError(f"The other place didn't take part. {lines[0][-300:]}")
        return b"" if output else done.stdout

    def place(self, held):
        return {**held, "password": vault.get(self.name), "secret": vault.get(self.name + "-secret") if held.get("user") else None}

    def set(self, body):
        """Use a place. A new one gets a recovery key, which is shown this once. One with copies in it needs the key they were made with."""
        kind, address = self.address(body)
        user, secret, given = (str(body.get(k) or "").strip() for k in ("user", "secret", "recovery"))
        if bool(user) != bool(secret):
            raise ValueError("Give both the name and the key, or neither.")
        with self.lock:
            install.install(self.tools, "restic")
            key = given.upper() or recovery_key()
            place = {"kind": kind, "address": address, "user": user, "secret": secret, "password": key}
            try:
                self.run(place, ["cat", "config"], seconds=60)
                fresh = False
            except LookupError:
                if given:
                    raise ValueError("There are no Mellobell copies in this place.") from None
                self.run(place, ["init"], seconds=120)
                fresh = True
            except ValueError as error:
                if not given and "recovery key" in str(error):
                    raise ValueError("This place already holds copies. Enter the recovery key that they were made with.") from None
                raise
            vault.put(self.name, key)
            if secret:
                vault.put(self.name + "-secret", secret)
            same = kind == "folder" and os.stat(address).st_dev == os.stat(self.records.parent).st_dev
            replace(self.file, {"kind": kind, "address": address, "user": user, "adds": body.get("adds") is True, "same": same, "last": None, "checked": None, "size": None})
            self.trouble = None
        return {**self.view(), **({"recovery": key} if fresh else {})}

    def copy(self):
        """Send the newest copy, then fetch it back and open it. Raises when any of that fails."""
        with self.lock:
            held = self.load()
            if not held:
                raise ValueError("Pick a place for the copies first.")
            newest = store.folder(self.records) / (store.backups(self.records) or [{"name": store.backup(self.records).name}])[0]["name"]
            self.busy = "Copying"
            try:
                install.install(self.tools, "restic")
                place = self.place(held)
                with tempfile.TemporaryDirectory(dir=self.records.parent) as folder:
                    same = Path(folder) / FILE
                    shutil.copyfile(newest, same)
                    said = self.run(place, ["backup", "--json", "--tag", "rattleos", *(["--tag", ODD] if newest.name in clean.held(newest.parent).get("odd", {}) else []), "--host", "rattleos", "--time", datetime.fromtimestamp(newest.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"), str(same)])
                    ident = next(json.loads(line)["snapshot_id"] for line in reversed(said.splitlines()) if b"snapshot_id" in line)
                    self.busy = "Checking the copy"
                    back = Path(folder) / "back.sqlite"
                    self.fetch(place, ident, back)
                    if back.read_bytes() != same.read_bytes():
                        raise ValueError("The copy that came back isn't the one that was sent.")
                    size = back.stat().st_size
                now = datetime.now().isoformat(timespec="seconds")
                replace(self.file, {**held, "last": newest.name, "checked": now, "size": size})
                self.trouble = None
            finally:
                self.busy = None
        return self.view()

    def fetch(self, place, ident, target):
        listed = [json.loads(line) for line in self.run(place, ["ls", "--json", ident]).splitlines()]
        path = next((n["path"] for n in listed if n.get("struct_type", n.get("message_type")) == "node" and n.get("name") == FILE), None)
        if not path:
            raise ValueError("That copy holds no company records.")
        with open(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
            self.run(place, ["dump", ident, path], output=out)
        store.verify(target)

    def copies(self):
        held = self.load()
        if not held:
            return []
        rows = json.loads(self.run(self.place(held), ["snapshots", "--json", "--tag", "rattleos"], seconds=60)) or []
        return [{"id": r["id"], "at": r["time"][:19], "odd": ODD in (r.get("tags") or [])} for r in sorted(rows, key=lambda r: r["time"], reverse=True)]

    def back(self, ident):
        """Bring a copy back to this computer and put it in place. What was there before is kept."""
        if not isinstance(ident, str) or not SNAPSHOT.fullmatch(ident):
            raise ValueError("There is no such copy.")
        with self.lock:
            folder = store.folder(self.records)
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            name = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}.sqlite"
            draft = folder / (name + ".part")
            try:
                self.fetch(self.place(self.load()), ident, draft)
                os.replace(draft, folder / name)
            finally:
                draft.unlink(missing_ok=True)
            return business.restore(self.records, name)

    def due(self):
        """After each new copy here. A failure stays on every screen until one works."""
        held, here = self.load(), store.backups(self.records)
        if held and here and held["last"] != here[0]["name"]:
            try:
                self.copy()
            except (OSError, ValueError, LookupError, RuntimeError, StopIteration, subprocess.SubprocessError) as error:
                self.trouble = f"The last copy to the other place failed. {str(error)[-300:]}"

    def forget(self):
        """Stop using the place. The copies there stay, and so does the recovery key in the keychain."""
        with self.lock:
            self.file.unlink(missing_ok=True)
            self.trouble = None
        return self.view()

    def do(self, body=None):
        if not body:
            return self.view()
        work = {"set": lambda: self.set(body), "copy": self.copy, "list": lambda: {"copies": self.copies()}, "restore": lambda: {**self.view(), **self.back(body.get("id"))}, "forget": self.forget}.get(body.get("do"))
        if not work:
            raise ValueError("Unknown action")
        try:
            return work()
        except (LookupError, RuntimeError, StopIteration, subprocess.SubprocessError) as error:
            raise ValueError(str(error)[-300:] or "The other place didn't answer in time.") from None
