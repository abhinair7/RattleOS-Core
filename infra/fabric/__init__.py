"""Read-only hardware probes and policy-constrained placement."""

import json, os, platform, shutil, subprocess, time
from pathlib import Path
from dataclasses import dataclass
from ..core import MAX, require


@dataclass(frozen=True)
class Device:
    kind: int
    identity: str
    name: str
    available: int
    deadline: int
    topology: str


def run(argv):
    return subprocess.run(
        argv, check=True, timeout=10, capture_output=True, text=True
    ).stdout


def discover(port, required_bytes=1):
    now = int(time.monotonic())

    def accepted(kind, identity, name, available, location):
        if port.call(
            "detect_backends", kind, 1, 1, available, required_bytes, 1, now + 30, now
        ):
            return Device(kind, identity, name, available, now + 30, location)

    try:
        if platform.system() == "Darwin":
            enabled = (
                run(
                    [
                        "/usr/sbin/sysctl",
                        "-n",
                        (
                            "hw.optional.neon"
                            if platform.machine() == "arm64"
                            else "hw.optional.avx2_0"
                        ),
                    ]
                ).strip()
                == "1"
            )
            memory = int(run(["/usr/sbin/sysctl", "-n", "hw.memsize"]))
            vm = run(["/usr/bin/vm_stat"]).splitlines()
            page_size = int(vm[0].split("page size of ")[1].split()[0])
            free = sum(
                int(s.split(":")[1].strip().strip("."))
                for s in vm
                if s.startswith(("Pages free:", "Pages inactive:"))
            )
            memory = min(memory, free * page_size)
        else:
            flags = Path("/proc/cpuinfo").read_text().lower().split()
            enabled = any(v in flags for v in ("avx2", "asimd", "neon"))
            memory = next(
                int(line.split()[1]) * 1024
                for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:")
            )
    except (OSError, StopIteration, subprocess.SubprocessError, ValueError, IndexError):
        enabled = False
    if enabled:
        cpu = accepted(1, "cpu:0", platform.machine() + " SIMD", memory, "host")
        if cpu:
            yield cpu
    metal = Path(__file__).resolve().parents[2] / ".build/metal"
    if platform.system() == "Darwin" and metal.is_file():
        try:
            report = json.loads(run([str(metal)]))
            device = accepted(
                3,
                "metal:" + report["id"],
                report["name"],
                report["available"],
                "unified",
            )
            if device:
                yield device
        except (ValueError, KeyError, OSError, subprocess.SubprocessError):
            pass
    nvidia = shutil.which("nvidia-smi")
    if nvidia:
        try:
            rows = run(
                [
                    nvidia,
                    "--query-gpu=uuid,name,memory.free,pci.bus_id,compute_mode",
                    "--format=csv,noheader,nounits",
                ]
            )
            for row in rows.splitlines():
                uid, name, free, bus, mode = map(str.strip, row.split(","))
                if mode.lower() != "default":
                    continue
                dev = accepted(2, uid, name, int(free) * 1048576, bus)
                if dev:
                    yield dev
        except (ValueError, OSError, subprocess.SubprocessError):
            pass


def topology(root=Path("/sys")):
    paths = {
        "numa": "devices/system/node/node[0-9]*",
        "cxl": "bus/cxl/devices/region*",
        "rdma": "class/infiniband/*",
    }
    return {k: sorted(p.name for p in root.glob(glob)) for k, glob in paths.items()}


def placement(
    port, offers, region, required, floor, cap, ceiling, max_cost, deadline, weights
):
    require(
        len(weights) == 5
        and all(type(x) is int and 0 <= x <= 65535 for x in weights)
        and any(weights)
    )
    feasible = []
    for z in offers:
        if (
            z["region"] != region
            or not z["approved"]
            or z["valid_until"] <= time.time()
        ):
            continue
        if not port.call(
            "plan_fabric_placement",
            z["free"],
            required,
            z["bandwidth"],
            floor,
            z["power"],
            cap,
            z["temperature"],
            ceiling,
        ):
            continue
        copy = port.call(73, z["bytes"], z["bandwidth"], z["link_us"])
        latency = z["runtime_us"] + copy
        if copy == MAX or latency > deadline or z["cost"] > max_cost:
            continue
        energy = port.call(72, z["power"], 0, (latency + 999) // 1000, 0, 3600000, 0)
        emissions = port.call(72, energy, 0, z["intensity"], 0, 1000, 0)
        terms = (z["cost"], latency, energy, emissions, z["restart_penalty"])
        score = sum(port.call(70, x, 0, w, 0) for x, w in zip(terms, weights))
        if score < MAX:
            feasible.append((score, z["id"], z))
    require(feasible, "no eligible placement")
    return min(feasible, key=lambda p: p[:2])[2]
