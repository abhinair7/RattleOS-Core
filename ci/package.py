"""Zip what a user downloads: every file that Git doesn't ignore, prebuilt programs included."""

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402

if not launch.install_prebuilt():
    sys.exit("The prebuilt programs are missing or out of date. Run make prebuilt first.")
listed = subprocess.run(
    ["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, check=True, capture_output=True, text=True
).stdout.splitlines()
names = [f"{ROOT.name}/{name}" for name in listed if (ROOT / name).is_file()]
target = ROOT / "dist" / f"RattleOS-{launch.PLATFORM}.zip"
target.parent.mkdir(exist_ok=True)
target.unlink(missing_ok=True)
subprocess.run(["zip", "-q", "-X", target, "-@"], cwd=ROOT.parent, input="\n".join(names), text=True, check=True)
print(target, f"{target.stat().st_size / 1e6:.1f} MB, {len(names)} files")
