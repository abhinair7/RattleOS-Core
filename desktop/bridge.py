"""Fixed local operations for the native shell. No prompts or tool dispatch."""

from contextlib import closing
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from infra.core import Port
from infra.stdio_gate import check_antt
from launcher.activity import activity
from launcher.policy import NAME
from launcher.verification import verification, linux_receipt


def probe(flags):
    if len(flags) != 3 or any(x not in ("0", "1") for x in flags):
        raise ValueError("Expected right, active and approved bits")
    args = (3, 1, 1, *map(int, flags), 128, 4096)
    with closing(Port(ROOT / ".build/host/policy-host", 1, 0)) as port:
        result = port.call("sys_mcp_call", *args)
    check_antt(args, result)
    return {"allowed": bool(result), "arguments": list(args)}


def profiles():
    base = ROOT / ".local"
    if not base.is_dir() or base.resolve() != base:
        return []
    return sorted(
        folder.name
        for folder in base.iterdir()
        if NAME.fullmatch(folder.name)
        and folder.resolve() == folder
        and (folder / "routes.json").is_file()
        and not (folder / "routes.json").is_symlink()
    )


def snapshot(name="messy-erp"):
    choices = profiles()
    if not NAME.fullmatch(name):
        raise ValueError("Bad profile")
    if name not in choices:
        name = choices[0] if choices else ""
    calls = activity(name)["calls"] if name else []
    report = verification()
    native = report["native"] or {}
    job = native.get("job") or {}
    run = native.get("run") or {}
    routes = ROOT / ".local" / name / "routes.json"
    policy = {}
    if (
        name
        and routes.is_file()
        and routes.resolve() == routes
        and routes.stat().st_size <= 65536
    ):
        for key, route in json.loads(routes.read_bytes()).items():
            if isinstance(route, dict) and "allow" in route:
                policy[key] = [
                    item["name"] + (" (*)" if item["arguments"] == "*" else " (exact)")
                    for item in route["allow"]
                ]
    return dict(
        profiles=choices,
        profile=name,
        calls=calls,
        policy=policy,
        receipt=linux_receipt(),
        runner=job.get("runner") or "Unassigned",
        status=run.get("conclusion") or run.get("status") or "unknown",
        revision=run.get("headSha", "")[:10],
        steps=job.get("steps", []),
        sampled=native.get("sampled", 0),
        local=(report["local"] or {}).get("checks", []),
        run=run.get("databaseId", 0),
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["snapshot"] and len(sys.argv) <= 3:
        print(json.dumps(snapshot(*sys.argv[2:])))
    elif sys.argv[1:2] == ["probe"]:
        print(json.dumps(probe(sys.argv[2:])))
    else:
        raise SystemExit("Expected snapshot or probe")
