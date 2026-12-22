"""Collect local checks and GitHub Actions metadata outside the HTTP process."""

import argparse
import json
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".build/evidence"
REPO = "abhinair7/RattleOS-Core"
BUILD_REPO = "abhinair7-rattleos/RattleOS-Core"


def publish(name, data):
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=OUT, delete=False) as f:
        json.dump(dict(data, sampled=int(time.time())), f)
    Path(f.name).replace(OUT / (name + ".json"))


def local():
    data = dict(host=platform.system() + " " + platform.machine(), checks=[])
    publish("local-checks", data)
    failed = False
    for target, label in [
        ("check-contracts", "Contract mappings and IPC layout"),
        ("check-models", "Rattle grammar and standalone AnTT"),
        ("proof-plan", "Bazel proof graph only"),
        ("check-linux", "Rust Linux cross-check"),
        ("elf-layout", "ELF layout fixture"),
    ]:
        run = subprocess.run(
            ["make", target],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        (OUT / (target + ".log")).write_text(run.stdout)
        ok = run.returncode == 0
        failed |= not ok
        details = []
        if ok and target == "check-models":
            details = re.findall(r"Rattle grammar accepted [^\n]+", run.stdout)
            proof = re.search(
                r"1 library checked together: (\d+) module\(s\), (\d+) declaration\(s\) admitted, 0 not",
                run.stdout,
            )
            if proof:
                details.append(
                    f"{proof[2]} declarations across {proof[1]} modules accepted."
                )
            details.append(
                f"{run.stdout.count('Rejected mutation at ')} weakened guards rejected."
            )
        if ok and target == "proof-plan":
            details.append(
                f"{run.stdout.count('Upstream module excluded')} upstream module exclusions. No native proof executed by this check."
            )
        data["checks"].append(dict(label=label, ok=ok, detail=" ".join(details)))
        publish("local-checks", data)
        print(label, ok, *details, flush=True)
    return failed


def queue_info(run_id, repo=REPO):
    """Count eligible runner labels without exporting runner names or IDs."""

    def api(path):
        return json.loads(
            subprocess.check_output(
                ["gh", "api", f"repos/{repo}/actions/{path}"],
                text=True,
                timeout=20,
                cwd=ROOT,
            )
        )

    jobs = api(f"runs/{int(run_id)}/jobs")["jobs"]
    waiting = next((job for job in jobs if job["status"] == "queued"), None)
    if not waiting:
        return None
    labels = {name.lower() for name in waiting["labels"]}
    if "self-hosted" not in labels:
        return None
    inventory = api("runners?per_page=100")
    if inventory["total_count"] != len(inventory["runners"]):
        return None
    matches = [
        runner
        for runner in inventory["runners"]
        if labels <= {label["name"].lower() for label in runner["labels"]}
    ]
    return dict(
        created=waiting["created_at"],
        registered=inventory["total_count"],
        matching=len(matches),
        idle=sum(r["status"] == "online" and not r["busy"] for r in matches),
    )


def proof_job(repo, run):
    raw = subprocess.check_output(
        ["gh", "api", f"repos/{repo}/actions/runs/{int(run)}/jobs"],
        text=True,
        timeout=20,
        cwd=ROOT,
    )
    for job in json.loads(raw)["jobs"]:
        if job.get("name") == "proof":
            return dict(
                assigned=bool(job.get("runner_id")),
                runner=next(
                    (
                        label
                        for label in job.get("labels", [])
                        if re.fullmatch(
                            r"(depot|blacksmith|warp)-[a-zA-Z0-9.-]{1,64}", label
                        )
                    ),
                    None,
                ),
                steps=[
                    dict(name=s["name"], status=s["conclusion"] or s["status"])
                    for s in job.get("steps", [])
                ],
            )


def github(repo=REPO):
    output = subprocess.check_output(
        [
            "gh",
            "run",
            "list",
            "--repo",
            repo,
            "--workflow",
            "proofs.yml",
            "--branch",
            "main",
            "--limit",
            "1",
            "--json",
            "databaseId,headSha,status,conclusion,updatedAt",
        ],
        text=True,
        timeout=30,
        cwd=ROOT,
    )
    runs = json.loads(output)
    current = runs[0] if runs else None
    queue = None
    if (
        repo != BUILD_REPO
        and current
        and current["status"] == "queued"
        and current.get("databaseId")
    ):
        try:
            queue = queue_info(current["databaseId"], repo)
        except (subprocess.SubprocessError, ValueError, KeyError, TypeError):
            print("No runner inventory available", flush=True)
    report = dict(run=current, queue=queue, repo=repo)
    if repo == BUILD_REPO and current:
        try:
            job = proof_job(repo, current["databaseId"])
            if job:
                report["job"] = job
        except (subprocess.SubprocessError, ValueError, KeyError, TypeError):
            print("No native job details available", flush=True)
        try:
            note = json.loads((OUT / "runner-review.json").read_text())
            if note["run"] == current["databaseId"] and type(note["sampled"]) is int:
                report["review"] = dict(
                    sampled=note["sampled"],
                    requiresVerification=current["status"] == "queued"
                    and note.get("requiresVerification") is True,
                    submitted=note["submitted"] is True,
                    zeroBlock=note["zeroBlock"] is True,
                )
        except (OSError, ValueError, KeyError, TypeError):
            pass
    publish("native-run", report)
    print(current, flush=True)
    return current and current["status"] != "completed"


def follow(repo):
    """Keep the last sample visible through short API outages."""
    failures = 0
    while True:
        try:
            if not github(repo):
                return
            failures = 0
        except (subprocess.SubprocessError, OSError, ValueError):
            failures += 1
            if failures >= 10:
                raise
            print("GitHub unavailable, retaining last sample", flush=True)
        time.sleep(90)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="run local checks")
    parser.add_argument(
        "--github", action="store_true", help="read latest main proof run"
    )
    parser.add_argument("--watch", action="store_true", help="poll until the run ends")
    parser.add_argument("--repo", choices=[REPO, BUILD_REPO], default=REPO)
    args = parser.parse_args()
    if not (args.local or args.github) or (args.watch and not args.github):
        parser.error("choose --local or --github, with --github required for --watch")
    failed = local() if args.local else False
    if args.github:
        if args.watch:
            follow(args.repo)
        else:
            github(args.repo)
    raise SystemExit(int(failed))
