"""Build the programs that launch.py ships in prebuilt/, for the computer that runs this.

These are the Rust projection and the GPU probe. They carry NO proof verdict.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402

subprocess.run([sys.executable, "ci/host.py"], cwd=ROOT, check=True)  # Also runs the unit tests.
folder = launch.PREBUILT / launch.PLATFORM
folder.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    source = ROOT / ".build/host"
    rustc = ["rustc", "--edition=2024", "-C", "overflow-checks=yes", "-C", "strip=symbols"]
    # Without these, the program would hold the builder's home folder.
    rustc += [f"--remap-path-prefix={source}=rattleos", f"--remap-path-prefix={Path.home()}=home"]
    library = Path(tmp) / "librattleos_core.rlib"
    subprocess.run(
        [*rustc, "--crate-name", "rattleos_core", "--crate-type=rlib", source / "lib.rs", "-o", library],
        check=True,
    )
    subprocess.run(
        [*rustc, source / "main.rs", "--extern", f"rattleos_core={library}", "-o", folder / "policy-host"],
        check=True,
    )
    env = {**os.environ, "CARGO_TARGET_DIR": str(ROOT / ".build/engine"), "MACOSX_DEPLOYMENT_TARGET": "13.0", "RUSTFLAGS": f"--remap-path-prefix={ROOT}=rattleos --remap-path-prefix={Path.home()}=home"}
    subprocess.run(["cargo", "build", "--release", "--locked", "--manifest-path", "engine/Cargo.toml"], cwd=ROOT, env=env, check=True)
    shutil.copyfile(ROOT / launch.INSTALLED["engine"], folder / "engine")
if sys.platform == "darwin":
    target = launch.PLATFORM.split("-")[1] + "-apple-macos13.0"
    swift = ["swiftc", "-O", "-target", target, "-module-cache-path", ".build/swift-cache", "-file-prefix-map", f"{ROOT}=rattleos"]
    subprocess.run([*swift, "infra/fabric/metal.swift", "-o", folder / "metal"], cwd=ROOT, check=True)
    subprocess.run(["strip", folder / "metal"], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", folder / "metal"], check=True)
    # Only macOS 26 has the speech model. On an older one the program says so.
    subprocess.run([*swift, "-parse-as-library", "infra/voice/hear.swift", "-o", folder / "hear"], cwd=ROOT, check=True)
    subprocess.run(["strip", folder / "hear"], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", folder / "hear"], check=True)
    subprocess.run([*swift, "infra/documents/read.swift", "-o", folder / "read"], cwd=ROOT, check=True)
    subprocess.run(["strip", folder / "read"], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", folder / "read"], check=True)
(folder / "engine").chmod(0o755)
for path in folder.iterdir():
    if str(Path.home()).encode() in path.read_bytes():
        raise RuntimeError(f"{path.name} holds this computer's home folder")

manifest = launch.PREBUILT / "manifest.json"
old = json.loads(manifest.read_text()) if manifest.is_file() else {}
# Programs for other platforms stay only if they are from these same sources.
platforms = old["platforms"] if old.get("sources") == launch.sources_digest() else {}
platforms[launch.PLATFORM] = {path.name: launch.digest(path) for path in sorted(folder.iterdir())}
manifest.write_text(json.dumps({"sources": launch.sources_digest(), "platforms": platforms}, indent=2) + "\n")
print("Prebuilt", launch.PLATFORM, *sorted(platforms[launch.PLATFORM]))
