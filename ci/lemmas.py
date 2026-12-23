"""Recheck portable AnTT modules without claiming a Rattle compiler verdict."""

from pathlib import Path
import json, os, subprocess, tempfile

r = Path(__file__).resolve().parents[1]
lib = r / "references/rattle/antt/lib"
checker = os.environ.get("ANTT", str(r / ".build/cargo/release/antt"))
with tempfile.TemporaryDirectory() as t:
    p = Path(t)
    (p / "src").mkdir()
    (p / "antt-project.json").write_text(
        json.dumps(
            dict(
                name="audit",
                mounts={"std": str(lib), "native": str(lib / "native")},
                **{"native-extensions": ["nat"]}
            )
        )
    )
    names = []
    for section, modules in [
        ("specs", ["State", "Mmu", "Gate", "Shield", "Split", "Once"]),
        ("proofs", ["Mmu", "Gate", "Shield", "Refinement", "Split", "Once"]),
    ]:
        for module in modules:
            name = section.capitalize() + module
            names.append(name)
            src = (r / "kernel" / section / (module + ".antt")).read_text()
            if section == "specs" and os.environ.get("ROS_MUTANT"):
                target, old, new = os.environ["ROS_MUTANT"].split("|")
                if target == module:
                    assert src.count(old) == 1, old
                    src = src.replace(old, new)
            src = src.replace("Rattle.rattleos_core.specs.", "audit.Specs").replace(
                "Rattle.rattleos_core.crate.proofs.", "audit.Proofs"
            )
            (p / "src" / (name + ".antt")).write_text(src)
    (p / "src/Lib.antt").write_text("".join("pub mod " + name + "\n" for name in names))
    subprocess.run([checker, "check", "--no-cache", "src"], cwd=p, check=True)
