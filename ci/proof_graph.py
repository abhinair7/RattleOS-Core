"""Audit Bazel's planned proof actions. This is not a compiler verdict."""

from pathlib import Path
import json
import sys


def audit(graph):
    labels = {t["id"]: t["label"] for t in graph["targets"]}
    core, runtime = "//kernel:rattleos_core", "//runtime:rattleos_runtime"
    harnesses = {"//kernel:core_test_harness", "//kernel:core_test_io_harness"}
    required = {core, runtime, core + ".tests", runtime + ".tests"} | harnesses
    verdicts = {runtime} | harnesses
    proofs = {}
    specs = set()
    exclusions = set()
    for action in graph["actions"]:
        mnemonic, label = action["mnemonic"], labels[action["targetId"]]
        args = action.get("arguments", [])
        if mnemonic.startswith("RattleTake"):
            raise ValueError("Prechecked release action " + label)
        if not label.startswith(("//kernel:", "//runtime:")):
            for i, arg in enumerate(args):
                if arg == "--unproved-module":
                    exclusions.add((label.removesuffix(".tests"), args[i + 1]))
            continue
        for arg in args:
            if arg.startswith(("--unproved", "--axiom", "--allow-holes", "--skip")):
                raise ValueError(f"{label} disallowed option {arg}")
        paths = {arg.split("=", 1)[-1] for arg in args if arg.endswith(".antt")}
        if mnemonic == "RattleTheorem":
            required.discard(label)
            proofs.setdefault(label, set()).update(paths)
        elif mnemonic == "RattleVerdict":
            verdicts.discard(label)
        elif mnemonic == "RattleContracts":
            specs.update(paths)
    if required or verdicts:
        raise ValueError(f"Missing theorems {required} or verdicts {verdicts}")
    for label, folder in [(core, "kernel"), (runtime, "runtime")]:
        for path in Path(folder).glob("proofs/*.antt"):
            if str(path) not in proofs[label]:
                raise ValueError(f"Proof missing from {label} action {path}")
        for path in Path(folder).glob("specs/*.antt"):
            if str(path) not in specs:
                raise ValueError(f"Specification missing from contracts {path}")
    for label, module in sorted(exclusions):
        print("Upstream module excluded from library theorem", label, module)
    print("Project proof inputs and verdict actions present. Graph analysis only.")


if __name__ == "__main__":
    audit(json.loads(Path(sys.argv[1]).read_text()))
