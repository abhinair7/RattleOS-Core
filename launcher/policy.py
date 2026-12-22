"""Read-only inspection and numeric setup decisions over the private Core pipe."""

from contextlib import closing
import math
import re
import secrets
from pathlib import Path
from infra.core import Port, decode
from infra.fabric import discover
from infra.stdio_gate import LIMIT

PROJECT = Path(__file__).resolve().parents[1]
HOST = PROJECT / ".build/host/policy-host"
RUNTIME = PROJECT / "bazel-bin/runtime/rattleos_runtime"
GIB = 1 << 30
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")


def inspect_setup(folder, include_names=False):
    """Never run or return stored commands, credentials, skill text or repo URLs."""

    def load(name):
        path = folder / name
        if folder.is_symlink() or path.is_symlink() or not path.is_file():
            raise ValueError("Expected a regular setup file")
        with path.open("rb") as f:
            return decode(f.read(65537))

    plan = load("setup.json")
    servers = load(".mcp.json")["mcpServers"]
    if plan["name"] != folder.name or not isinstance(servers, dict):
        raise ValueError("Invalid setup metadata")
    provider = plan["provider"]
    if provider not in ("cloud", "local"):
        raise ValueError("Unknown setup provider")
    gate = str(PROJECT / "mcp_gate.py")
    gated = sum(gate in spec.get("args", [])[:1] for spec in servers.values())
    declared = [*plan["mcps"], *(m["name"] for m in plan["custom"])]
    return dict(
        **({"servers": sorted(servers)} if include_names else {}),
        name=folder.name,
        provider=provider,
        model=plan["model"],
        device=None if provider == "cloud" else plan["accelerator"],
        direct_servers=len(servers),
        gated_servers=gated,
        names_match=sorted(servers) == sorted(declared),
        recorded_consent=plan.get("core", {}).get("approval") is True,
    )


def overview(home):
    for folder in sorted(home.glob("*")):
        if (
            not NAME.fullmatch(folder.name)
            or folder.is_symlink()
            or not (folder / "setup.json").is_file()
        ):
            continue
        try:
            yield inspect_setup(folder)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            PermissionError,
            AttributeError,
        ):
            yield {"name": folder.name, "error": "Cannot validate setup files"}


class Policy:
    def __init__(self, host):
        self.binary = HOST if host else RUNTIME
        self.projection = host
        self.mode = "Local Rust projection" if host else "Linux Rattle runtime"

    def port(self):
        return closing(Port(self.binary, secrets.randbits(63) + 1, 0))

    def examples(self):
        """Fixed read-only calls. No browser-supplied opcode or arguments."""
        cases = [
            (
                "Page hit with matching generation",
                "sys_context_page",
                (0, 1, 1, 0, 1, 7, 7, 0),
                1,
            ),
            (
                "Read past initialized bytes",
                "read_context_slice",
                (3, 2, 4, 16, 1, 1),
                0,
            ),
            (
                "MCP request without a right",
                "sys_mcp_call",
                (3, 1, 1, 0, 1, 1, 8, 8),
                0,
            ),
            ("Cloud setup without consent", "admit_setup", (1, 0, 0, 0, 0, 0, 0), 0),
            (
                "Local setup with an exact memory fit",
                "admit_setup",
                (0, 0, 0, 0, 4, 4, 8),
                1,
            ),
        ]
        output = []
        with self.port() as port:
            for label, name, args, expected in cases:
                value = port.call(name, *args)
                if value != expected:
                    raise RuntimeError("Unexpected Core decision for " + name)
                output.append(dict(example=label, function=name, result=value))
        return output

    def rule(self):
        """The source of the rule that decides every tool call, as the kernel has it."""
        source = (PROJECT / "kernel/sys_gate.rt").read_text()
        return re.search(r"pub fn sys_mcp_call\(.*?\n\}", source, re.S)[0]

    def decide(self, offered, allowed):
        """The kernel's own answer for a short call to each tool."""
        with self.port() as port:
            return {
                server: {
                    name: port.call("sys_mcp_call", 3, 1, 1, 1, 1, int(name in allowed.get(server, [])), 64, LIMIT)
                    for name in names
                }
                for server, names in offered.items()
            }

    def devices(self):
        result = []
        with self.port() as port:
            for d in discover(port):
                ident = {1: "cpu", 2: "cuda:" + d.identity, 3: "metal"}[d.kind]
                if d.kind == 2 and not re.fullmatch(r"GPU-[0-9A-Fa-f-]+", d.identity):
                    continue
                size = d.available * 10 // GIB / 10
                result.append(
                    dict(
                        id=ident,
                        label=d.name,
                        gb=size,
                        available=d.available,
                        note=f"{ident.split(':')[0]} · {size} GiB detected",
                    )
                )
        return sorted(result, key=lambda d: d["id"] == "cpu")

    def check(self, plan, catalog, context_gib):
        remote = plan["provider"] == "cloud"
        weights = context = available = 0
        if not remote:
            card = next((m for m in catalog if m["id"] == plan["model"]), None)
            if not card or not card.get("gb"):
                raise ValueError("No size record for this model")
            weights = math.ceil(card["gb"] * GIB)
            context = context_gib * GIB
            device = next(
                (d for d in self.devices() if d["id"] == plan["accelerator"]), None
            )
            if not device:
                raise ValueError("The requested device is unavailable")
            available = device["available"]
        tools = plan["direct"]  # Those that no gate stands in front of.
        with self.port() as port:
            ok = port.call(
                "admit_setup",
                remote,
                plan.get("cloud_consent") is True,
                tools,
                plan.get("direct_consent") is True,
                weights,
                context,
                available,
            )
        if ok != 1:
            raise ValueError(
                "Core denied this setup. Check memory, cloud consent and direct tool consent."
            )
        return dict(
            engine=self.mode,
            approval=True,
            direct_servers=tools,
            estimated_bytes=weights + context,
            available_bytes=available,
        )
