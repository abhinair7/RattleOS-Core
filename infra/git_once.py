"""Exact, short-lived git_status approval for a single supervised client."""

import hashlib
import os
from pathlib import Path
import time

from .core import canonical, decode, require
from .stdio_gate import Gate


def status_call(repo):
    return {"name": "git_status", "arguments": {"repo_path": str(repo)}}


def issue(folder, client_pid, repo):
    """The supervisor calls this once after matching session, tool and arguments."""
    repo = Path(repo).resolve(strict=True)
    require(client_pid > 1 and repo.is_dir())
    digest = hashlib.sha256(canonical(status_call(repo))).hexdigest()
    grant = dict(client=client_pid, digest=digest, expires=int(time.time()) + 30)
    with (folder / "pending.json").open("xb") as out:
        out.write(canonical(grant))


class GitOnce(Gate):
    """Only instantiated by the private per-session Git proxy."""

    def __init__(self, port, journal, server, approvals, *, folder):
        require(server == "git" and approvals == [])
        super().__init__(port, journal, server, approvals)
        self.folder = folder

    def approved(self, call):
        if call["name"] != "git_status" or call["name"] not in self.tools:
            return False
        try:
            grant = decode((self.folder / "pending.json").read_bytes())
        except FileNotFoundError:
            return False
        digest = hashlib.sha256(canonical(call)).hexdigest()
        if grant["client"] != os.getppid() or grant["digest"] != digest:
            return False
        # The complete request digest is compared above. Opcode 25 uses compact IDs.
        binding = int(digest[:15], 16)
        if (
            self.port.call(
                "approve_call",
                1,
                binding,
                int(grant["digest"][:15], 16),
                1,
                int(time.time()),
                grant["expires"],
            )
            != 1
        ):
            return False
        # A reconnect or simultaneous attempt shares the same exclusive marker.
        # A failed dispatch never refunds this authorization.
        try:
            (self.folder / "spent").touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            return False
        return int(time.time()) < grant["expires"]
