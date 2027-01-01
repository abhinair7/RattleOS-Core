"""The quantum layer: build quantum/circuit.rt, run the experiment, and check the proofs about its gates.

The Rattle compiler runs only on x86-64 Linux. quantum/circuit.rt is in Rattle's Rust dialect, so here rustc builds it, with the one
line that names the dialect left out. That is a run and not a proof: Rattle hasn't checked the file yet.
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ANTT = ROOT / ".build/cargo/release/antt"
DIALECT = "#![dialect(Rust)]\n"


def run(folder):
    """{(task, model): (mean, worst, best)} of the parts of unseen points that came out right."""
    source = (ROOT / "quantum/circuit.rt").read_text()
    if not source.startswith(DIALECT):
        raise SystemExit("quantum/circuit.rt doesn't say which dialect it is in.")
    plain = Path(folder) / "circuit.rs"
    plain.write_text(source[len(DIALECT):])
    subprocess.run(["rustc", "-O", "--edition", "2021", str(plain), "-o", str(plain.with_suffix(""))], check=True)
    said = subprocess.run([str(plain.with_suffix(""))], capture_output=True, text=True, check=True).stdout
    return {(task, model): tuple(map(float, parts)) for task, model, *parts in (line.split() for line in said.splitlines())}


def prove(source, checker=ANTT):
    """Whether Rattle's proof checker admits everything in this text."""
    library = ROOT / "references/rattle/antt/lib"
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder)
        (project / "src").mkdir()
        (project / "antt-project.json").write_text(json.dumps(
            {"name": "quantum", "mounts": {"std": str(library), "native": str(library / "native")}, "native-extensions": ["nat"]}))
        (project / "src/Circuit.antt").write_text(source)
        (project / "src/Lib.antt").write_text("pub mod Circuit\n")
        return subprocess.run([str(checker), "check", "--no-cache", "src"], cwd=project, capture_output=True).returncode == 0


def main():
    if not shutil.which("rustc"):
        raise SystemExit("This needs rustc.")
    with tempfile.TemporaryDirectory() as folder:
        table = run(folder)
    print(f"{'task':8}{'model':12}{'mean':>7}{'worst':>7}{'best':>7}   right on points it never saw, 5 seeds")
    for (task, model), (mean, low, high) in table.items():
        print(f"{task:8}{model:12}{mean:7.1%}{low:7.1%}{high:7.1%}")
    if ANTT.is_file():
        print("Gate proofs: " + ("admitted." if prove((ROOT / "quantum/Circuit.antt").read_text()) else "REFUSED."))
    else:
        print("Gate proofs: not checked, since the proof checker isn't built here (`make refs antt`).")


if __name__ == "__main__":
    sys.exit(main())
