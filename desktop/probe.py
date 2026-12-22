"""Read-only local trials. Treat the model as an untrusted proposer, including when it is wrong."""

import hashlib, io, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desktop.replay import HOME, gate, LABELS, parse_profiles
from desktop.assurance import decision, lease, lookup, trusted


def checked_bytes(path, digest, maximum):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > maximum:
        raise ValueError("Unexpected experiment artifact")
    contents = path.read_bytes()
    if hashlib.sha256(contents).hexdigest() != digest:
        raise ValueError("Artifact hash mismatch")
    return contents


def probe(jobid, sector, text, action="ask"):
    import numpy as np
    from desktop.features import Frozen, HASHES

    if (
        not re.fullmatch("[0-9a-f]{32}", jobid)
        or not 1 <= len(text.encode()) <= 180
        or not text.isprintable()
    ):
        raise ValueError("Invalid request")
    root = HOME / jobid
    if root.resolve() != root:
        raise ValueError("Unexpected run path")
    report = json.loads((root / "report.json").read_bytes())
    if (
        report["stage"] != "Complete"
        or report["id"] != jobid
        or report["weights"] != HASHES
    ):
        raise ValueError("Run is not complete")
    path = root / "profiles.json"
    items = parse_profiles(checked_bytes(path, report["dataset"], 100000))
    index = next(i for i, p in enumerate(items) if p["name"] == sector)
    p = items[index]
    log = []
    gate(log, "release_data", (1, 0, 0), 1)
    gate(log, "prefer_workflow", (1, 1, 1, 0, 1, 0, 2, 1), 1)
    if action not in ("ask", "select", "revoke"):
        raise ValueError("Unknown operation")
    if action == "revoke":
        with lease(root, index, True):
            return dict(
                predicted="Revoked", outcome="Read disabled for this run", decisions=log
            )
    if action == "select":
        if not trusted(p) or text != p["record"]:
            raise ValueError("Unknown record")
        text = p["query"]
    adapter = checked_bytes(root / "router.npz", report["checkpoint"], 200000)
    with np.load(io.BytesIO(adapter), allow_pickle=False) as d:
        h, z, _ = Frozen()(text)
        logits = z + (h - d["mu"]) / d["scale"] @ d["a"] @ d["b"]
        if logits.shape != (4,) or not np.isfinite(logits).all():
            raise ValueError("Invalid prediction")
        label = LABELS[int(logits.argmax())]
    owner = 101 + index
    with lease(root, index) as active:
        allowed = decision(log, p, owner, owner, text, active, label == "Read")
        result = "Tool denied · route to " + p["owner"]
        if not active:
            result = "Read revoked · no access"
        if allowed:
            quote = lookup(p, report["top"], report["noise"])
            result = (
                ("Local fixture · " + quote) if quote else "No evidence · human review"
            )
    return dict(predicted=label, outcome=result, decisions=log)


if __name__ == "__main__":
    args = json.loads(sys.stdin.buffer.read(2048))
    if type(args) != list or len(args) not in (3, 4):
        raise ValueError("Invalid request")
    print(json.dumps(probe(*args)))
