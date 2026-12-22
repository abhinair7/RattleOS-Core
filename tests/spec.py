import json, re
from pathlib import Path

a = json.loads(Path("rattle_repo_architecture.json").read_text())
c = json.loads(Path("rattle_contract_spec.json").read_text())
entries = {row["function"]: row for row in a["contracts"]}
assert len(entries) == len(a["contracts"]) == 45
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
print("45 JSON function mappings, contract annotations and review copies checked")
