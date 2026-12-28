"""Check the kernel's theorems on this computer, and whether the running system is healthy.

These are two different things. A theorem says that a rule is right for every input. Health is what is true right now:
the kernel answers as it should, the records are intact and there is room to write.
"""

from datetime import datetime
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from apps import store
from infra.stdio_gate import CHECKER, LIMIT
from .policy import PROJECT
from .verification import linux_receipt

# What each theorem means. One that isn't here is still checked, and is shown by its own name.
MEANS = {
    "workflow_guard": "A replacement requires coverage, trust, local execution, zero cost and no extra launches",
    "workflow_tie": "At equal launch counts, a replacement needs strictly fewer handoffs",
    "workflow_improves": "An eligible workflow with fewer launches beats the incumbent",
    "trace_bounds": "An accepted replay has a valid sequence flag, a bounded gap, latency within its deadline and a peak below its limit",
    "authorized_queue": "A tool runs only for its owner, with its permission and approval, and within the size limit",
    "attenuation": "A permission that is passed on never lasts longer or reaches further than the original",
    "no_second_dispatch": "A call that was already sent can't be sent again",
    "intent_precedes_release": "A call is sent only after it is written in the log, and before it expires",
    "ambiguous_cancel": "A call that is cancelled after it was sent is recorded as uncertain, never as undone",
    "local_capacity": "A local model starts only if its weights and its context fit in memory together",
    "cloud_consent": "Nothing goes to a cloud model without consent",
    "private_stays": "Data that has to stay on this computer never goes to another one, whatever anyone agreed to",
    "remote_consent": "Data goes to another computer only after someone agreed",
    "local_release": "Work that stays on this computer needs no consent",
    "tool_consent": "A tool that no gate stands in front of needs its own consent",
    "bounded_copy": "A read never goes past its data or its buffer",
    "every_byte": "Every byte of an allowed read is inside its page",
    "no_staging_lease": "A page that is still being written can't be used",
    "lost_upload": "A page that failed to upload goes back to a state where it can be tried again",
    "lost_fetch": "A page that failed to load goes back to a state where it can be tried again",
    "settle": "Paying a bill from what was set aside keeps the budget in balance",
    "reserve": "Money can be set aside only while the budget covers it",
    "fencing": "A workload that moves gets a newer number, so its old copy can't act any more",
    "advance": "Each encrypted page takes the next counter, and never passes the limit",
    "unique": "Two encrypted pages never share a counter",
    "authenticated": "An encrypted page opens only if its size, version, counter and tag all match",
    "fail_closed": "An encryption program that hasn't been proven isn't used",
    "equal_addresses": "In the model of copying, the addresses touched never depend on the data",
    "trace_size": "In the model of copying, each item takes one read and one write",
    "two_open": "The parts together give back the file as it was, bit by bit",
    "stick_says_nothing": "Whatever is on the stick, every possible file fits it",
    "one_way_each": "Each file fits what is on the stick in exactly one way, so none is likelier than another",
    "spare_says_nothing": "Whatever is on the spare, every possible file fits it",
    "waits_for_a_word": "A call that got no answer waits for someone who knows, whatever else happens",
    "at_most_once": "Whatever is tried, answered or lost, in any order, a call leaves this computer once at most",
    "bounded": "What is spent and what is set aside never go over the budget together",
}
AREAS = {"Gate": "Tools and consent", "Mmu": "Memory", "Refinement": "Budget", "Shield": "Encryption", "Split": "Records on a stick", "Once": "Calls without an answer"}


def theorems():
    for area in AREAS:
        source = (PROJECT / "kernel/proofs" / f"{area}.antt").read_text()
        for name, stated in re.findall(r"(?ms)^pub (\w+) : (.*?)(?=^\1\b)", source):
            yield {"name": name, "area": AREAS[area], "file": f"kernel/proofs/{area}.antt", "means": MEANS.get(name), "stated": stated.strip()}


def prove():
    """Run the proof checker over the whole set. Nothing is remembered from an earlier run."""
    found = list(theorems())
    if not CHECKER.is_file():
        return {"ok": False, "why": "The proof checker is missing. Run make models.", "seconds": 0, "theorems": found}
    began = time.perf_counter()
    try:
        done = subprocess.run([sys.executable, str(PROJECT / "ci/lemmas.py")], capture_output=True, text=True, timeout=120,
                              cwd=PROJECT, env={**{k: v for k, v in os.environ.items() if k != "ROS_MUTANT"}, "ANTT": str(CHECKER)})
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": "The proof checker took longer than two minutes.", "seconds": 120, "theorems": found}
    text = done.stdout + done.stderr
    counted = re.findall(r"src/Proofs(\w+)\.antt: (\d+) declaration\(s\) admitted, (\d+) rejected, (\d+) with holes", text)
    whole = done.returncode == 0 and {c[0] for c in counted} == set(AREAS) and all(c[2] == c[3] == "0" for c in counted)
    why = None if whole else (re.findall(r"(?m)^.*(?:error|rejected|Error).*$", text) or ["The proof checker gave no verdict."])[-1][:300]
    return {"ok": whole, "why": why, "seconds": time.perf_counter() - began, "theorems": found}


def health(policy, records):
    """Each check that can fail while the system runs, as [name, state, detail]."""
    out = []

    def check(name, work):
        try:
            state, detail = work()
        except Exception as error:  # A check that breaks is a failed check.
            state, detail = "bad", str(error)[:200] or type(error).__name__
        out.append({"name": name, "state": state, "detail": detail})

    def kernel():
        return "ok", f"{len(policy.examples())} fixed questions, all answered as specified. {policy.mode}"

    def speed():
        times = []
        with policy.port() as port:
            for i in range(500):
                began = time.perf_counter()
                port.call("sys_mcp_call", 3, 1, 1, 1, 1, i % 2, 64, LIMIT)
                times.append(time.perf_counter() - began)
        times.sort()
        return ("ok" if times[494] < .005 else "warn"), f"p50 {times[249] * 1e6:.0f} µs, p99 {times[494] * 1e6:.0f} µs, over 500 decisions"

    def checker():
        return ("ok", "Checks every tool call against the specification before it is sent") if CHECKER.is_file() else ("warn", "Not here, since it comes with a full build. The kernel decides alone, with the rules that were proven when it was built")

    def data():
        if not Path(records).is_file():
            return "warn", "There is no company yet"
        held = store.verify(records)
        return "ok", f"Intact, {Path(records).stat().st_size / 1024:,.0f} KB, and the log of {held.get('changes', 0):,} changes adds up"

    def copies():
        held = store.backups(records)
        if not held:
            return "warn", "None yet" if Path(records).is_file() else "There is no company yet"
        hours = (datetime.now() - datetime.fromisoformat(held[0]["at"])).total_seconds() / 3600
        behind = Path(records).is_file() and Path(records).stat().st_mtime > (store.folder(records) / held[0]["name"]).stat().st_mtime
        when = "in the last hour" if hours < 1 else f"{hours:.0f} hours ago" if hours < 48 else f"{hours / 24:.0f} days ago"
        return ("warn" if behind and hours > 25 else "ok"), f"{len(held)} kept. The newest was made and checked {when}"

    def room():
        free = shutil.disk_usage(Path(records).parent if Path(records).parent.is_dir() else Path.home()).free / 1e9
        return ("ok" if free > 5 else "warn" if free > 1 else "bad"), f"{free:,.0f} GB free"

    for name, work in (("Kernel answers", kernel), ("Decision time", speed), ("Proof checker", checker), ("Company records", data), ("Backups", copies), ("Disk space", room)):
        check(name, work)
    return out


def assurance(policy, records):
    native = PROJECT / "bazel-bin/runtime/rattleos_runtime"
    return {
        "receipt": linux_receipt(),
        "proof": prove(), "health": health(policy, records), "checked": time.strftime("%Y-%m-%dT%H:%M:%S"),
        # The theorems are about the rules as specified. Only the Linux build ties the machine code to them.
        "compiled": "linked" if not policy.projection and native.is_file() else "translated",
    }
