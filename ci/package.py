"""Zip what a user downloads: every file that Git doesn't ignore, the prebuilt programs and the proof checker."""

import os
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402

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
listed = subprocess.run(
    ["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, check=True, capture_output=True, text=True
).stdout.splitlines()
files = {name: ROOT / name for name in listed if (ROOT / name).is_file()}
files[launch.CHECKER] = checker()
# The part of AnTT's library that a decision needs, with its license.
parts = [LIBRARY / "LICENSE", LIBRARY / "NOTICE", LIBRARY / "antt/lib/antt-project.json"]
parts += [p for folder in ("src", "native") for p in (LIBRARY / "antt/lib" / folder).rglob("*") if p.is_file()]
files.update({p.relative_to(ROOT).as_posix(): p for p in parts})
target = ROOT / "dist" / f"RattleOS-{launch.PLATFORM}.zip"
target.parent.mkdir(exist_ok=True)
target.unlink(missing_ok=True)
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
    for name, path in sorted(files.items()):
        out.write(path, f"{ROOT.name}/{name}")
print(target, f"{target.stat().st_size / 1e6:.1f} MB, {len(files)} files")
