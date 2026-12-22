import json, re
from pathlib import Path

a = json.loads(Path("rattle_repo_architecture.json").read_text())
c = json.loads(Path("rattle_contract_spec.json").read_text())
entries = {row["function"]: row for row in a["contracts"]}
assert len(entries) == len(a["contracts"]) == 48
names = set()
for sub in c["subsystems"]:
    for entry in sub["functions"]:
        name = entry["name"]
        assert name not in names
        names.add(name)
        plan = entries[name]
        assert all(
            plan[k] == entry[k] for k in ("requires", "ensures", "hazard_prevented")
        )
        source = Path(plan["file"]).read_text()
        assert re.search(
            r"pub fn " + name + r"\([^)]*\)[^{]*?(?:requires \{[^}]+\}\s*)*ensures \{",
            source,
        ), name
assert names == entries.keys()
for name, proof in [("mmu", "Mmu"), ("sys_gate", "Gate")]:
    assert (
        Path(f"proofs/{name}.proof").read_bytes()
        == Path(f"kernel/proofs/{proof}.antt").read_bytes()
    )
for path in Path("kernel/proofs").glob("*.antt"):
    assert not re.search(r"\baxiom\b|\?\w+", path.read_text())
print(f"{len(entries)} JSON function mappings, contract annotations and review copies checked")

# The contract resolver sees public aliases, not the names of child modules.
root = Path("kernel/specs")
exports = (root / "Lib.antt").read_text()
aliases = {
    alias: module
    for module, alias in re.findall(
        r"^pub use Rattle\.rattleos_core\.specs\.(\w+) as (\w+)$", exports, re.M
    )
}
uses = [
    (alias, function)
    for path in Path("kernel").glob("*.rt")
    for alias, function in re.findall(r"\bspecs\.(\w+)\.(\w+)", path.read_text())
]
assert len(uses) == 47
for alias, function in uses:
    assert alias in aliases, f"Missing public contract alias {alias}"
    module = aliases[alias]
    assert f"pub mod {module}" in exports.splitlines()
    body = (root / f"{module}.antt").read_text()
    assert re.search(r"\bpub " + function + r"\s*:", body), (alias, function)
print(f"Checked public resolution of {len(uses)} specification references")
