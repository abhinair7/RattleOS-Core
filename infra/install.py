"""Install a tool from another project, in the exact version that Rattle OS was tested with.

locks/ holds a version and a hash for every file. A file with any other hash is refused, so a hijacked release doesn't get in.
Nothing is downloaded until a person turns on what needs it, and no package may run a script while it is installed.
"""

import bz2
import hashlib
import io
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
from urllib.parse import urlsplit
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infra import fence  # noqa: E402

LOCKS = Path(__file__).resolve().parent / "locks"
KIT = Path(__file__).resolve().parents[1] / ".build/kit"  # Packages that came on a stick. See infra/kit.py.
RESTIC = "https://github.com/restic/restic/releases/download/v0.20.0/restic_0.20.0_{}.bz2"
HASHES = {
    "darwin_amd64": "21f0070ef2bc6f3da2e33c070628e3e026e5237ba5fcddb1f9e0e8cabdd809d5",
    "darwin_arm64": "0962c515acd9fb6937a658e9d8505200f72a6a0c6a2d334c0290b8002377dfb7",
    "linux_amd64": "0ccd9fa7885074a24603b051e01bf9bd8b5e45d6a1791e9d9887e9e9372107f7",
    "linux_arm64": "1188daded239bccb5952a01d2ad33e77a0d3dc34f9d9fc1e7fdda618d44938ef",
}
# Node runs the tools that come from npm. A kit takes it along, since the other computer may have none.
NODE = "https://nodejs.org/dist/v26.15.1/node-v26.15.1-{}.tar.gz"
NODES = {
    "darwin_arm64": ("darwin-arm64", "61736b6519adcc3142aba5a7cffe0763cd750f96b58a27ea4c95f109d9fe6515"),
    "darwin_amd64": ("darwin-x64", "e03baed9ebdf74d98987bff133984d3546458ace517fe6669c6e995ff0c61a32"),
    "linux_arm64": ("linux-arm64", "445cbe20f8dd106dabd470c81bcb0f7758684dac81dc2b68dffcb8af6de927b5"),
    "linux_amd64": ("linux-x64", "1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd"),
}
# uv brings the tools that are written in Python. Few people have it, so it comes along.
UV = "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-{}.tar.gz"
UVS = {
    "darwin_arm64": ("aarch64-apple-darwin", "9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1"),
    "darwin_amd64": ("x86_64-apple-darwin", "07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45"),
    "linux_arm64": ("aarch64-unknown-linux-gnu", "8c02faed8eca1fba99194a9ee56c4795ff78d894bb28559cc2898257d7a88fef"),
    "linux_amd64": ("x86_64-unknown-linux-gnu", "5ef099434875a9c9178db4c6d058b829f9b0619aaf9258ee38dec848acc216b9"),
}
OWN = KIT.parent / "uv"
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
    "models": ("uv", "bin/python", "huggingface/transformers"),
    "restic": ("file", "restic", "restic/restic"),
}
NEEDS = {"npm": "npm", "uv": "uv"}
CARRIED = sorted(set(TOOLS) - {"models"})  # What a kit takes along. The specialists would need their models too.


def system():
    return f"{sys.platform}_{ {'x86_64': 'amd64', 'aarch64': 'arm64'}.get(platform.machine(), platform.machine()) }"


# On ARM Linux the Mac's list holds, except for PyTorch: the usual build there brings NVIDIA's libraries, several GB that are of no use without their graphics chip.
TORCH = "torch @ https://download-r2.pytorch.org/whl/cpu/torch-2.16.0%2Bcpu-cp312-cp312-manylinux_2_28_aarch64.whl --hash=sha256:674cea895e38e9fe44baeb95554083576266e5a3aaa8edf67d2b1d89439dc03e\n"


def wanted(name):
    """The list of packages as it holds on this computer."""
    text = (LOCKS / f"{name}.txt").read_text()
    return re.sub(r"(?m)^torch==.*\n(?: .*\n)*", TORCH, text) if name == "models" and system() == "linux_arm64" else text


def lock(name):
    """What the installed copy has to match."""
    kind = TOOLS[name][0]
    if kind == "file":
        return HASHES.get(system(), "")
    return hashlib.sha256((LOCKS / f"{name}/package-lock.json").read_bytes() if kind == "npm" else wanted(name).encode()).hexdigest()


def program(folder, name):
    return Path(folder) / name / TOOLS[name][1]


def installed(folder, name):
    mark = Path(folder) / name / "installed"
    return mark.is_file() and mark.read_text() == lock(name) and program(folder, name).exists()


def found(name):
    """A program that others need: node, npm or uv, from this computer or from a kit."""
    kept = KIT / ("bin" if name == "uv" else "node/bin") / name
    return shutil.which(name) or next((str(p) for p in (kept, OWN / name) if p.is_file()), None)


def missing(name):
    """The program that has to be there first, if it isn't."""
    needs = NEEDS.get(TOOLS[name][0])
    return needs if needs and not found(needs) and (needs != "uv" or system() not in UVS) else None


def fetched(name, address, digest):
    with fence.way(urlsplit(address).hostname, "githubusercontent.com"), urllib.request.urlopen(address, timeout=60) as answer:  # GitHub keeps its files there.
        raw = answer.read(200_000_000)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise RuntimeError(f"The download of {name} isn't the file that was tested, so it was thrown away.")
    return raw


def bring_node(store):
    """Unpack Node into a kit, without the folder that its archive puts around everything."""
    if system() not in NODES or (store / "node").is_dir():
        return
    archive = store / "node.tar.gz"
    archive.parent.mkdir(parents=True, exist_ok=True)
    name, digest = NODES[system()]
    archive.write_bytes(fetched("Node", NODE.format(name), digest))
    with tarfile.open(archive) as box:
        box.extractall(store)
    archive.unlink()
    next(store.glob("node-v*")).rename(store / "node")


def bring_uv():
    name, digest = UVS[system()]
    with tarfile.open(fileobj=io.BytesIO(fetched("uv", UV.format(name), digest))) as box:
        raw = box.extractfile(f"uv-{name}/uv").read()
    OWN.mkdir(parents=True, exist_ok=True)
    (OWN / "uv.part").write_bytes(raw)
    (OWN / "uv.part").chmod(0o700)
    (OWN / "uv.part").rename(OWN / "uv")


def install(folder, name, store=None):
    """`store` keeps the packages that are downloaded, for a kit. Without it, a kit that was taken in is used, and then nothing is downloaded."""
    if installed(folder, name):
        return
    away = not store and KIT.is_dir() and name in CARRIED
    store = store or (KIT if away else None)
    if missing(name):
        raise RuntimeError(f"This needs {missing(name)}, which isn't installed on this computer.")
    kind, place = TOOLS[name][0], Path(folder) / name
    shutil.rmtree(place, ignore_errors=True)  # An older version, or one that was interrupted.
    place.mkdir(mode=0o700, parents=True)
    if kind == "npm":
        for file in ("package.json", "package-lock.json"):
            shutil.copy(LOCKS / name / file, place)
        npm = found("npm")
        env = {**os.environ, "PATH": f"{Path(npm).parent}{os.pathsep}{os.environ.get('PATH', '')}"}  # npm starts the node beside it.
        run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--prefix", str(place), *(["--cache", str(store / "npm")] if store else []), *(["--offline"] if away else [])], env)
    elif kind == "uv":
        if not found("uv") and not away:
            bring_uv()
        uv = found("uv")
        env = {**os.environ, **({"UV_CACHE_DIR": str(store / "uv"), "UV_PYTHON_INSTALL_DIR": str(store / "python"), "UV_PYTHON_PREFERENCE": os.environ.get("UV_PYTHON_PREFERENCE", "only-managed"), "UV_LINK_MODE": "copy"} if store else {}), **({"UV_OFFLINE": "1"} if away else {})}
        run([uv, "venv", "-q", "--allow-existing", "--python", "3.12", str(place)], env)
        listed = LOCKS / f"{name}.txt"
        if (text := wanted(name)) != listed.read_text():
            listed = place / "wanted.txt"
            listed.write_text(text)
        run([uv, "pip", "install", "-q", "--python", str(place / "bin/python"), "--require-hashes", "--only-binary", ":all:", *(["--compile-bytecode"] if name == "models" else []), "-r", str(listed)], env)  # Its cell can't write, so what makes it start fast is made here.
    else:
        if system() not in HASHES:
            raise RuntimeError(f"{name} isn't available for this computer.")
        kept = store / f"restic-{system()}.bz2" if store else None
        if kept and kept.is_file():
            packed = kept.read_bytes()
        elif away:
            raise RuntimeError(f"{name} isn't in the kit that was brought to this computer.")
        else:
            packed = fetched(name, RESTIC.format(system()), HASHES[system()])
        if hashlib.sha256(packed).hexdigest() != HASHES[system()]:
            raise RuntimeError(f"The download of {name} isn't the file that was tested, so it was thrown away.")
        if kept and not kept.is_file():
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_bytes(packed)
        program(folder, name).write_bytes(bz2.decompress(packed))
        program(folder, name).chmod(0o700)
    (place / "installed").write_text(lock(name))


def run(words, env=None):
    done = subprocess.run(words, env=env, capture_output=True, text=True, timeout=600)
    if done.returncode:
        said = [line.removeprefix("npm error").strip() for line in done.stderr.splitlines()]
        said = [line for line in said if line and not line.startswith(("code ", "syscall ", "errno "))]
        # npm says first what went wrong, and then a page of advice. The others say it last.
        raise RuntimeError(said[0 if Path(words[0]).name == "npm" else -1][:300] if said else "It gave no reason.")


if __name__ == "__main__":
    try:
        install(sys.argv[1], sys.argv[2])
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
