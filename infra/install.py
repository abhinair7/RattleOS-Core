"""Install a tool from another project, in the exact version that RattleOS was tested with.

locks/ holds a version and a hash for every file. A file with any other hash is refused, so a hijacked release doesn't get in.
Nothing is downloaded until a person turns on what needs it, and no package may run a script while it is installed.
"""

import bz2
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import urllib.request

LOCKS = Path(__file__).resolve().parent / "locks"
RESTIC = "https://github.com/restic/restic/releases/download/v0.20.0/restic_0.20.0_{}.bz2"
HASHES = {
    "darwin_amd64": "21f0070ef2bc6f3da2e33c070628e3e026e5237ba5fcddb1f9e0e8cabdd809d5",
    "darwin_arm64": "0962c515acd9fb6937a658e9d8505200f72a6a0c6a2d334c0290b8002377dfb7",
    "linux_amd64": "0ccd9fa7885074a24603b051e01bf9bd8b5e45d6a1791e9d9887e9e9372107f7",
    "linux_arm64": "1188daded239bccb5952a01d2ad33e77a0d3dc34f9d9fc1e7fdda618d44938ef",
}
# How each tool is installed, and what is started. A person can look each project up on GitHub.
TOOLS = {
    "filesystem": ("npm", "node_modules/@modelcontextprotocol/server-filesystem/dist/index.js", "modelcontextprotocol/servers"),
    "memory": ("npm", "node_modules/@modelcontextprotocol/server-memory/dist/index.js", "modelcontextprotocol/servers"),
    "thinking": ("npm", "node_modules/@modelcontextprotocol/server-sequential-thinking/dist/index.js", "modelcontextprotocol/servers"),
    "git": ("uv", "bin/mcp-server-git", "modelcontextprotocol/servers"),
    "fetch": ("uv", "bin/mcp-server-fetch", "modelcontextprotocol/servers"),
    "grafana": ("uv", "bin/mcp-grafana", "grafana/mcp-grafana"),
    "opcua": ("uv", "bin/python", "FreeOpcUa/opcua-asyncio"),
    "dbos": ("uv", "bin/python", "dbos-inc/dbos-transact-py"),
    "signin": ("uv", "bin/python", "modelcontextprotocol/python-sdk"),
    "tuf": ("uv", "bin/python", "theupdateframework/python-tuf"),
    "restic": ("file", "restic", "restic/restic"),
}
NEEDS = {"npm": "npm", "uv": "uv"}


def system():
    return f"{sys.platform}_{ {'x86_64': 'amd64', 'aarch64': 'arm64'}.get(platform.machine(), platform.machine()) }"


def lock(name):
    """What the installed copy has to match."""
    kind = TOOLS[name][0]
    if kind == "file":
        return HASHES.get(system(), "")
    return hashlib.sha256((LOCKS / (f"{name}/package-lock.json" if kind == "npm" else f"{name}.txt")).read_bytes()).hexdigest()


def program(folder, name):
    return Path(folder) / name / TOOLS[name][1]


def installed(folder, name):
    mark = Path(folder) / name / "installed"
    return mark.is_file() and mark.read_text() == lock(name) and program(folder, name).exists()


def missing(name):
    """The program that has to be there first, if it isn't."""
    needs = NEEDS.get(TOOLS[name][0])
    return needs if needs and not shutil.which(needs) else None


def install(folder, name):
    if installed(folder, name):
        return
    if missing(name):
        raise RuntimeError(f"This needs {missing(name)}, which isn't installed on this computer.")
    kind, place = TOOLS[name][0], Path(folder) / name
    shutil.rmtree(place, ignore_errors=True)  # An older version, or one that was interrupted.
    place.mkdir(mode=0o700, parents=True)
    if kind == "npm":
        for file in ("package.json", "package-lock.json"):
            shutil.copy(LOCKS / name / file, place)
        run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--prefix", str(place)])
    elif kind == "uv":
        run(["uv", "venv", "-q", "--allow-existing", "--python", "3.12", str(place)])
        run(["uv", "pip", "install", "-q", "--python", str(place / "bin/python"), "--require-hashes", "--only-binary", ":all:", "-r", str(LOCKS / f"{name}.txt")])
    else:
        if system() not in HASHES:
            raise RuntimeError(f"{name} isn't available for this computer.")
        with urllib.request.urlopen(RESTIC.format(system()), timeout=60) as answer:
            packed = answer.read(100_000_000)
        if hashlib.sha256(packed).hexdigest() != HASHES[system()]:
            raise RuntimeError(f"The download of {name} isn't the file that was tested, so it was thrown away.")
        program(folder, name).write_bytes(bz2.decompress(packed))
        program(folder, name).chmod(0o700)
    (place / "installed").write_text(lock(name))


def run(words):
    done = subprocess.run(words, capture_output=True, text=True, timeout=600)
    if done.returncode:
        raise RuntimeError((done.stderr.strip().splitlines() or ["No reason given."])[-1][-300:])


if __name__ == "__main__":
    try:
        install(sys.argv[1], sys.argv[2])
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
