"""Build a release from tracked files and explicitly included proof dependencies."""

import hashlib
import json
import os
import tempfile
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402
from infra import kit, export_guard  # noqa: E402

SHIP = ROOT / ".build/cargo-ship"
LIBRARY = ROOT / "references/rattle"


def checker():
    """AnTT, built apart from the one for development so that it doesn't hold this computer's paths."""
    flags = f"-C strip=symbols --remap-path-prefix={ROOT}=rattleos --remap-path-prefix={Path.home()}=home"
    env = dict(os.environ, CARGO_TARGET_DIR=str(SHIP), MACOSX_DEPLOYMENT_TARGET="13.0", RUSTFLAGS=flags)
    if (ROOT / ".tools/cargo/bin/cargo").is_file():
        env.update(CARGO_HOME=str(ROOT / ".tools/cargo"), RUSTUP_HOME=str(ROOT / ".tools/rustup"))
        env["PATH"] = f"{ROOT}/.tools/cargo/bin:{env['PATH']}"
    manifest = LIBRARY / "antt/Cargo.toml"
    subprocess.run(["cargo", "build", "--release", "--locked", "-p", "antt", "--manifest-path", manifest], env=env, check=True)
    program = SHIP / "release/antt"
    if str(Path.home()).encode() in program.read_bytes():
        sys.exit("The proof checker holds this computer's home folder")
    return program


if not launch.install_prebuilt():
    sys.exit("The prebuilt programs are missing or out of date. Run make prebuilt first.")
files = kit.shipped()
if (ROOT / ".git").exists():
    tracked = set(subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, text=True).split("\0"))
    revision = json.loads((ROOT / "rattle_repo_architecture.json").read_text())["directory_structure"]["references/rattle/"].split("/tree/")[1][:40]
    def library_git(*args):
        return subprocess.check_output(["git", "-C", str(LIBRARY), *args], text=True).strip()
    if library_git("rev-parse", "HEAD") != revision or library_git("status", "--porcelain", "--untracked-files=no"):
        sys.exit("The proof library must match its pinned source revision.")
    library_files = set(library_git("ls-tree", "-r", "-z", "--name-only", "HEAD").split("\0"))
    extras = sorted(name for name in files if name not in tracked and name != launch.CHECKER
                    and not (name.startswith("references/rattle/") and name[len("references/rattle/"):] in library_files))
    if extras:
        sys.exit("Refusing to ship untracked files. Review the candidate in a clean checkout: " + ", ".join(extras[:10]))
else:
    sys.exit("Build the release from a Git checkout.")
files[launch.CHECKER] = checker()
target = ROOT / "dist" / f"RattleOS-{launch.PLATFORM}.zip"
target.parent.mkdir(exist_ok=True)
# Keep the last usable download until the replacement has proved it can run.
with tempfile.TemporaryDirectory(dir=target.parent) as folder:
    candidate = Path(folder) / target.name
    with zipfile.ZipFile(candidate, "w", zipfile.ZIP_DEFLATED) as out:
        for name, path in sorted(files.items()):
            if Path(name).is_absolute() or set(Path(name).parts) & {"..", ".local", ".git", ".tools", ".env"}:
                sys.exit(f"Unexpected release path: {name}")
            if name.startswith(".build/") and name != launch.CHECKER:
                sys.exit(f"Unexpected build output: {name}")
            resolved = path.resolve()
            internal = (name.startswith("references/rattle/") and LIBRARY in resolved.parents
                        and resolved.relative_to(LIBRARY).as_posix() in library_files)
            if (resolved != path and not internal) or ROOT not in resolved.parents or not resolved.is_file():
                sys.exit(f"Unexpected release input: {name}")
            export_guard.archive_entry(out, ROOT, name, resolved)
        out.writestr("RattleOS-Core/" + kit.INVENTORY, json.dumps(sorted(files)))
    with zipfile.ZipFile(candidate) as archive:
        damaged = archive.testzip()
        if damaged:
            sys.exit(f"Unreadable archive entry: {damaged}")
    # unzip preserves the executable bits that Finder and the CLI rely on.
    subprocess.run(["unzip", "-q", str(candidate), "-d", folder], check=True)
    copy = Path(folder) / "RattleOS-Core"
    for name in ("RattleOS.command", "rattleos", launch.CHECKER):
        if not os.access(copy / name, os.X_OK):
            sys.exit(f"Missing executable in download: {name}")
    for limit, price in ((5, 120), (10, 130), (20, 142)):
        check = subprocess.run([sys.executable, "examples/gate/try.py", "--limit", str(limit)],
                               cwd=copy, check=True, text=True, stdout=subprocess.PIPE, timeout=150)
        if not check.stdout.rstrip().endswith(f"Final price read back from the shop: ${price}"):
            sys.exit(f"Unexpected shop result at {limit}%")
    digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
    checksum = candidate.with_suffix(".zip.sha256")
    checksum.write_text(f"{digest}  {target.name}\n")
    candidate.replace(target)
    checksum.replace(target.with_suffix(".zip.sha256"))
print(target, f"{target.stat().st_size / 1e6:.1f} MB, {len(files)} files", digest)
