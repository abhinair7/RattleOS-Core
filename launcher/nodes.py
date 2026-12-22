"""What a machine has, read on this computer or over the person's own SSH setup. It only looks, and changes nothing."""

from pathlib import Path
import platform
import re
import shutil
import subprocess

FIELDS = ("index", "name", "driver_version", "memory.total", "memory.used", "utilization.gpu", "temperature.gpu", "power.draw", "power.limit", "clocks.sm",
          "pcie.link.gen.current", "pcie.link.width.current", "ecc.errors.uncorrected.volatile.total", "mig.mode.current")
GPUS = f"nvidia-smi --query-gpu={','.join(FIELDS)} --format=csv,noheader,nounits"
# One fixed script. Nothing from the page becomes part of it.
SCRIPT = f"""echo '#host'; uname -srm; echo '#cpu'; nproc 2>/dev/null; echo '#memory'; grep MemTotal /proc/meminfo 2>/dev/null
echo '#numa'; ls -d /sys/devices/system/node/node[0-9]* 2>/dev/null | wc -l; echo '#rdma'; ls /sys/class/infiniband 2>/dev/null
echo '#gpus'; {GPUS} 2>/dev/null; echo '#links'; nvidia-smi topo -m 2>/dev/null; echo '#slurm'; sinfo -h -o '%P %a %D %G' 2>/dev/null; echo '#end'"""
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@-]{0,120}")


def hosts(config=None):
    """The machines named in ~/.ssh/config. Patterns aren't machines, so they are left out."""
    path = config or Path.home() / ".ssh/config"
    try:
        lines = path.read_text().splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    names = [n for line in lines for m in [re.match(r"\s*host[\s=]+(.+)", line, re.I)] if m for n in m[1].split("#")[0].split()]
    return sorted({n for n in names if NAME.fullmatch(n)})[:200]


def parse(text):
    parts = dict(zip(*[iter(re.split(r"(?m)^#(\w+)\n?", text)[1:])] * 2))
    lines = lambda key: [line.strip() for line in parts.get(key, "").splitlines() if line.strip()]
    gpus = []
    for line in lines("gpus"):
        values = [v.strip() for v in line.split(",")]
        if len(values) == len(FIELDS):
            gpus.append({k: None if v.startswith("[") or v == "N/A" else v for k, v in zip(FIELDS, values)})
    memory = re.search(r"(\d+) kB", parts.get("memory", ""))
    return dict(system=(lines("host") or ["unknown"])[0], cores=int((lines("cpu") or [0])[0]), memory=int(memory[1]) * 1024 if memory else None,
                numa=int((lines("numa") or [0])[0]), rdma=lines("rdma"), gpus=gpus, links=parts.get("links", "").rstrip(), slurm=lines("slurm"))


def read(name, known=None):
    if name not in (hosts() if known is None else known):
        raise ValueError("Only machines in your SSH config can be read.")
    if not shutil.which("ssh"):
        raise ValueError("ssh isn't installed.")
    try:
        done = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ClearAllForwardings=yes", "--", name, "sh -s"],
                              input=SCRIPT, capture_output=True, text=True, timeout=40)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError(f"{name} didn't answer.") from None
    if "#end" not in done.stdout:
        raise ValueError(f"{name}: {(done.stderr.strip().splitlines() or ['no answer'])[-1][:200]}")
    return parse(done.stdout)


def here(devices):
    """This computer. `devices` are those that the kernel accepted."""
    if platform.system() != "Darwin":
        try:
            return parse(subprocess.run(["sh"], input=SCRIPT, capture_output=True, text=True, timeout=20).stdout)
        except (OSError, subprocess.TimeoutExpired):
            pass
    ask = lambda key: subprocess.run(["sysctl", "-n", key], capture_output=True, text=True).stdout.strip()
    return dict(system=f"macOS {platform.mac_ver()[0]} {platform.machine()}", chip=ask("machdep.cpu.brand_string"), cores=int(ask("hw.ncpu") or 0), memory=int(ask("hw.memsize") or 0),
                numa=1, rdma=[], gpus=[], links="", slurm=[], metal=[dict(name=d["label"], free=d["available"]) for d in devices if d["id"] == "metal"])
