"""Compile the shared Rust subset of the Rattle sources for native differential tests.
This deliberately supplies NO proof verdict. It cannot be used for a release.
"""

from pathlib import Path
import re, subprocess

root = Path(__file__).resolve().parents[1]
out = root / ".build" / "host"
out.mkdir(parents=True, exist_ok=True)


def project(text):
    text = re.sub(
        r"^\s*(?:#!\[targets.*|#!\[dialect.*|#\[total\]|ghost \{.*|(?:requires|ensures) \{.*)$",
        "",
        text,
        flags=re.M,
    )
    return text.replace("#[derive(Drop)]", "")


for f in (root / "kernel").glob("*.rt"):
    (out / (f.stem + ".rs")).write_text(project(f.read_text()))
main = project((root / "runtime/src/main.rt").read_text())
main = main.replace("io::write_all(1, ", "raw_write(")
main += "\nfn raw_write(b:&[u8])->io::Result<()>{use std::io::Write;let mut out=io::stdout().lock();out.write_all(b)?;out.flush()}\n"
(out / "main.rs").write_text(main)


def run(*cmd):
    subprocess.run(cmd, cwd=out, check=True)


opts = ["rustc", "--edition=2024", "-C", "overflow-checks=yes"]
run(*opts, "--test", "lib.rs", "-o", "unit")
run("./unit")
run(*opts, "--crate-name", "rattleos_core", "--crate-type=rlib", "lib.rs")
run(
    *opts,
    "main.rs",
    "--extern",
    "rattleos_core=librattleos_core.rlib",
    "-o",
    "policy-host"
)
