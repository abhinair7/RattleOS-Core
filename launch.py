#!/usr/bin/env python3
"""Shared entry point for Claude Code, Finder and the old CLI.

It uses the programs in prebuilt/ when they match this computer and these sources, and otherwise builds them.
"""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PREBUILT = ROOT / "prebuilt"
PLATFORM = sys.platform + "-" + platform.machine().lower()
CHECKER = ".build/cargo/release/antt"  # The gate asks it about every tool call. The download has it.
INSTALLED = {"policy-host": ".build/host/policy-host", "metal": ".build/metal", "engine": ".build/engine/release/rattleos-engine", "hear": ".build/hear", "read": ".build/read", "listen": ".build/listen", "alike": ".build/alike"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources_digest():
    """Changes with anything that the programs are built from, so a stale one is never used."""
    paths = [
        *sorted((ROOT / "kernel").glob("*.rt")),
        *sorted((ROOT / "engine").glob("src/*.rs")),
        ROOT / "engine/src/plan.json",  # Compiled into the engine by plan.rs.
        ROOT / "engine/Cargo.toml",
        ROOT / "engine/Cargo.lock",
        ROOT / "runtime/src/main.rt",
        ROOT / "infra/fabric/metal.swift",
        ROOT / "infra/voice/hear.swift",
        ROOT / "infra/documents/read.swift",
        ROOT / "infra/documents/listen.swift",
        ROOT / "infra/words/alike.swift",
        ROOT / "ci/host.py",
        ROOT / "ci/prebuilt.py",
        ROOT / "rust-toolchain.toml",
    ]
    lines = [f"{path.relative_to(ROOT).as_posix()} {digest(path)}" for path in paths]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def install_prebuilt():
    """Whether the prebuilt programs fit, in which case they are now in .build/."""
    try:
        manifest = json.loads((PREBUILT / "manifest.json").read_text())
        programs = manifest["platforms"][PLATFORM]
        if manifest["sources"] != sources_digest():
            return False
        required = set(INSTALLED) if PLATFORM.startswith("darwin-") else {"policy-host", "engine"}
        if not isinstance(programs, dict) or not required <= programs.keys() <= INSTALLED.keys():
            return False
        for name, expected in programs.items():
            if digest(PREBUILT / PLATFORM / name) != expected:
                return False
    except (OSError, ValueError, KeyError, TypeError):
        return False
    for name, expected in programs.items():
        target = ROOT / INSTALLED[name]
        if target.is_file() and digest(target) == expected:
            continue
        # A running copy keeps its old file, because this replaces the name and not the contents.
        target.parent.mkdir(parents=True, exist_ok=True)
        fresh = target.with_name(f"{target.name}.{os.getpid()}")
        shutil.copyfile(PREBUILT / PLATFORM / name, fresh)
        fresh.chmod(0o755)
        os.replace(fresh, target)
    return True


def has_rust():
    return (ROOT / ".tools/cargo/bin/cargo").exists() or shutil.which("cargo")


def main():
    args = sys.argv[1:]
    # Resolve relative setup roots before switching to the Core package directory.
    for i, arg in enumerate(args):
        if arg == "--home" and i + 1 < len(args):
            args[i + 1] = str(Path(args[i + 1]).expanduser().resolve())
        elif arg.startswith("--home="):
            args[i] = "--home=" + str(Path(arg[7:]).expanduser().resolve())
    os.chdir(ROOT)
    if not any(x in args for x in ("--review", "-h", "--help")):
        targets = []
        if not install_prebuilt():
            targets += ["host", "engine"]
            if sys.platform == "darwin":
                targets.append("metal")
        if any(x.split("=")[0] == "--preview-cloud" for x in args):
            targets.append("models")
        if not (ROOT / CHECKER).is_file() and has_rust():
            targets += ["refs", "models"]
        # What was built and tested here from exactly these sources isn't built again at every start.
        made, now = ROOT / ".build/made", sources_digest()
        if targets and made.is_file() and made.read_text() == now and all((ROOT / INSTALLED[n]).is_file() for n in ("policy-host", "engine")):
            targets = [t for t in targets if t not in ("host", "engine", "metal")]
        if targets and not has_rust():
            sys.exit(
                f"There is no prebuilt Mellobell for this computer ({PLATFORM}) and these sources, "
                "and building it needs Rust. Install Rust from https://rustup.rs, then run this again."
            )
        if targets:
            subprocess.run(["make", *targets], check=True, stdout=sys.stderr)  # An app window reads the link from the usual output.
            made.write_text(now)
    os.execv(
        sys.executable, [sys.executable, "-m", "launcher", "--host-projection", *args]
    )


if __name__ == "__main__":
    main()
