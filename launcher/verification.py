"""Read two bounded reports. HTTP requests cannot start a build or invoke gh."""

import json
from .policy import PROJECT


def verification():
    def read(name):
        path = PROJECT / ".build/evidence" / (name + ".json")
        try:
            if path.resolve() != path or not path.is_file():
                return None
            with path.open("rb") as f:
                raw = f.read(16385)
            if len(raw) > 16384:
                return None
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except (ValueError, OSError, RuntimeError, RecursionError):
            return None

    return {"native": read("native-run"), "local": read("local-checks")}


def linux_receipt():
    """Historical evidence only. Never confer a runtime capability from this report."""
    import hashlib

    try:
        report = json.loads((PROJECT / "docs/linux-verdict.json").read_text())
        names = {"rattle_contract_spec.json", "rattle_repo_architecture.json"}
        for root in ("kernel", "runtime", "proofs"):
            names.update(
                p.relative_to(PROJECT).as_posix()
                for p in (PROJECT / root).rglob("*")
                if p.is_file() and p.suffix in (".rt", ".antt", ".proof", ".bazel")
            )
        matched = names == set(report["hashes"]) and len(names) == 26
        for name in sorted(names):
            path = PROJECT / name
            if not matched or path.resolve() != path or path.stat().st_size > 4_000_000:
                return None
            if hashlib.sha256(path.read_bytes()).hexdigest() != report["hashes"][name]:
                return None
        counts = report["tests"]
        return (
            f"Linux x86-64 · run {int(report['run'])} passed · 26 source and contract hashes match. "
            f"{int(counts['bazel'])} Bazel targets, {int(counts['python'])} Python and "
            f"{int(counts['rust'])} Rust tests passed. "
            f"{int(report['upstream_exclusions'])} upstream library exclusions. "
            "The Mac projection is outside this verdict."
        )
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, RecursionError):
        return None
